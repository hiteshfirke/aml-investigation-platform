"""AML worker: tails live.transactions by ingest_seq, runs the agents on new rows and a rolling window,
writes scores and alerts, and feeds the LLM investigator on its own thread.

Reads only `live.*` (never `labels.*` or the `public` simulation tables).

    python -m live.worker
"""
from __future__ import annotations

import json
import logging
import signal
import threading
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, Engine, text

from backend.agents import decision, llm_investigator, transaction_model
from backend.agents.anomaly import RollingDetector
from backend.agents.investigation import Case, _shared_devices, assign_roles, build_cases, trace_funds
from backend.agents.scoring import (
    anomaly_agent, behavior_agent, combined_risk_agent, graph_agent, ml_transaction_agent, osint_agent,
    scenario_agent, similarity_agent, transaction_agent,
)
from backend.agents.typologies import to_transfers
from live.config import LiveConfig, load_live_config
from live.db import make_engine, migrate
from live.entities import NameIndex
from live.graph import LiveGraph

log = logging.getLogger(__name__)

BATCH_LIMIT = 50_000
INVESTIGATOR_POLL_S = 2.0
RETRY_MAX_S = 3600  # failed investigations back off 60 s, 120 s, ... up to an hour
CASE_TRAIL_MAX = 50  # transfers sent to the LLM for an alert that matched no typology case
# Live-trained by `python -m live.warmup`; the batch path keeps models/transaction_model.json + decision_weights.json.
_MODELS = Path(__file__).resolve().parents[1] / "models"
LIVE_MODEL_PATH = _MODELS / "live_transaction_model.json"
LIVE_WEIGHTS_PATH = _MODELS / "live_decision_weights.json"
ANOMALY_REFERENCE_PATH = _MODELS / "live_anomaly_reference.json"
WORKER_LOCK = 0x574F524B  # session advisory lock key ("WORK"): one worker per database (not TX_WRITE_LOCK)


@dataclass
class CycleStats:
    new_rows: int
    accounts_touched: int
    alerts_opened: int
    seconds: float
    lag_seq: int


def _rows(conn: Connection, sql: str, **params) -> list[dict]:
    return [dict(r) for r in conn.execute(text(sql), params).mappings()]


def fetch_new(conn: Connection, after_seq: int, limit: int = BATCH_LIMIT) -> list[dict]:
    return _rows(conn, "SELECT * FROM live.transactions WHERE ingest_seq > :after ORDER BY ingest_seq LIMIT :limit",
                 after=after_seq, limit=limit)


def window_rows(conn: Connection, accounts: list[str], since_bank: datetime) -> list[dict]:
    return _rows(conn, "SELECT * FROM live.transactions WHERE timestamp >= :since "
                       "AND (sender_account_id = ANY(:a) OR receiver_account_id = ANY(:a))",
                 a=list(accounts), since=since_bank)


def _payload(result: dict) -> dict:
    data = result.get("result_data")
    return json.loads(data) if isinstance(data, str) else (data or {})


def _touches(result: dict, touched: set[str]) -> bool:
    if result["agent_name"] == "scenario":
        return bool(touched & set(_payload(result).get("accounts") or [result["entity_id"]]))
    return result["entity_id"] in touched


def run_cycle_agents(new_rows: list[dict], window: list[dict], accounts: list[str], logins: list[dict],
                     companies: list[dict], beneficiaries: list[dict], graph_metrics: dict, name_index: NameIndex,
                     model: dict | None, weights: dict | None, account_rows: list[dict] = (),
                     prior_results: list[dict] = (), anomaly_state: RollingDetector | None = None,
                     timings: dict[str, float] | None = None, vectors_out: list | None = None) -> list[dict]:
    """One cycle of agent results in the `_result` shape (decision included).

    ML scores only `new_rows` (the window is its feature history); window agents run on `window` and keep
    results for the touched `accounts` only; OSINT checks the cycle's companies/beneficiaries by name.
    `prior_results` are earlier ML findings on window transactions, so the decision fuses the latest scores.
    `anomaly_state` scores touched accounts against a periodically refit population (spec 6.1) instead of
    refitting the detectors on every window.
    `vectors_out` (warm-up only) receives (account, decision input vector) for each touched account: exactly
    what the Decision Agent fuses this cycle, so its weights can be fit on serve-time inputs.
    """
    touched = set(accounts)
    new_ids = {str(r["transaction_id"]) for r in new_rows}
    seen = {str(r["transaction_id"]) for r in window}
    window = window + [r for r in new_rows if str(r["transaction_id"]) not in seen]
    timings = {} if timings is None else timings

    def timed(name, fn, *args):
        start = time.perf_counter()
        out = fn(*args)
        timings[name] = time.perf_counter() - start
        return out

    if model:
        results = timed("transaction", ml_transaction_agent, window, list(account_rows), model, new_ids)
    else:
        results = timed("transaction", transaction_agent, new_rows)
    window_results = timed("behavior", behavior_agent, window, logins)
    window_results += timed("anomaly", anomaly_agent, window, list(account_rows), anomaly_state, touched)
    window_results += timed("graph", graph_agent, graph_metrics)
    window_results += timed("similarity", similarity_agent, window)
    window_results += timed("scenario", scenario_agent, window, list(account_rows))
    results += [r for r in window_results if _touches(r, touched)]
    results += timed("osint", osint_agent, companies, beneficiaries, name_index)
    evidence = results + list(prior_results)
    if vectors_out is not None:
        vectors_out += [(a, decision.live_vector(item)) for a, item in decision.account_evidence(evidence, window).items()
                        if a in touched]
    fused = (timed("decision", decision.decision_agent, evidence, window, weights) if weights
             else timed("decision", combined_risk_agent, evidence))
    return results + [r for r in fused if r["entity_id"] in touched]


def upsert_scores(conn: Connection, results: list[dict], bank_time: datetime) -> None:
    """Latest score per (entity, agent); the highest wins when an agent reports an entity twice in one cycle."""
    best: dict[tuple[str, str], tuple[float, str]] = {}
    for r in results:
        data = r["result_data"] if isinstance(r["result_data"], str) else json.dumps(r["result_data"])
        score = float(_payload(r).get("risk_score") or 0)
        key = (str(r["entity_id"]), r["agent_name"])
        if key not in best or score > best[key][0]:
            best[key] = (score, data)
    if not best:
        return
    conn.execute(text(
        "INSERT INTO live.agent_scores (entity_id, agent_name, score, result_data, bank_time, updated_at) "
        "VALUES (:e, :a, :s, CAST(:d AS JSONB), :t, now()) ON CONFLICT (entity_id, agent_name) DO UPDATE SET "
        "score = EXCLUDED.score, result_data = EXCLUDED.result_data, bank_time = EXCLUDED.bank_time, updated_at = now()"),
        [{"e": e, "a": a, "s": s, "d": d, "t": bank_time} for (e, a), (s, d) in best.items()])


def upsert_alerts(conn: Connection, results: list[dict], bank_time: datetime) -> int:
    """One active alert per High account; returns how many this call opened. A closed alert is never reopened:
    a new HIGH on its account opens a new alert (new id, new investigation), the closed one keeps its record."""
    opened = 0
    for r in results:
        p = _payload(r)
        if r["agent_name"] != "decision" or p.get("risk_level") != "HIGH":
            continue
        prob = p.get("risk_probability", (p.get("risk_score") or 0) / 100)
        row = conn.execute(text(
            "INSERT INTO live.alerts (alert_id, account_id, risk_level, probability, agents, first_seen_bank, "
            "last_seen_bank, status) VALUES (:id, :acc, 'HIGH', :p, CAST(:ag AS JSONB), :t, :t, 'open') "
            "ON CONFLICT (account_id) WHERE status <> 'closed' DO UPDATE SET risk_level = EXCLUDED.risk_level, "
            "probability = EXCLUDED.probability, agents = EXCLUDED.agents, last_seen_bank = EXCLUDED.last_seen_bank "
            "RETURNING (xmax = 0) AS inserted"),
            {"id": f"ALT_{uuid.uuid4().hex[:12]}", "acc": r["entity_id"], "p": prob,
             "ag": json.dumps(p.get("contributing_agents", [])), "t": bank_time}).scalar()
        opened += bool(row)
    return opened


def alert_case(conn: Connection, alert: dict, window_bank_hours: float) -> dict:
    """The investigation case behind one alert (case_id = alert_id): the typology case containing the account
    in its recent window, else the account's own recent trail. Shared by the investigator and the case API."""
    account = alert["account_id"]
    rows = window_rows(conn, [account], alert["last_seen_bank"] - timedelta(hours=window_bank_hours))
    parties = list({a for r in rows for a in (r["sender_account_id"], r["receiver_account_id"]) if a})
    accounts = _rows(conn, "SELECT account_id, status FROM live.accounts WHERE account_id = ANY(:a)", a=parties)
    case = next((c for c in build_cases(rows, accounts) if account in c.roles), None)
    if case is None:  # High on fused signals without a typology pattern: the account's own recent trail
        transfers = to_transfers(rows)[-CASE_TRAIL_MAX:]
        case = Case("", "unclassified", sorted(alert["agents"]), transfers, assign_roles(transfers),
                    trace_funds(transfers), sorted({t.company_id for t in transfers if t.company_id}),
                    _shared_devices(transfers))
    out = case.to_dict() if case.transfers else {"trail": [], "roles": {}, "holdings": {}, "typology": "unclassified"}
    flows: dict[str, dict[str, float]] = defaultdict(lambda: {"in": 0.0, "out": 0.0})
    for step in out["trail"]:
        flows[step["sender"]]["out"] += step["amount"]
        flows[step["receiver"]]["in"] += step["amount"]
    return {**out, "case_id": alert["alert_id"],
            "typology_label": out["typology"].replace("_", " ").capitalize(),
            "risk_score": round(100 * float(alert["probability"])),
            "accounts": [{"account_id": a, "role": role, "amount_in": round(flows[a]["in"], 2),
                          "amount_out": round(flows[a]["out"], 2), "amount_held": out["holdings"].get(a, 0.0)}
                         for a, role in out["roles"].items()]}


class Worker:
    def __init__(self, cfg: LiveConfig, engine: Engine, graph: LiveGraph | None, name_index: NameIndex,
                 model: dict | None = None, weights: dict | None = None, batch_limit: int = BATCH_LIMIT):
        self.cfg, self.engine, self.graph, self.name_index = cfg, engine, graph, name_index
        self.model, self.weights, self.batch_limit = model, weights, batch_limit
        self.last_timings: dict[str, float] = {}
        self.anomaly_state = RollingDetector()
        self.decision_log: list[tuple[datetime, str, list[float]]] | None = None  # warm-up: per-cycle inputs

    def _inputs(self, conn: Connection, new: list[dict], touched: list[str], since: datetime) -> dict:
        window = window_rows(conn, touched, since)
        parties = list({a for r in window + new for a in (r["sender_account_id"], r["receiver_account_id"]) if a})
        new_ids = {r["transaction_id"] for r in new}
        old_ids = list({r["transaction_id"] for r in window} - new_ids)
        ben_ids = list({r["beneficiary_id"] for r in new if r.get("beneficiary_id")})
        beneficiaries = _rows(conn, "SELECT * FROM live.beneficiaries WHERE beneficiary_id = ANY(:b)", b=ben_ids)
        com_ids = list({r["company_id"] for r in new + beneficiaries if r.get("company_id")})
        return {
            "window": window,
            "logins": _rows(conn, "SELECT * FROM live.login_events WHERE account_id = ANY(:a) AND timestamp >= :s",
                            a=touched, s=since),
            "companies": _rows(conn, "SELECT * FROM live.companies WHERE company_id = ANY(:c)", c=com_ids),
            "beneficiaries": beneficiaries,
            "account_rows": _rows(conn, "SELECT account_id, status FROM live.accounts WHERE account_id = ANY(:a)",
                                  a=parties),
            "prior_results": [
                {"result_id": f"prior_{r['entity_id']}", "entity_type": "TRANSACTION", "entity_id": r["entity_id"],
                 "agent_name": "transaction", "result_data": r["result_data"]}
                for r in _rows(conn, "SELECT entity_id, result_data FROM live.agent_scores "
                                     "WHERE agent_name = 'transaction' AND entity_id = ANY(:ids)", ids=old_ids)],
        }

    def cycle(self) -> CycleStats:
        start = time.perf_counter()
        with self.engine.begin() as conn:
            last_seq = conn.execute(text("SELECT last_seq FROM live.worker_state WHERE id = 1")).scalar()
            new = fetch_new(conn, last_seq, self.batch_limit)
            if not new:
                conn.execute(text("UPDATE live.worker_state SET last_cycle_at = now(), lag_seq = 0, lag_seconds = 0 "
                                  "WHERE id = 1"))
                return CycleStats(0, 0, 0, time.perf_counter() - start, 0)
            touched = sorted({a for r in new for a in (r["sender_account_id"], r["receiver_account_id"]) if a})
            bank_time = (conn.execute(text("SELECT bank_time FROM live.bank_control WHERE id = 1")).scalar()
                         or max(r["timestamp"] for r in new))
            inputs = self._inputs(conn, new, touched, bank_time - timedelta(hours=self.cfg.window_bank_hours))
            metrics = self.graph.metrics(touched) if self.graph is not None else {"hotspots": []}
            timings: dict[str, float] = {}
            vectors = None if self.decision_log is None else []
            results = run_cycle_agents(
                new, inputs["window"], touched, inputs["logins"], inputs["companies"], inputs["beneficiaries"],
                metrics, self.name_index, self.model, self.weights, account_rows=inputs["account_rows"],
                prior_results=inputs["prior_results"], anomaly_state=self.anomaly_state, timings=timings,
                vectors_out=vectors)
            if vectors:
                self.decision_log += [(bank_time, a, v) for a, v in vectors]
            upsert_scores(conn, results, bank_time)
            opened = upsert_alerts(conn, results, bank_time)
            seq = max(r["ingest_seq"] for r in new)
            lag = conn.execute(text("SELECT coalesce(max(ingest_seq), 0) FROM live.transactions")).scalar() - seq
            # lag_seconds is in bank seconds: the newest bank timestamp still waiting minus the newest one processed
            # (rows carry only bank time, no wall-clock ingest time). 0 when caught up.
            waiting = conn.execute(text("SELECT max(timestamp) FROM live.transactions WHERE ingest_seq > :s"),
                                   {"s": seq}).scalar() if lag else None
            lag_s = max(0.0, (waiting - max(r["timestamp"] for r in new)).total_seconds()) if waiting else 0.0
            conn.execute(text("UPDATE live.worker_state SET last_seq = :s, last_cycle_at = now(), lag_seq = :l, "
                              "lag_seconds = :ls WHERE id = 1"), {"s": seq, "l": lag, "ls": lag_s})
        self.last_timings = timings
        return CycleStats(len(new), len(touched), opened, time.perf_counter() - start, lag)

    # ---------- investigator ----------

    def _case(self, conn: Connection, alert: dict) -> dict:
        return alert_case(conn, alert, self.cfg.window_bank_hours)

    def investigate_next(self) -> bool:
        """Investigate the oldest open alert without an investigation (and not backing off); False if none.

        The alerts table is the queue, so alerts opened while the investigator was down or busy are not lost.
        """
        with self.engine.connect() as conn:
            alert = conn.execute(text(
                "SELECT alert_id, account_id, probability, agents, last_seen_bank FROM live.alerts a "
                "WHERE status = 'open' AND (investigate_after IS NULL OR investigate_after <= now()) "
                "AND NOT EXISTS (SELECT 1 FROM live.investigations i WHERE i.alert_id = a.alert_id) "
                "ORDER BY first_seen_bank, alert_id LIMIT 1")).mappings().first()
        if alert is None:
            return False
        self.investigate(dict(alert))
        return True

    def investigate(self, alert: dict) -> None:
        """Narrative for one alert into live.investigations. A failure is logged, the alert stays open and
        is retried after a backoff (so one bad alert cannot hot-loop the investigator)."""
        try:
            with self.engine.connect() as conn:
                case = self._case(conn, alert)
            narrative = llm_investigator.generate(case)
            with self.engine.begin() as conn:
                conn.execute(text(
                    "INSERT INTO live.investigations (investigation_id, alert_id, status, narrative) "
                    "VALUES (:i, :a, 'done', CAST(:n AS JSONB)) ON CONFLICT (investigation_id) DO UPDATE SET "
                    "status = EXCLUDED.status, narrative = EXCLUDED.narrative, updated_at = now()"),
                    {"i": f"INV_{alert['alert_id']}", "a": alert["alert_id"], "n": json.dumps(narrative, default=str)})
        except Exception:  # noqa: BLE001 - the investigator thread must outlive any one case
            log.exception("investigation failed for alert %s", alert.get("alert_id"))
            try:
                with self.engine.begin() as conn:
                    conn.execute(text(
                        "UPDATE live.alerts SET investigation_attempts = investigation_attempts + 1, "
                        "investigate_after = now() + make_interval(secs => least(:cap, 60 * 2 ^ investigation_attempts)) "
                        "WHERE alert_id = :a"), {"a": alert["alert_id"], "cap": RETRY_MAX_S})
            except Exception:  # noqa: BLE001 - DB down too: the alert is simply picked up again later
                log.exception("could not record the failed attempt for alert %s", alert.get("alert_id"))

    def start_investigator(self, stop: threading.Event) -> threading.Thread:
        """One alert at a time on its own thread, never on the cycle path."""
        def loop():
            while not stop.is_set():
                try:
                    busy = self.investigate_next()
                except Exception:  # noqa: BLE001 - e.g. DB connection lost while polling
                    log.exception("investigator poll failed")
                    busy = False
                if not busy:
                    stop.wait(INVESTIGATOR_POLL_S)

        thread = threading.Thread(target=loop, name="llm-investigator", daemon=True)
        thread.start()
        return thread

    def run(self, stop: threading.Event) -> None:
        failures = 0
        while not stop.is_set():
            try:
                s = self.cycle()
            except Exception:  # noqa: BLE001 - e.g. DB connection lost: back off, cursor not advanced
                failures += 1
                log.exception("cycle failed (%d in a row)", failures)
                stop.wait(min(30, 2 ** failures))
                continue
            failures = 0
            if s.new_rows:
                log.info("cycle rows=%d accounts=%d alerts=%d %.2fs lag_seq=%d agents=%s", s.new_rows,
                         s.accounts_touched, s.alerts_opened, s.seconds, s.lag_seq,
                         {k: round(v, 3) for k, v in self.last_timings.items()})
            if not s.lag_seq:  # behind: next chunk immediately
                stop.wait(self.cfg.worker_interval_s)


def load_name_index(cfg: LiveConfig) -> NameIndex:
    sanctions, icij = cfg.data_dir / "opensanctions" / "targets.simple.csv", cfg.data_dir / "icij" / "full-oldb"
    if not sanctions.exists() or not icij.exists():
        log.warning("OSINT name lists missing under %s; name matching disabled", cfg.data_dir)
        return NameIndex()
    start = time.perf_counter()
    index = NameIndex.build(sanctions, icij)
    log.info("name index: %d names in %.0fs", len(index), time.perf_counter() - start)
    return index


def acquire_worker_lock(engine: Engine) -> Connection | None:
    """Hold WORKER_LOCK on a dedicated connection for the process lifetime; None if another worker holds it.
    The lock is session-level, so it survives the commit (no idle transaction) and drops when the connection closes."""
    conn = engine.connect()
    conn.detach()  # out of the pool: close() really closes the session, which releases the lock
    got = conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": WORKER_LOCK}).scalar()
    conn.commit()
    if not got:
        conn.close()
        return None
    return conn


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_live_config()
    engine = make_engine(cfg)
    migrate(engine)
    lock = acquire_worker_lock(engine)
    if lock is None:
        log.error("another live.worker already runs against this database (advisory lock %#x held); exiting",
                  WORKER_LOCK)
        raise SystemExit(1)
    graph = LiveGraph.from_env()
    worker = Worker(cfg, engine, graph, load_name_index(cfg), transaction_model.load(LIVE_MODEL_PATH),
                    decision.load(LIVE_WEIGHTS_PATH))
    worker.anomaly_state = RollingDetector.from_reference(ANOMALY_REFERENCE_PATH)  # no cold start on restart
    stop = threading.Event()  # handlers set after the slow index load, so Ctrl-C there still interrupts it
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    worker.start_investigator(stop)
    worker.run(stop)
    if graph is not None:
        graph.close()
    lock.close()
    engine.dispose()
    log.info("worker stopped cleanly")


if __name__ == "__main__":
    main()
