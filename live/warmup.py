"""Warm-up: run the bank headless at maximum speed across all suspicious levels, replay the worker, retrain.

    AML_WARMUP_POSTGRES_URI=postgresql+psycopg://.../aml_warmup python -m live.warmup --bank-days 7 [--fresh]

Bank-time timeline (no look-ahead, labels are targets only - no feature reads labels.*):
  [0, 40%)    trains the ML Transaction Agent (`transaction_model.train_rows`);
  [40%, 70%)  the worker replays it with that model; its agent scores fit the Decision Agent (`decision.fit_rows`)
              on data the transaction model never saw, as the batch path does;
  [70%, 100%) held out: replayed with both new models, then scored against labels.* (the printed scorecard).
Writes models/live_transaction_model.json (+ .meta.json), models/live_decision_weights.json and
models/live_anomaly_reference.json, which the live worker loads; the batch models stay untouched.
Never touches any database but the one given by --db / AML_WARMUP_POSTGRES_URI (refuses aml_sim).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import queue
import random
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta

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
from live.scorecard import generator_accounts, labelled_accounts, scorecard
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
    """Worker cycles over every row with timestamp < `until` (rows arrive in tick order, so seq order)."""
    with engine.connect() as c:
        split_seq = c.execute(text("SELECT coalesce(max(ingest_seq), 0) FROM live.transactions "
                                   "WHERE timestamp < :u"), {"u": until}).scalar()
    cycles = 0
    while True:
        with engine.connect() as c:
            last = c.execute(text("SELECT last_seq FROM live.worker_state WHERE id = 1")).scalar()
            left = c.execute(text("SELECT count(*) FROM live.transactions WHERE ingest_seq > :l AND ingest_seq <= :s"),
                             {"l": last, "s": split_seq}).scalar()
        if not left:
            return cycles
        worker.batch_limit = min(chunk, left)
        s = worker.cycle()
        cycles += 1
        if cycles % 20 == 0:
            log.info("replay cycle %d rows=%d accounts=%d alerts=%d %.1fs left=%d", cycles, s.new_rows,
                     s.accounts_touched, s.alerts_opened, s.seconds, left - s.new_rows)


def _score_rows(conn, since: datetime, until: datetime | None = None) -> list[dict]:
    """Stored agent findings (not decisions) in the `_result` shape `decision.account_evidence` reads."""
    cut = "" if until is None else " AND bank_time < :u"
    return [{"result_id": f"{a}:{e}", "agent_name": a, "entity_id": e, "result_data": d,
             "entity_type": "TRANSACTION" if a == "transaction" else "ACCOUNT"}
            for e, a, d in conn.execute(text(
                "SELECT entity_id, agent_name, result_data FROM live.agent_scores "
                f"WHERE agent_name <> 'decision' AND bank_time >= :s{cut}"), {"s": since, "u": until})]


def _parties(conn, since: datetime, until: datetime | None = None) -> list[dict]:
    cut = "" if until is None else " AND timestamp < :u"
    return [dict(r) for r in conn.execute(text(
        "SELECT transaction_id, sender_account_id, receiver_account_id, beneficiary_id, company_id "
        f"FROM live.transactions WHERE timestamp >= :s{cut}"), {"s": since, "u": until}).mappings()]


def high_rates(conn, since: datetime, weights_by_name: dict[str, dict | None]) -> dict:
    """Share of held-out non-positive (normal-traffic) accounts each weights file would put at HIGH, on the
    same stored evidence; plus the share of scored (flagged-by-any-agent) accounts at HIGH."""
    evidence = decision.account_evidence(_score_rows(conn, since), _parties(conn, since))
    accounts = generator_accounts(conn, since)
    negatives = accounts - {a for a, _ in labelled_accounts(conn, since)}
    out = {}
    for name, w in weights_by_name.items():
        if w is None:
            continue
        high = {a for a, item in evidence.items()
                if decision.level(w, decision.probability(w, decision.live_vector(item))) == "HIGH"}
        out[name] = {"normal_accounts_high": round(len(high & negatives) / max(len(negatives), 1), 4),
                     "scored_accounts_high": round(len(high & accounts) / max(len(evidence.keys() & accounts), 1), 4)}
    return out


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv()
    parser = argparse.ArgumentParser(description="Generate live data headless and retrain the agents on it.")
    parser.add_argument("--bank-days", type=float, default=7)
    parser.add_argument("--db", help="warm-up database URI (default $AML_WARMUP_POSTGRES_URI)")
    parser.add_argument("--fresh", action="store_true", help="drop and recreate the live/labels schemas first")
    parser.add_argument("--accounts", type=int, default=WARMUP_ACCOUNTS, help="warm-up population; customers = 3/4")
    parser.add_argument("--seed", type=int, default=7)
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
    old_weights = decision.load()
    chunk = max(1000, counts["tx"] // max(1, round(args.bank_days * 24)))  # ~one bank hour per cycle
    worker = Worker(cfg, engine, None, load_name_index(cfg), model=bundle, weights=None)
    with engine.begin() as c:  # skip [0, 40%): it is history for the windows, not scored
        c.execute(text("UPDATE live.worker_state SET last_seq = (SELECT coalesce(max(ingest_seq), 0) "
                       "FROM live.transactions WHERE timestamp < :u)"), {"u": tm_split})
    fit_cycles = replay(worker, engine, fit_split, chunk)
    with engine.connect() as c:
        positives = {a for a, _ in labelled_accounts(c, tm_split, fit_split)}
        weights = decision.fit_rows(_score_rows(c, tm_split, fit_split), _parties(c, tm_split, fit_split), positives,
                                    source=f"live_warmup:{START:%Y-%m-%d}+40-70%")
    weights["transaction_model_simulations"] = bundle["training_simulations"]
    worker.weights = weights
    held_cycles = replay(worker, engine, end + timedelta(days=1), chunk)
    timing["replay_s"] = round(time.monotonic() - t0)

    with engine.connect() as c:
        card = scorecard(c, fit_split)
        rates = high_rates(c, fit_split, {"before (shipped weights)": old_weights, "after (warm-up weights)": weights})
        realism = realism_report(c, profiles, START, end, cfg.tx_per_account_day)
    transaction_model.save(bundle, LIVE_MODEL_PATH)
    LIVE_WEIGHTS_PATH.write_text(json.dumps(weights, indent=2), encoding="utf-8")
    worker.anomaly_state.save_reference(ANOMALY_REFERENCE_PATH)
    timing["total_s"] = round(time.monotonic() - started)
    print(json.dumps({
        "population": {"accounts": accounts, "customers": cfg.customers, "scheme_rate_scale": round(scale, 4)},
        "bank": {**counts, "start": str(START), "tm_split": str(tm_split), "fit_split": str(fit_split), "end": str(end)},
        "worker_cycles": {"fit": fit_cycles, "held_out": held_cycles, "rows_per_cycle": chunk},
        "transaction_model": {k: bundle[k] for k in ("threshold", "training_rows", "training_positives")},
        "decision_weights": {**dict(zip(weights["signals"], weights["weights"])), "intercept": weights["intercept"],
                             "thresholds": weights["thresholds"], "fit_accounts_positive": len(positives)},
        "scorecard_held_out": card, "normal_traffic_high_rate": rates, "realism": realism, "timing": timing,
    }, indent=2, default=str))


if __name__ == "__main__":
    main()
