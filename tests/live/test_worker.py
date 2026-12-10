import json
import logging
import os
import threading
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest
from sqlalchemy import event, text

from backend.agents import decision as dc
from backend.agents import transaction_model as tm
from backend.agents.anomaly import RollingDetector
from live import db, worker
from live.config import LiveConfig
from live.entities import NameIndex
from live.worker import CycleStats, Worker, fetch_new, run_cycle_agents, window_rows
from live.writer import Batch, write_batch

URI = os.getenv("AML_TEST_POSTGRES_URI")
needs_db = pytest.mark.skipif(not URI, reason="AML_TEST_POSTGRES_URI not set")
T0 = datetime(2026, 3, 2, 12)


def tx(tid, sender, receiver, minutes=0, amount=1000.0, **extra):
    return {"transaction_id": tid, "timestamp": T0 + timedelta(minutes=minutes), "sender_account_id": sender,
            "receiver_account_id": receiver, "amount": amount, "currency": "INR", "transaction_type": "UPI",
            "sender_country": "IN", "receiver_country": "IN", "status": "completed", **extra}


class StubModel:
    """Stands in for the XGBoost classifier; records how many transfers it was asked to score."""

    def __init__(self):
        self.scored = []

    def predict_proba(self, features):
        self.scored.append(len(features))
        return np.tile([0.1, 0.9], (len(features), 1))

    def get_booster(self):
        return self

    def predict(self, dmatrix, pred_contribs=False):
        return np.zeros((dmatrix.num_row(), len(tm.FEATURES) + 1))


def bundle():
    return {"model": StubModel(), "threshold": 0.5, "kind": "stub"}


def run(new, window, accounts, **kw):
    args = dict(logins=[], companies=[], beneficiaries=[], graph_metrics={"hotspots": []},
                name_index=NameIndex(), model=None, weights=None)
    args.update(kw)
    return run_cycle_agents(new, window, accounts, **args)


def payload(result):
    return json.loads(result["result_data"])


# ---------- pure ----------

def test_run_cycle_agents_scores_only_new_rows_for_ml():
    history = [tx(f"H{i}", "A", "B", minutes=i) for i in range(10)]
    new = [tx("N1", "A", "B", minutes=100), tx("N2", "B", "C", minutes=101)]
    model = bundle()
    results = run(new, history + new, ["A", "B", "C"], model=model)
    assert model["model"].scored == [2]
    ml = {r["entity_id"] for r in results if r["agent_name"] == "transaction"}
    assert ml == {"N1", "N2"}


def test_window_agents_limited_to_touched_accounts():
    # A (touched) and X (not touched) both have a repeated fingerprint and >= 25 sends.
    window = [tx(f"A{i}", "A", "B", minutes=i) for i in range(26)]
    window += [tx(f"X{i}", "X", "Y", minutes=i) for i in range(26)]
    results = run(window[-1:], window, ["A", "B"])
    by_agent = {}
    for r in results:
        by_agent.setdefault(r["agent_name"], set()).add(r["entity_id"])
    assert by_agent["similarity"] == {"A"}
    assert "X" not in set().union(*by_agent.values())


def test_osint_hit_from_name_index():
    index = NameIndex()
    index._add("Evil Trading Ltd", "opensanctions", "NK-1")
    companies = [{"company_id": "COM_1", "company_name": "EVIL TRADING", "risk_profile": "low",
                  "industry": "retail", "status": "active"}]
    beneficiaries = [{"beneficiary_id": "BEN_1", "company_id": "COM_1", "risk_profile": "low",
                      "beneficiary_type": "company"}]
    new = [tx("N1", "A", "B", company_id="COM_1", beneficiary_id="BEN_1")]
    results = run(new, new, ["A", "B"], companies=companies, beneficiaries=beneficiaries, name_index=index)
    osint = {r["entity_id"]: payload(r) for r in results if r["agent_name"] == "osint"}
    assert set(osint) == {"COM_1", "BEN_1"}
    assert osint["COM_1"]["name_matches"] == [{"source": "opensanctions", "entity_id": "NK-1",
                                               "matched_name": "Evil Trading Ltd"}]
    assert osint["COM_1"]["risk_score"] >= 80


SIMILARITY_HIGH = {"weights": [0, 0, 0, 0, 10, 0], "intercept": -1, "thresholds": {"high": 0.5, "medium": 0.3}}


def test_decision_fuses_window_results_for_touched_accounts():
    weights = SIMILARITY_HIGH
    window = [tx(f"A{i}", "A", "B", minutes=i) for i in range(6)] + [tx(f"X{i}", "X", "Y", minutes=i) for i in range(6)]
    results = run(window[-1:], window, ["A", "B"], weights=weights)
    decisions = {r["entity_id"]: payload(r) for r in results if r["agent_name"] == "decision"}
    assert not {"X", "Y"} & set(decisions) and decisions["A"]["risk_level"] == "HIGH"


def test_vectors_out_are_the_inputs_the_decision_fuses():
    window = [tx(f"A{i}", "A", "B", minutes=i) for i in range(6)] + [tx(f"X{i}", "X", "Y", minutes=i) for i in range(6)]
    vectors = []
    results = run(window[-1:], window, ["A", "B"], weights=SIMILARITY_HIGH, vectors_out=vectors)
    decisions = {r["entity_id"]: payload(r) for r in results if r["agent_name"] == "decision"}
    assert {a for a, _ in vectors} == set(decisions) <= {"A", "B"}
    for account, x in vectors:  # same vector -> same probability as the stored decision
        assert round(dc.probability(SIMILARITY_HIGH, x), 4) == decisions[account]["risk_probability"]


def _population(n=200, seed=1):
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n * 6):
        a, b = rng.choice(n, 2, replace=False)
        rows.append(tx(f"N{i}", f"ACC_{a}", f"ACC_{b}", minutes=float(rng.uniform(0, 72 * 60)),
                       amount=float(rng.uniform(500, 5000))))
    hub = [tx(f"F{i}", f"ACC_{i}", "HUB", minutes=i, amount=900_000) for i in range(5)]
    return rows + hub + [tx("OUT", "HUB", "EXIT", minutes=10, amount=4_000_000)]


def test_anomaly_state_scores_touched_against_a_reference_fit():
    state = RollingDetector(refit_every=10)
    rows = _population()
    everyone = {r["sender_account_id"] for r in rows} | {r["receiver_account_id"] for r in rows}
    first = state.flagged(rows, [], everyone - {"HUB"})  # first fit, on everyone but HUB
    assert state.fits == 1 and len(first) <= 0.05 * len(everyone) + 1
    flagged = state.flagged(rows, [], {"HUB", "ACC_150"})
    assert [f["account_id"] for f in flagged] == ["HUB"] and state.fits == 1
    results = run(rows[-1:], rows, ["HUB", "EXIT"], anomaly_state=state)
    assert {r["entity_id"] for r in results if r["agent_name"] == "anomaly"} == {"HUB"}
    assert state.fits == 1  # scored without refitting


# ---------- database ----------

def _cfg():
    return LiveConfig(postgres_uri=URI, worker_interval_s=0, window_bank_hours=72)


@pytest.fixture
def live_db(engine):
    db.migrate(engine)
    db.ensure_partitions(engine, date(2026, 3, 1), 3)
    with engine.begin() as c:
        c.execute(text("UPDATE live.bank_control SET bank_time = :t"), {"t": T0 + timedelta(hours=1)})
    return engine


def _state(engine):
    with engine.connect() as c:
        return c.execute(text("SELECT last_seq, lag_seq, last_cycle_at FROM live.worker_state")).one()


def _max_seq(engine):
    with engine.connect() as c:
        return c.execute(text("SELECT max(ingest_seq) FROM live.transactions")).scalar()


def _high(account):
    return {"result_id": "AR_x", "entity_type": "ACCOUNT", "entity_id": account, "agent_name": "decision",
            "result_type": "risk_decision", "created_at": T0,
            "result_data": json.dumps({"risk_score": 95, "risk_probability": 0.95, "risk_level": "HIGH",
                                       "contributing_agents": ["scenario"]})}


@needs_db
def test_fetch_new_and_window_rows(live_db):
    write_batch(live_db, Batch(transactions=[tx("T1", "A", "B"), tx("T2", "C", "D", minutes=-2000), tx("T3", "E", "A")]))
    with live_db.connect() as c:
        rows = fetch_new(c, 0, limit=2)
        assert [r["transaction_id"] for r in rows] == ["T1", "T2"]
        assert [r["transaction_id"] for r in fetch_new(c, rows[-1]["ingest_seq"])] == ["T3"]
        got = window_rows(c, ["A", "C"], T0 - timedelta(hours=1))
    assert sorted(r["transaction_id"] for r in got) == ["T1", "T3"]


@needs_db
def test_cycle_advances_cursor_only_after_results(live_db, monkeypatch):
    write_batch(live_db, Batch(transactions=[tx(f"T{i}", "A", "B", minutes=i) for i in range(5)]))
    w = Worker(_cfg(), live_db, None, NameIndex())

    def boom(*a, **k):
        raise RuntimeError("db write failed")

    monkeypatch.setattr(worker, "upsert_scores", boom)
    with pytest.raises(RuntimeError):
        w.cycle()
    assert _state(live_db)[0] == 0
    monkeypatch.undo()
    stats = w.cycle()
    assert _state(live_db)[0] == _max_seq(live_db)
    assert stats.new_rows == 5 and stats.lag_seq == 0 and stats.accounts_touched == 2


@needs_db
def test_cycle_writes_scores_idempotently(live_db):
    write_batch(live_db, Batch(transactions=[tx(f"T{i}", "A", "B", minutes=i) for i in range(6)]))
    w = Worker(_cfg(), live_db, None, NameIndex())
    w.cycle()
    with live_db.begin() as c:
        c.execute(text("UPDATE live.worker_state SET last_seq = 0"))  # simulate a crash before the cursor moved
    w.cycle()
    with live_db.connect() as c:
        rows = c.execute(text("SELECT entity_id, agent_name, score FROM live.agent_scores")).all()
    assert ("A", "similarity", 55.0) in rows and len(rows) == len(set((r[0], r[1]) for r in rows))


@needs_db
def test_empty_cycle_updates_last_cycle_at(live_db):
    w = Worker(_cfg(), live_db, None, NameIndex())
    stats = w.cycle()
    assert stats == CycleStats(0, 0, 0, stats.seconds, 0)
    assert _state(live_db)[2] is not None


@needs_db
def test_high_account_opens_one_alert(live_db, monkeypatch):
    monkeypatch.setattr(worker, "run_cycle_agents", lambda *a, **k: [_high("A")])
    w = Worker(_cfg(), live_db, None, NameIndex())
    write_batch(live_db, Batch(transactions=[tx("T1", "A", "B")]))
    assert w.cycle().alerts_opened == 1
    with live_db.begin() as c:
        c.execute(text("UPDATE live.bank_control SET bank_time = :t"), {"t": T0 + timedelta(hours=2)})
    write_batch(live_db, Batch(transactions=[tx("T2", "A", "B", minutes=30)]))
    assert w.cycle().alerts_opened == 0
    with live_db.connect() as c:
        rows = c.execute(text("SELECT account_id, status, first_seen_bank, last_seen_bank FROM live.alerts")).all()
    assert len(rows) == 1
    assert rows[0][:3] == ("A", "open", T0 + timedelta(hours=1)) and rows[0][3] == T0 + timedelta(hours=2)


@needs_db
def test_high_after_a_closed_alert_opens_a_new_alert(live_db, monkeypatch):
    monkeypatch.setattr(worker, "run_cycle_agents", lambda *a, **k: [_high("A")])
    w = Worker(_cfg(), live_db, None, NameIndex())
    write_batch(live_db, Batch(transactions=[tx("T1", "A", "B")]))
    assert w.cycle().alerts_opened == 1
    with live_db.begin() as c:
        c.execute(text("UPDATE live.alerts SET status = 'closed'"))
        c.execute(text("UPDATE live.bank_control SET bank_time = :t"), {"t": T0 + timedelta(hours=5)})
    write_batch(live_db, Batch(transactions=[tx("T2", "A", "B", minutes=240)]))
    assert w.cycle().alerts_opened == 1  # the account offended again: a fresh alert, the closed one stays closed
    write_batch(live_db, Batch(transactions=[tx("T3", "A", "B", minutes=241)]))
    assert w.cycle().alerts_opened == 0  # ...and later HIGHs update the new open alert
    with live_db.connect() as c:
        rows = c.execute(text("SELECT status, first_seen_bank, last_seen_bank FROM live.alerts "
                              "WHERE account_id = 'A' ORDER BY first_seen_bank")).all()
    assert rows == [("closed", T0 + timedelta(hours=1), T0 + timedelta(hours=1)),
                    ("open", T0 + timedelta(hours=5), T0 + timedelta(hours=5))]


@needs_db
def test_agents_never_query_labels_or_public(live_db, monkeypatch):
    write_batch(live_db, Batch(transactions=[tx(f"T{i}", "A", "B", minutes=i) for i in range(6)]))
    monkeypatch.setattr(worker.llm_investigator, "generate", lambda case: {"summary": "ok"})
    seen = []
    listener = lambda conn, cursor, statement, *a: seen.append(statement)  # noqa: E731
    event.listen(live_db, "before_cursor_execute", listener)
    try:
        w = Worker(_cfg(), live_db, None, NameIndex(), model=bundle(), weights=SIMILARITY_HIGH)
        assert w.cycle().alerts_opened >= 1
        assert w.investigate_next()
    finally:
        event.remove(live_db, "before_cursor_execute", listener)
    assert any("live.investigations" in s for s in seen)
    assert not [s for s in seen if "labels." in s or "public." in s]


def _investigations(engine):
    with engine.connect() as c:
        return c.execute(text("SELECT i.alert_id, a.account_id, i.status, i.narrative FROM live.investigations i "
                              "JOIN live.alerts a USING (alert_id) ORDER BY a.account_id")).all()


@needs_db
def test_investigator_picks_up_alerts_opened_while_it_was_down(live_db, monkeypatch):
    monkeypatch.setattr(worker, "run_cycle_agents", lambda *a, **k: [_high("A"), _high("C")])
    write_batch(live_db, Batch(transactions=[tx(f"T{i}", "A", "B", minutes=i, amount=50_000) for i in range(3)]
                               + [tx("T9", "C", "D", minutes=5)]))
    Worker(_cfg(), live_db, None, NameIndex()).cycle()  # the worker that opened them is gone (restart)
    w = Worker(_cfg(), live_db, None, NameIndex())
    cases = []
    monkeypatch.setattr(worker.llm_investigator, "generate", lambda case: cases.append(case) or {"summary": "ok"})
    assert w.investigate_next() and w.investigate_next()
    assert not w.investigate_next()  # nothing pending: an investigated alert is not redone
    assert len(cases) == 2
    rows = _investigations(live_db)
    assert [(r[1], r[2], r[3]["summary"]) for r in rows] == [("A", "done", "ok"), ("C", "done", "ok")]
    trail_a = next(c for c in cases if any(s["sender"] == "A" for s in c["trail"]))["trail"]
    assert {s["transaction_id"] for s in trail_a} == {"T0", "T1", "T2"}


@needs_db
def test_failed_investigation_backs_off_and_alert_stays_open(live_db, monkeypatch, caplog):
    monkeypatch.setattr(worker, "run_cycle_agents", lambda *a, **k: [_high("A")])
    write_batch(live_db, Batch(transactions=[tx("T1", "A", "B")]))
    w = Worker(_cfg(), live_db, None, NameIndex())
    w.cycle()

    def fail(case):
        raise RuntimeError("model crashed")

    monkeypatch.setattr(worker.llm_investigator, "generate", fail)
    with caplog.at_level(logging.ERROR):
        assert w.investigate_next()
    assert "model crashed" in caplog.text
    assert not w.investigate_next()  # backing off: no hot loop on the same alert
    with live_db.connect() as c:
        assert c.execute(text("SELECT status, investigation_attempts FROM live.alerts")).one() == ("open", 1)
        c.execute(text("UPDATE live.alerts SET investigate_after = now() - interval '1 second'"))
        c.commit()
    monkeypatch.setattr(worker.llm_investigator, "generate", lambda case: {"summary": "ok"})
    assert w.investigate_next()  # eligible again after the backoff
    assert [r[2] for r in _investigations(live_db)] == ["done"]


class _SlowCommit:
    """A raw DB connection whose commit waits for `gate`, to make a writer commit late."""

    def __init__(self, raw, reached, gate):
        self._raw, self._reached, self._gate = raw, reached, gate

    def __getattr__(self, name):
        return getattr(self._raw, name)

    def commit(self):
        self._reached.set()
        assert self._gate.wait(10)
        self._raw.commit()


@needs_db
def test_rows_of_a_late_committing_writer_are_still_processed(live_db, monkeypatch):
    processed = []
    monkeypatch.setattr(worker, "run_cycle_agents",
                        lambda new, *a, **k: processed.extend(r["transaction_id"] for r in new) or [])
    reached, gate = threading.Event(), threading.Event()
    slow = SimpleNamespace(raw_connection=lambda: _SlowCommit(live_db.raw_connection(), reached, gate))
    first = threading.Thread(target=write_batch, args=(slow, Batch(transactions=[tx("EARLY", "A", "B")])))
    first.start()
    assert reached.wait(10)  # EARLY inserted (seq drawn), not yet committed
    second = threading.Thread(target=write_batch, args=(live_db, Batch(transactions=[tx("LATE", "C", "D")])))
    second.start()
    second.join(0.5)
    w = Worker(_cfg(), live_db, None, NameIndex())
    w.cycle()  # runs while EARLY is still uncommitted
    gate.set()
    first.join(10)
    second.join(10)
    while w.cycle().new_rows:
        pass
    assert sorted(processed) == ["EARLY", "LATE"]


def _backlog(engine, n):
    rows = [tx(f"B{i}", f"S{i % 997}", f"R{i % 991}", minutes=i % 50) for i in range(n)]
    write_batch(engine, Batch(transactions=rows))


def _catch_up(engine, n, limit, monkeypatch):
    monkeypatch.setattr(worker, "run_cycle_agents", lambda *a, **k: [])
    _backlog(engine, n)
    w = Worker(_cfg(), engine, None, NameIndex(), batch_limit=limit)
    return [w.cycle() for _ in range(-(-n // limit))]


@needs_db
def test_catch_up_small_backlog_in_chunks(live_db, monkeypatch):
    stats = _catch_up(live_db, 1_200, 500, monkeypatch)
    assert [s.new_rows for s in stats] == [500, 500, 200]
    assert [s.lag_seq for s in stats] == [700, 200, 0]


@needs_db
def test_catch_up_processes_backlog_in_chunks(live_db, monkeypatch):
    stats = _catch_up(live_db, 120_000, 50_000, monkeypatch)
    assert [s.new_rows for s in stats] == [50_000, 50_000, 20_000]
    assert stats[-1].lag_seq == 0


@needs_db
def test_cycle_records_lag_seconds_in_bank_time(live_db, monkeypatch):
    monkeypatch.setattr(worker, "run_cycle_agents", lambda *a, **k: [])
    write_batch(live_db, Batch(transactions=[tx(f"L{i}", "A", "B", minutes=i) for i in range(10)]))
    w = Worker(_cfg(), live_db, None, NameIndex(), batch_limit=4)

    def lag_seconds():
        with live_db.connect() as c:
            return c.execute(text("SELECT lag_seconds FROM live.worker_state")).scalar()

    w.cycle()  # processed minutes 0-3, newest waiting is minute 9
    assert lag_seconds() == 6 * 60
    w.cycle()
    w.cycle()  # caught up
    assert lag_seconds() == 0
    w.cycle()  # empty cycle
    assert lag_seconds() == 0


@needs_db
def test_worker_lock_is_single_instance():
    from sqlalchemy import create_engine
    from live.writer import TX_WRITE_LOCK

    assert worker.WORKER_LOCK != TX_WRITE_LOCK
    engine = create_engine(URI)
    first = worker.acquire_worker_lock(engine)
    try:
        assert first is not None
        assert worker.acquire_worker_lock(engine) is None  # a second worker is refused while the first runs
    finally:
        first.close()
    again = worker.acquire_worker_lock(engine)  # released with the first worker's connection
    assert again is not None
    again.close()
    engine.dispose()
