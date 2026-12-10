"""The live bank process: one tick per real second writes bursty normal traffic plus due scheme steps."""
from __future__ import annotations

import json
import logging
import queue
import random
import signal
import threading
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd
from sqlalchemy import Engine, text

from live.clock import BankClock
from live.config import LiveConfig, load_live_config
from live.criminal import Scheme, ollama_json, plan_scheme
from live.db import drop_old_partitions, ensure_partitions, free_disk_gb, make_engine, migrate
from live.entities import load_offshore, load_sanctions
from live.graph import LiveGraph
from live.population import ensure_population
from live.profiles import Profiles, load_profiles, parse_ibm_patterns, saml_d_examples
from live.traffic import _TX_TYPE, TrafficModel, burst_count, expected_per_second
from live.writer import Batch, write_batch

log = logging.getLogger(__name__)
BENEFICIARY_SHARE = 0.002  # normal payments that name a (real or synthetic) beneficiary
POOL_MIN, POOL_MAX = 5, 30
_STEP_COLS = "scheme_id, step_no, due_bank, from_account, to_account, amount, channel, transaction_id, emit_time"


_free_disk_gb = free_disk_gb
MAINT_POLL_S = 60.0  # retention checks the bank day once a real minute
MAINT_BACKOFF_MAX_S = 3600.0


@dataclass
class TickStats:
    count: int = 0
    scheme_steps: int = 0
    wrote_seconds: float = 0.0
    dropped: int = 0
    paused_reason: str | None = None


class SchemeScheduler:
    """Persists schemes to labels.* and hands out unemitted steps; pending steps survive a restart."""

    def __init__(self, engine: Engine):
        self.engine = engine
        self._pending: list[dict] = []
        with engine.connect() as c:
            rows = c.execute(text(
                f"SELECT s.{_STEP_COLS.replace(', ', ', s.')}, h.start_bank, h.typology FROM labels.scheme_steps s "
                "JOIN labels.schemes h USING (scheme_id) WHERE NOT s.emitted ORDER BY s.due_bank, s.step_no")).mappings()
            self._pending = [dict(r) for r in rows]

    def add(self, scheme: Scheme, start_bank: datetime) -> None:
        steps = [{"scheme_id": scheme.scheme_id, "step_no": i, "due_bank": start_bank + timedelta(minutes=s.offset_minutes),
                  "from_account": s.from_account, "to_account": s.to_account, "amount": round(s.amount_inr, 2),
                  "channel": s.channel, "transaction_id": None, "emit_time": None, "start_bank": start_bank, "typology": scheme.typology}
                 for i, s in enumerate(scheme.steps)]
        with self.engine.begin() as c:
            c.execute(text(
                "INSERT INTO labels.schemes (scheme_id, typology, source, plan, plan_text, status, start_bank, end_bank) "
                "VALUES (:id, :typ, :src, CAST(:plan AS jsonb), :txt, 'active', :start, :end)"),
                {"id": scheme.scheme_id, "typ": scheme.typology, "src": scheme.source,
                 "plan": json.dumps([asdict(s) for s in scheme.steps]), "txt": scheme.plan_text,
                 "start": start_bank, "end": max(s["due_bank"] for s in steps)})
            c.execute(text(
                f"INSERT INTO labels.scheme_steps ({_STEP_COLS}) VALUES "
                "(:scheme_id, :step_no, :due_bank, :from_account, :to_account, :amount, :channel, NULL, NULL)"),
                [{k: s[k] for k in s if k not in ("start_bank", "typology", "transaction_id", "emit_time")} for s in steps])
        self._pending = sorted(self._pending + steps, key=lambda s: (s["due_bank"], s["step_no"]))

    def assign(self, step: dict, tid: str, ts: datetime) -> None:
        """Persist (id, time) before the batch write so a retry or restart re-emits the identical row."""
        with self.engine.begin() as c:
            c.execute(text("UPDATE labels.scheme_steps SET transaction_id = :t, emit_time = :ts "
                           "WHERE scheme_id = :s AND step_no = :n"),
                      {"t": tid, "ts": ts, "s": step["scheme_id"], "n": step["step_no"]})
        step["transaction_id"], step["emit_time"] = tid, ts

    def due(self, until_bank: datetime) -> list[dict]:
        return [s for s in self._pending if s["due_bank"] < until_bank]

    def mark_emitted(self, steps: list[dict]) -> None:
        """Call after the batch holding these steps committed (write_batch flags the rows themselves)."""
        done = {(s["scheme_id"], s["step_no"]) for s in steps}
        self._pending = [s for s in self._pending if (s["scheme_id"], s["step_no"]) not in done]
        left = {s["scheme_id"] for s in self._pending}
        finished = {s["scheme_id"] for s in steps} - left
        if finished:
            with self.engine.begin() as c:
                c.execute(text("UPDATE labels.schemes SET status = 'complete' WHERE scheme_id = ANY(:ids)"),
                          {"ids": list(finished)})


def load_population(engine: Engine) -> dict[str, pd.DataFrame]:
    q = {"customers": "SELECT customer_id, income_monthly, city FROM live.customers ORDER BY customer_id",
         "accounts": "SELECT account_id, customer_id, country, status, profile::text AS profile "
                     "FROM live.accounts ORDER BY account_id",
         "devices": "SELECT device_id FROM live.devices ORDER BY device_id",
         "account_payees": "SELECT account_id, payee_account_id, kind, weight FROM live.account_payees"}
    return {k: pd.read_sql(text(v), engine) for k, v in q.items()}


class Bank:
    def __init__(self, cfg: LiveConfig, engine: Engine, graph: LiveGraph | None,
                 planner: Callable[[list[str], dict | None, float], Scheme], rng: np.random.Generator,
                 profiles: Profiles, population: dict[str, pd.DataFrame] | None = None):
        self.cfg, self.engine, self.graph, self.planner, self.rng, self.profiles = cfg, engine, graph, planner, rng, profiles
        pop = population or load_population(engine)
        self.traffic = TrafficModel(pop, profiles, rng)  # one per Bank: ids carry a per-instance prefix
        acc = pop["accounts"]
        prof = [json.loads(p) for p in acc["profile"]]
        self._total_activity = sum(p["activity_per_day"] for p in prof)
        self._country = dict(zip(acc["account_id"], acc["country"]))
        cpos = pd.Series(np.arange(len(pop["customers"])), index=pop["customers"]["customer_id"])
        self._cpos = dict(zip(acc["account_id"], cpos.reindex(acc["customer_id"]).to_numpy()))  # as TrafficModel
        self._devices = pop["devices"]["device_id"].to_numpy()
        act = np.array([p["activity_per_day"] > 0 for p in prof])
        ctl = np.array([p.get("controlled", False) for p in prof]) & act
        self._pool_ids = acc["account_id"].to_numpy()[ctl if ctl.sum() >= POOL_MIN else act]
        self._n_accounts = len(acc)
        with engine.connect() as c:
            self._ben = c.execute(text("SELECT beneficiary_id, company_id FROM live.beneficiaries ORDER BY 1")).all()
            self._sanctioned = {r[0] for r in c.execute(text(
                "SELECT entity_id FROM labels.real_entities "
                "WHERE entity_table = 'beneficiaries' AND real_source = 'opensanctions'"))}
            self._shells = [{"name": r[0], "country": r[1]} for r in c.execute(text(
                "SELECT c.company_name, c.country FROM live.companies c JOIN labels.real_entities r "
                "ON r.entity_id = c.company_id AND r.entity_table = 'companies' WHERE r.real_source = 'icij'"))]
            ctl_row = c.execute(text("SELECT bank_time, level FROM live.bank_control")).one()
        self.scheduler = SchemeScheduler(engine)
        self._bank_time: datetime = ctl_row[0] or datetime.now().replace(microsecond=0)
        self._level = ctl_row[1]
        self._clock: BankClock | None = None
        self._last_tick = time.monotonic()
        self._slow = False
        self._dropped_total = 0
        self._part_day: date | None = None
        self.maintained_day: date | None = None  # bank day whose retention last succeeded
        self.maint_failures = 0
        self._ready: queue.Queue[Scheme] = queue.Queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.planner_status = "online"

    # --- planner thread -------------------------------------------------------------------------------------
    def start_planner(self) -> None:
        self._thread = threading.Thread(target=self._plan_loop, name="planner", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()

    def plan_one(self, prng: random.Random, planner: Callable[[list[str], dict | None, float], Scheme] | None = None
                 ) -> Scheme:
        """One scheme from a fresh account pool (sized by the current level) and maybe an ICIJ shell."""
        n = min(POOL_MAX, max(POOL_MIN, round(self.cfg.levels[self._level].controlled_share * self._n_accounts)))
        pool = [str(a) for a in prng.sample(list(self._pool_ids), min(n, len(self._pool_ids)))]
        shell = prng.choice(self._shells) if self._shells and prng.random() < 0.5 else None
        return (planner or self.planner)(pool, shell, self.cfg.scheme_horizon_bank_hours * 60)

    def _plan_loop(self) -> None:
        last: float | None = None
        prng = random.Random(int(self.rng.integers(2**31)))
        while not self._stop.is_set():
            spec = self.cfg.levels[self._level]
            due = spec.plan_interval_s is not None and (last is None or time.monotonic() - last >= spec.plan_interval_s)
            if due:
                last = time.monotonic()
                try:
                    scheme = self.plan_one(prng)
                    self.planner_status = "online" if scheme.source == "llm" else "offline"
                    self._ready.put(scheme)
                except Exception:  # noqa: BLE001 - the planner must never take the bank down
                    log.exception("planner failed")
                    self.planner_status = "offline"
            self._stop.wait(0.5)

    # --- tick -----------------------------------------------------------------------------------------------
    def _status(self, **extra) -> dict:
        return {"planner": self.planner_status, "dropped": self._dropped_total, "bank_time": self._bank_time.isoformat(), **extra}

    def _save(self, status: dict, bank_time: datetime | None = None) -> None:
        with self.engine.begin() as c:
            c.execute(text("UPDATE live.bank_control SET status = CAST(:s AS jsonb)"
                           + (", bank_time = :t" if bank_time else "")),
                      {"s": json.dumps(status), **({"t": bank_time} if bank_time else {})})

    # --- maintenance thread: partitions ahead + retention, never on the tick ---------------------------------
    def maintain(self) -> float:
        """One retention pass, at most once per bank day: create partitions ahead, archive and drop expired ones.
        Returns seconds until the next attempt; a failure backs off (doubling to an hour) and ticks carry on."""
        day = self._bank_time.date()
        if day == self.maintained_day:
            return MAINT_POLL_S
        try:
            ensure_partitions(self.engine, day, 3)
            dropped = drop_old_partitions(self.engine, day - timedelta(days=self.cfg.retention_bank_days),
                                          self.cfg.archive_dir)
        except Exception:  # noqa: BLE001 - e.g. lock timeout behind a long reader, unwritable archive dir
            self.maint_failures += 1
            wait = min(MAINT_BACKOFF_MAX_S, MAINT_POLL_S * 2 ** (self.maint_failures - 1))
            log.exception("retention failed (%d in a row); retrying in %.0fs", self.maint_failures, wait)
            return wait
        if dropped:
            log.info("dropped partitions %s", dropped)
        self.maintained_day, self.maint_failures = day, 0
        return MAINT_POLL_S

    def start_maintenance(self) -> threading.Thread:
        def loop():
            while not self._stop.wait(self.maintain()):
                pass
        thread = threading.Thread(target=loop, name="retention", daemon=True)
        thread.start()
        return thread

    def tick(self) -> TickStats:
        started = time.monotonic()
        with self.engine.connect() as c:
            running, level, compression = c.execute(text(
                "SELECT running, level, compression FROM live.bank_control")).one()
        self._level = level
        reason = None if running else "stopped"
        if running and _free_disk_gb() < self.cfg.min_free_disk_gb:
            reason = "low_disk"
        if reason:
            self._clock = None  # bank time freezes while paused
            self._last_tick = started
            self._save(self._status(state="paused", paused_reason=reason, tps=0))
            return TickStats(paused_reason=reason)
        if self._clock is None:  # first tick or resume: pretend one real second already elapsed
            self._clock = BankClock(self._bank_time + timedelta(seconds=compression), compression)
        elif self._clock.compression != compression:
            self._clock.set_compression(compression)
        bank_from, bank_to = self._bank_time, max(self._clock.now(), self._bank_time + timedelta(milliseconds=1))

        if bank_to.date() != self._part_day:  # the day's partition must exist before the write; cheap if it does
            try:
                ensure_partitions(self.engine, bank_to.date(), 1)
                self._part_day = bank_to.date()
            except Exception:  # noqa: BLE001 - e.g. lock timeout: the write below fails and retries next tick
                log.exception("could not create the partition for %s", bank_to.date())

        while True:  # new schemes start now; DB writes stay on this thread
            try:
                scheme = self._ready.get_nowait()
            except queue.Empty:
                break
            self.scheduler.add(scheme, bank_from)

        elapsed = max(1.0, started - self._last_tick) if self._slow else 1.0
        expected = expected_per_second(self.profiles, self._total_activity, bank_from, compression) * elapsed
        raw = burst_count(expected, self.rng, 10**9 if self._slow else self.cfg.max_tps)
        n = min(raw, self.cfg.max_tps)
        dropped = raw - n
        self._dropped_total += dropped
        txs, logins = self.traffic.generate(n, bank_from, bank_to) if n else ([], [])
        batch = Batch(transactions=txs, logins=logins)
        self._add_beneficiaries(txs, batch)
        try:
            steps = self.scheduler.due(bank_to)
            n_normal = len(batch.transactions)  # batch.transactions is txs; _add_step appends to it
            self._prepare_steps(steps, batch, n_normal, bank_from, bank_to)
            for s in steps:
                self._add_step(s, batch, bank_from, bank_to)
            self._permute(batch.logins, "event_id")  # scheme logins must not form a trailing id block
            # write order sets ingest_seq: shuffle so scheme rows (appended last) take random seq ranks
            batch.transactions[:] = [batch.transactions[i] for i in self.rng.permutation(len(batch.transactions))]
            batch.logins[:] = [batch.logins[i] for i in self.rng.permutation(len(batch.logins))]
            wrote = write_batch(self.engine, batch).seconds
            self.scheduler.mark_emitted(steps)
        except Exception:  # noqa: BLE001 - retry next tick; steps stay pending, bank time does not advance
            log.exception("batch write failed")
            self._last_tick = started
            self._save(self._status(state="running", paused_reason=None, tps=0, last_error="write failed"))
            return TickStats()
        self._slow = wrote > 1.0
        self._last_tick = started
        self._bank_time = bank_to
        if self.graph is not None:
            try:
                self.graph.update_edges(batch.transactions)
            except Exception:  # noqa: BLE001 - Neo4j is a derived view; Postgres is the record
                log.exception("neo4j update failed")
        count = len(batch.transactions)
        self._save(self._status(state="running", paused_reason=None, tps=count), bank_to)
        return TickStats(count, len(steps), wrote, dropped)

    def _add_beneficiaries(self, txs: list[dict], batch: Batch) -> None:
        if not self._ben or not txs:
            return
        exposed: dict[str, dict] = {}
        for i in np.flatnonzero(self.rng.random(len(txs)) < BENEFICIARY_SHARE):
            ben, comp = self._ben[int(self.rng.integers(len(self._ben)))]
            tx = txs[i]
            tx["beneficiary_id"], tx["company_id"] = ben, comp
            if ben in self._sanctioned:
                exposed.setdefault(tx["sender_account_id"], tx)
        for acc, tx in exposed.items():
            batch.account_labels.append({"account_id": acc, "reason": "sanctions_exposure", "scheme_id": None,
                                         "from_bank": tx["timestamp"], "to_bank": None})

    def _permute(self, rows: list[dict], key: str) -> None:
        ids = [r[key] for r in rows]
        for r, i in zip(rows, self.rng.permutation(len(ids))):
            r[key] = ids[i]

    def _is_stale(self, tid: str) -> bool:
        """Id from a previous session's prefix whose row never reached live.transactions."""
        if tid.split("_")[1] == self.traffic.prefix:
            return False
        with self.engine.connect() as c:
            return c.execute(text("SELECT 1 FROM live.transactions WHERE transaction_id = :t"), {"t": tid}).first() is None

    def _prepare_steps(self, steps: list[dict], batch: Batch, n_normal: int, bank_from: datetime,
                       bank_to: datetime) -> None:
        """Give each step its id and time once (persisted before the write). Fresh scheme ids are shuffled in with
        the normal rows' ids so they sit at random positions of the shared counter; times are uniform microseconds
        inside the tick window."""
        fresh = {id(s) for s in steps if s["transaction_id"] is None or self._is_stale(s["transaction_id"])}
        new = [s for s in steps if id(s) in fresh]
        rows = batch.transactions[:n_normal]
        pool = [r["transaction_id"] for r in rows] + [self.traffic.next_id() for _ in new]
        pool = [pool[i] for i in self.rng.permutation(len(pool))]
        for r, tid in zip(rows, pool):
            r["transaction_id"] = tid
        for s, tid in zip(new, pool[n_normal:]):
            s["transaction_id"], s["emit_time"] = tid, None
        span = max(int((bank_to - bank_from) / timedelta(microseconds=1)), 1)
        for s in steps:
            if s["emit_time"] is None:
                self.scheduler.assign(s, s["transaction_id"],
                                      bank_from + timedelta(microseconds=int(self.rng.integers(span))))

    def _add_step(self, s: dict, batch: Batch, bank_from: datetime, bank_to: datetime) -> None:
        tid = s["transaction_id"]
        a, b = s["from_account"], s["to_account"]
        pos = self._cpos.get(a)
        known = pos is not None and pos == pos
        if not known:  # sender outside the customer base: borrow a random real customer's device
            pos = int(self.rng.integers(len(self._devices)))
        pos = int(pos)
        if known and self.rng.random() < 1 / 3:  # same login rate as normal traffic (~1 per 3 tx)
            batch.logins += self.traffic.make_logins(np.array([self.traffic.index[a]]), bank_from, bank_to)
        batch.transactions.append({
            "transaction_id": tid, "timestamp": s["emit_time"],
            "sender_account_id": a, "receiver_account_id": b,
            "beneficiary_id": None, "company_id": None, "merchant_id": None, "amount": s["amount"],
            "currency": "INR", "transaction_type": _TX_TYPE.get(s["channel"], "TRANSFER"), "channel": s["channel"],
            "sender_country": self._country.get(a, "IN"), "receiver_country": self._country.get(b, "IN"),
            "device_id": self._devices[pos], "ip_id": f"IP_{pos}", "status": "COMPLETED",
            "reference_transaction_id": None})
        batch.transaction_labels.append({"transaction_id": tid, "scheme_id": s["scheme_id"], "reason": s["typology"]})
        for acc in (a, b):
            batch.account_labels.append({"account_id": acc, "reason": "scheme_account", "scheme_id": s["scheme_id"],
                                         "from_bank": s["start_bank"], "to_bank": None})
        batch.scheme_steps_emitted.append((s["scheme_id"], s["step_no"], tid))


def _build_planner(cfg: LiveConfig, profiles: Profiles) -> Callable[[list[str], dict | None, float], Scheme]:
    examples = pattern_examples(cfg, profiles)
    rng = random.Random()
    return lambda pool, shell, horizon: plan_scheme(ollama_json, examples, pool, shell, horizon, rng)


def pattern_examples(cfg: LiveConfig, profiles: Profiles) -> list:
    """Real laundering patterns (IBM, plus SAML-D when present) the planner imitates."""
    examples = []
    ibm = cfg.data_dir / "ibm_aml" / "HI-Small_Patterns.txt"
    if ibm.exists():
        examples += parse_ibm_patterns(ibm, log_shift=profiles.inr_log_shift)
    saml = cfg.data_dir / "saml_d"
    if saml.exists():
        examples += saml_d_examples(saml, log_shift=profiles.inr_log_shift)
    if not examples:
        raise SystemExit("no laundering pattern examples found under data/ (need ibm_aml/HI-Small_Patterns.txt)")
    return examples


def setup_population(cfg: LiveConfig, engine: Engine, profiles: Profiles, rng: np.random.Generator) -> int:
    """Bootstrap live.* customers/accounts once (with real sanctioned/offshore counterparties when present)."""
    sanctions = load_sanctions(cfg.data_dir / "opensanctions" / "targets.simple.csv", round(cfg.sanction_share * cfg.accounts))
    icij = cfg.data_dir / "icij" / "full-oldb"
    offshore = load_offshore(icij, round(cfg.offshore_share * cfg.accounts)) if icij.exists() else []
    return ensure_population(engine, cfg, profiles, sanctions, offshore, rng)


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_live_config()
    engine = make_engine(cfg)
    migrate(engine)
    profiles = load_profiles()
    rng = np.random.default_rng(cfg.seed)
    setup_population(cfg, engine, profiles, rng)
    bank = Bank(cfg, engine, LiveGraph.from_env(), _build_planner(cfg, profiles), rng, profiles)
    bank.start_planner()
    bank.start_maintenance()
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    nxt = time.monotonic()
    while not stop.is_set():
        try:
            s = bank.tick()
        except Exception:  # noqa: BLE001 - one bad tick must not kill the bank
            log.exception("tick failed")
            stop.wait(1.0)
            continue
        log.info("tick tx=%d steps=%d write=%.3fs dropped=%d planner=%s%s", s.count, s.scheme_steps, s.wrote_seconds,
                 s.dropped, bank.planner_status, f" paused={s.paused_reason}" if s.paused_reason else "")
        nxt += 1.0
        stop.wait(max(0.0, nxt - time.monotonic()))
    bank.close()
    if bank.graph is not None:
        bank.graph.close()
    log.info("bank stopped cleanly")


if __name__ == "__main__":
    main()
