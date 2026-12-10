"""Warm-up: run the bank headless at maximum speed across all suspicious levels, replay the worker, retrain.

    AML_WARMUP_POSTGRES_URI=postgresql+psycopg://.../aml_warmup python -m live.warmup --bank-days 7 [--fresh]

Bank-time timeline (no look-ahead, labels are targets only - no feature reads labels.*):
  [0, 40%)    trains the ML Transaction Agent (`transaction_model.train_rows`);
  [40%, 70%)  the worker replays it with that model in live-sized cycles (worker_interval_s x compression bank
              seconds each); the per-cycle inputs the Decision Agent fuses fit its weights (`decision.fit_vectors`)
              on data the transaction model never saw;
  [70%, 100%) held out: replayed with the shipped models and again with the new ones (same cycles, same start
              state), then scored against labels.* (recall per label reason, schemes caught, normal alert rate).
Writes live_transaction_model.json (+ .meta.json), live_decision_weights.json and live_anomaly_reference.json to
--out-dir (default models/, which the live worker loads); the batch models stay untouched.
Never touches any database but the one given by --db / AML_WARMUP_POSTGRES_URI (refuses any not named *_warmup).
"""
from __future__ import annotations

import argparse
import copy
import json
import logging
import os
import queue
import random
import threading
import time
from collections import defaultdict
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from sqlalchemy import Engine, make_url, text

from backend.agents import decision, transaction_model
from live.bank import Bank, pattern_examples
from live.clock import BankClock
from live.config import LiveConfig, load_live_config
from live.criminal import PlannerUnavailable, Scheme, ollama_json, plan_scheme
from live.db import make_engine, migrate
from live.entities import load_offshore, load_sanctions
from live.population import ensure_population
from live.profiles import load_profiles
from live.realism import realism_report
from live.scorecard import generator_accounts, scorecard
from live.worker import ANOMALY_REFERENCE_PATH, LIVE_MODEL_PATH, LIVE_WEIGHTS_PATH, Worker, load_name_index

log = logging.getLogger(__name__)
LEVEL_CYCLE = ("normal", "high", "crime_wave", "low")
LEVEL_HOURS = 6  # each level runs 6 bank hours, so every bank day sees all four
TICK_BANK_S = 60  # one tick = one bank minute on a fake clock (no sleeping)
LLM_PLAN_LIMIT = 20
START = datetime(2026, 3, 2)  # a Monday, 00:00
TM_SPLIT, FIT_SPLIT = 0.4, 0.7
# Ruling: the full 200k-account bank replays at ~4 min per bank hour on a laptop (~6 h for 7 days), so the
# warm-up runs a smaller bank; scheme rates are scaled by the same factor so prevalence matches the full bank.
WARMUP_ACCOUNTS = 25_000


def warmup_uri(arg: str | None) -> str:
    uri = arg or os.getenv("AML_WARMUP_POSTGRES_URI")
    if not uri:
        raise SystemExit("set AML_WARMUP_POSTGRES_URI or pass --db (a dedicated warm-up database)")
    name = make_url(uri).database or ""
    if not name.endswith("_warmup"):  # allow-list: --fresh drops live/labels, so never aml_live, aml_sim, ...
        raise SystemExit(f"refusing to warm up in database {name!r}: use aml_warmup or another *_warmup database")
    return uri


def prepare_db(engine: Engine, fresh: bool) -> None:
    with engine.connect() as c:
        exists = c.execute(text("SELECT to_regclass('live.transactions')")).scalar()
        busy = exists and c.execute(text("SELECT EXISTS (SELECT 1 FROM live.transactions)")).scalar()
    if busy and not fresh:
        raise SystemExit("live.transactions is not empty; pass --fresh to drop and recreate the live and labels schemas")
    if fresh:
        with engine.begin() as c:
            c.execute(text("DROP SCHEMA IF EXISTS live CASCADE"))
            c.execute(text("DROP SCHEMA IF EXISTS labels CASCADE"))
    migrate(engine)


def _llm_plans(bank: Bank, examples: list, out: queue.Queue, stop: threading.Event, seed: int, limit: int) -> None:
    """Up to `limit` LLM plans, off the tick loop; stops at the first one Ollama does not answer."""
    rng = random.Random(seed)
    for i in range(limit):
        if stop.is_set():
            return
        scheme = bank.plan_one(rng, lambda pool, shell, h: plan_scheme(ollama_json, examples, pool, shell, h, rng))
        if scheme.source != "llm":
            log.info("LLM planner not answering after %d plans: templates only from here", i)
            return
        out.put(scheme)


def _offline(prompt: str) -> dict:
    raise PlannerUnavailable("warm-up: template plans on the tick loop")


def generate(bank: Bank, engine: Engine, cfg: LiveConfig, end: datetime, scale: float, examples: list,
             seed: int, llm_plans: int = LLM_PLAN_LIMIT) -> dict:
    """Tick the bank on a fake clock until `end`, cycling the levels and planning schemes on bank time.
    Plan intervals are the live ones at cfg.compression, stretched by 1/scale for a smaller population."""
    fake = [0.0]
    bank._clock = BankClock(START + timedelta(seconds=TICK_BANK_S), TICK_BANK_S, now_fn=lambda: fake[0])
    prng, llm_q, stop = random.Random(seed), queue.Queue(), threading.Event()
    threading.Thread(target=_llm_plans, args=(bank, examples, llm_q, stop, seed + 1, llm_plans),
                     daemon=True).start()
    level, next_plan = None, START
    counts = {"tx": 0, "schemes": 0, "llm": 0}
    try:
        while bank._bank_time < end:
            t = bank._bank_time
            now_level = LEVEL_CYCLE[int((t - START) / timedelta(hours=LEVEL_HOURS)) % len(LEVEL_CYCLE)]
            if now_level != level:
                level = now_level
                with engine.begin() as c:
                    c.execute(text("UPDATE live.bank_control SET level = :l"), {"l": level})
                log.info("%s level=%s tx=%d schemes=%d (llm %d)", t, level, counts["tx"], counts["schemes"], counts["llm"])
            spec = cfg.levels[level]
            if spec.plan_interval_s is not None and t >= next_plan:
                try:
                    scheme: Scheme = llm_q.get_nowait()
                except queue.Empty:
                    scheme = bank.plan_one(prng)
                bank._ready.put(scheme)  # the tick starts it at its window start
                counts["schemes"] += 1
                counts["llm"] += scheme.source == "llm"
                next_plan = t + timedelta(seconds=spec.plan_interval_s * cfg.compression / scale)
            bank._slow = False  # fake clock: a slow write must not stretch the next tick's volume
            stats = bank.tick()
            fake[0] += 1
            if stats.paused_reason:
                raise SystemExit(f"bank paused: {stats.paused_reason}")
            counts["tx"] += stats.count
    finally:
        stop.set()
    return counts


def replay(worker: Worker, engine: Engine, until: datetime, chunk: int) -> int:
    """Worker cycles of `chunk` rows over every row with timestamp < `until` (rows arrive in tick order)."""
    with engine.connect() as c:
        split_seq = c.execute(text("SELECT coalesce(max(ingest_seq), 0) FROM live.transactions "
                                   "WHERE timestamp < :u"), {"u": until}).scalar()
        last = c.execute(text("SELECT last_seq FROM live.worker_state WHERE id = 1")).scalar()
        left = c.execute(text("SELECT count(*) FROM live.transactions WHERE ingest_seq > :l AND ingest_seq <= :s"),
                         {"l": last, "s": split_seq}).scalar()
    cycles, t0 = 0, time.monotonic()
    while left > 0:
        worker.batch_limit = min(chunk, left)
        s = worker.cycle()
        if not s.new_rows:
            break
        left -= s.new_rows
        cycles += 1
        if cycles % 500 == 0:
            log.info("replay cycle %d rows=%d alerts=%d %.2fs/cycle left=%d", cycles, s.new_rows, s.alerts_opened,
                     (time.monotonic() - t0) / cycles, left)
    return cycles


def label_rows(conn) -> list[tuple]:
    """(account, reason, scheme_id, start, end) for every label: a scheme account from its scheme's start to its
    end, a sanctions exposure at the exposing transfer."""
    return [tuple(r) for r in conn.execute(text(
        "SELECT l.account_id, l.reason, l.scheme_id, coalesce(s.start_bank, l.from_bank), "
        "coalesce(l.to_bank, s.end_bank, l.from_bank) FROM labels.account_labels l "
        "LEFT JOIN labels.schemes s USING (scheme_id)"))]


def cycle_labels(log_rows: list[tuple], labels: list[tuple], window_hours: float) -> list[tuple[str, list[float], int]]:
    """Per-cycle decision inputs with their target: positive while the account's label is active, or within one
    worker window after it (the evidence is still in the window the worker fuses)."""
    spans = defaultdict(list)
    for account, _, _, start, end in labels:
        spans[account].append((start, end + timedelta(hours=window_hours)))
    return [(a, x, int(any(s <= t <= e for s, e in spans.get(a, ())))) for t, a, x in log_rows]


def alert_metrics(log_rows: list[tuple], weights: dict, labels: list[tuple], accounts: set[str],
                  since: datetime) -> dict:
    """Held-out alerting as the live worker would do it: an account alerts at any cycle whose decision input
    reaches HIGH. Recall per label reason, schemes caught (a scheme account at HIGH at or after the scheme's
    start), and the share of normal (unlabelled) accounts that alert."""
    last_high: dict[str, datetime] = {}
    for t, a, x in log_rows:
        if decision.level(weights, decision.probability(weights, x)) == "HIGH":
            last_high[a] = max(t, last_high.get(a, t))
    live = [lab for lab in labels if lab[4] >= since and lab[0] in accounts]
    by_reason: dict[str, set[str]] = defaultdict(set)
    schemes: dict[str, tuple[datetime, set[str]]] = {}
    for account, reason, scheme, start, _ in live:
        by_reason[reason].add(account)
        if scheme:
            schemes.setdefault(scheme, (start, set()))[1].add(account)
    positives = set().union(*by_reason.values()) if by_reason else set()
    alerted = set(last_high) & accounts
    normal = accounts - positives
    recall = {r: {"positives": len(p), "alerted": len(p & alerted), "recall": round(len(p & alerted) / len(p), 3)}
              for r, p in sorted(by_reason.items())}
    caught = sum(any(last_high.get(a, datetime.min) >= start for a in accs) for start, accs in schemes.values())
    return {"alerted_accounts": len(alerted),
            "precision": round(len(alerted & positives) / len(alerted), 3) if alerted else None,
            "recall": round(len(alerted & positives) / len(positives), 3) if positives else None,
            "recall_by_reason": recall,
            "schemes": {"active": len(schemes), "caught": caught},
            "normal_accounts": len(normal), "normal_alerted": len(alerted & normal),
            "normal_alert_rate": round(len(alerted & normal) / max(len(normal), 1), 5),
            "sanctions_only_alerts": len(alerted & by_reason.get("sanctions_exposure", set())
                                         - by_reason.get("scheme_account", set()))}


_SNAP = ("agent_scores", "alerts", "worker_state")


def snapshot(engine: Engine, restore: bool = False) -> None:
    """Copy (or put back) the worker's state so two held-out replays start from the same point."""
    with engine.begin() as c:
        for t in _SNAP:
            if restore:
                c.execute(text(f"TRUNCATE live.{t}"))
                c.execute(text(f"INSERT INTO live.{t} SELECT * FROM live.snap_{t}"))
                c.execute(text(f"DROP TABLE live.snap_{t}"))
            else:
                c.execute(text(f"DROP TABLE IF EXISTS live.snap_{t}"))
                c.execute(text(f"CREATE TABLE live.snap_{t} AS SELECT * FROM live.{t}"))


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv()
    parser = argparse.ArgumentParser(description="Generate live data headless and retrain the agents on it.")
    parser.add_argument("--bank-days", type=float, default=7)
    parser.add_argument("--db", help="warm-up database URI (default $AML_WARMUP_POSTGRES_URI)")
    parser.add_argument("--fresh", action="store_true", help="drop and recreate the live/labels schemas first")
    parser.add_argument("--accounts", type=int, default=WARMUP_ACCOUNTS, help="warm-up population; customers = 3/4")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out-dir", type=Path, default=LIVE_MODEL_PATH.parent,
                        help="where the live_*.json models are written (default models/)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    started = time.monotonic()

    base = load_live_config()
    accounts = args.accounts
    cfg = replace(base, postgres_uri=warmup_uri(args.db), accounts=accounts, customers=round(accounts * 0.75),
                  max_tps=10**7, archive_dir=None, seed=args.seed)
    scale = accounts / LiveConfig().accounts  # scheme rate per account matches the full-size bank
    engine = make_engine(cfg)
    prepare_db(engine, args.fresh)
    profiles = load_profiles()
    rng = np.random.default_rng(args.seed)
    sanctions = load_sanctions(cfg.data_dir / "opensanctions" / "targets.simple.csv", round(cfg.sanction_share * accounts))
    icij = cfg.data_dir / "icij" / "full-oldb"
    offshore = load_offshore(icij, round(cfg.offshore_share * accounts)) if icij.exists() else []
    ensure_population(engine, cfg, profiles, sanctions, offshore, rng)
    with engine.begin() as c:
        c.execute(text("UPDATE live.bank_control SET running = true, level = 'normal', compression = :x, "
                       "bank_time = :t"), {"x": TICK_BANK_S, "t": START})
    examples = pattern_examples(cfg, profiles)
    prng = random.Random(args.seed)
    bank = Bank(cfg, engine, None, lambda pool, shell, h: plan_scheme(_offline, examples, pool, shell, h, prng),
                rng, profiles)
    end = START + timedelta(days=args.bank_days)
    minute = lambda f: START + timedelta(minutes=round(args.bank_days * 1440 * f))  # noqa: E731
    tm_split, fit_split = minute(TM_SPLIT), minute(FIT_SPLIT)

    counts = generate(bank, engine, cfg, end, scale, examples, args.seed)
    timing = {"generate_s": round(time.monotonic() - started)}
    log.info("generated %s in %ss", counts, timing["generate_s"])
    with engine.begin() as c:  # the worker replays on each chunk's own time, not the bank's final clock
        c.execute(text("UPDATE live.bank_control SET running = false, bank_time = NULL"))

    t0 = time.monotonic()
    with engine.connect() as c:
        tx = [dict(r) for r in c.execute(text(
            "SELECT transaction_id, timestamp, sender_account_id, receiver_account_id, amount, sender_country, "
            "receiver_country, device_id FROM live.transactions WHERE timestamp < :u"), {"u": tm_split}).mappings()]
        acc = [dict(r) for r in c.execute(text("SELECT account_id, status FROM live.accounts")).mappings()]
        labels = {t for (t,) in c.execute(text("SELECT transaction_id FROM labels.transaction_labels"))}
    bundle = transaction_model.train_rows(tx, acc, labels, source=f"live_warmup:{START:%Y-%m-%d}+0-40%")
    del tx
    timing["train_transaction_s"] = round(time.monotonic() - t0)
    log.info("transaction model: %d rows, %d positives, threshold %.3f", bundle["training_rows"],
             bundle["training_positives"], bundle["threshold"])

    t0 = time.monotonic()
    old_model, old_weights = transaction_model.load(LIVE_MODEL_PATH), decision.load(LIVE_WEIGHTS_PATH)
    # Live-sized cycles: one worker interval of bank time at the configured compression (3 s x 10 = 30 bank s).
    cycle_bank_s = cfg.worker_interval_s * cfg.compression
    chunk = max(1, round(counts["tx"] / (args.bank_days * 86400 / cycle_bank_s)))
    worker = Worker(cfg, engine, None, load_name_index(cfg), model=bundle, weights=None)
    with engine.begin() as c:  # skip [0, 40%): it is history for the windows, not scored
        c.execute(text("UPDATE live.worker_state SET last_seq = (SELECT coalesce(max(ingest_seq), 0) "
                       "FROM live.transactions WHERE timestamp < :u)"), {"u": tm_split})
    worker.decision_log = []
    fit_cycles = replay(worker, engine, fit_split, chunk)
    with engine.connect() as c:
        labels = label_rows(c)
    rows = cycle_labels(worker.decision_log, labels, cfg.window_bank_hours)
    weights = decision.fit_vectors(rows, source=f"live_warmup:{START:%Y-%m-%d}+40-70%")
    weights["transaction_model_simulations"] = bundle["training_simulations"]
    fit_info = {"cycle_rows": len(rows), "positive_rows": sum(y for _, _, y in rows),
                "accounts": len({a for a, _, _ in rows}), "positive_accounts": len({a for a, _, y in rows if y})}
    del rows
    timing["replay_fit_s"] = round(time.monotonic() - t0)

    with engine.connect() as c:
        held_accounts = generator_accounts(c, fit_split)
    held: dict[str, dict] = {}
    start_state = copy.deepcopy(worker.anomaly_state)
    if old_model and old_weights:  # the shipped models on the same held-out stream, same cycle size
        t0 = time.monotonic()
        snapshot(engine)
        worker.model, worker.weights, worker.decision_log = old_model, old_weights, []
        replay(worker, engine, end + timedelta(days=1), chunk)
        held["old (shipped models)"] = alert_metrics(worker.decision_log, old_weights, labels, held_accounts, fit_split)
        snapshot(engine, restore=True)
        worker.anomaly_state = copy.deepcopy(start_state)
        timing["replay_held_out_old_s"] = round(time.monotonic() - t0)
    t0 = time.monotonic()
    worker.model, worker.weights, worker.decision_log = bundle, weights, []
    held_cycles = replay(worker, engine, end + timedelta(days=1), chunk)
    held["new (warm-up models)"] = alert_metrics(worker.decision_log, weights, labels, held_accounts, fit_split)
    if old_weights:  # isolates the fusion change: old weights on the new model's inputs
        held["old weights, new transaction model"] = alert_metrics(worker.decision_log, old_weights, labels,
                                                                   held_accounts, fit_split)
    timing["replay_held_out_s"] = round(time.monotonic() - t0)

    with engine.connect() as c:
        card = scorecard(c, fit_split)
        realism = realism_report(c, profiles, START, end, cfg.tx_per_account_day)
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    transaction_model.save(bundle, out / LIVE_MODEL_PATH.name)
    (out / LIVE_WEIGHTS_PATH.name).write_text(json.dumps(weights, indent=2), encoding="utf-8")
    worker.anomaly_state.save_reference(out / ANOMALY_REFERENCE_PATH.name)
    timing["total_s"] = round(time.monotonic() - started)
    print(json.dumps({
        "population": {"accounts": accounts, "customers": cfg.customers, "scheme_rate_scale": round(scale, 4)},
        "bank": {**counts, "start": str(START), "tm_split": str(tm_split), "fit_split": str(fit_split), "end": str(end)},
        "worker_cycles": {"fit": fit_cycles, "held_out": held_cycles, "rows_per_cycle": chunk,
                          "bank_seconds_per_cycle": cycle_bank_s},
        "transaction_model": {k: bundle[k] for k in ("threshold", "training_rows", "training_positives")},
        "decision_fit": fit_info,
        "decision_weights": {**dict(zip(weights["signals"], weights["weights"])), "intercept": weights["intercept"],
                             "thresholds": weights["thresholds"], "high_precision_target": weights["high_precision_target"],
                             "alert_budget": weights["alert_budget"], "high_set_by": weights["high_set_by"],
                             "p_sanctions_match_alone": round(decision.probability(weights, [0, 0, 0, 0, 0, 0, 1]), 3),
                             "p_ml_alone": round(decision.probability(weights, [1, 0, 0, 0, 0, 1, 0]), 3)},
        "held_out_alerting": held, "scorecard_held_out": card, "realism": realism, "timing": timing,
        "written_to": str(out),
    }, indent=2, default=str))


if __name__ == "__main__":
    main()
