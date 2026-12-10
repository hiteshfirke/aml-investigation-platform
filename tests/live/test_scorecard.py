import json
import os
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import text

from live import db
from live.scorecard import scorecard
from live.writer import Batch, write_batch

pytestmark = pytest.mark.skipif(not os.getenv("AML_TEST_POSTGRES_URI"), reason="AML_TEST_POSTGRES_URI not set")
T0 = datetime(2026, 3, 2, 12)


def _tx(tid, s, r, minutes=60):
    return {"transaction_id": tid, "timestamp": T0 + timedelta(minutes=minutes), "sender_account_id": s,
            "receiver_account_id": r, "amount": 1000.0, "currency": "INR", "status": "COMPLETED"}


def _score(conn, entity, agent, score, **data):
    conn.execute(text("INSERT INTO live.agent_scores (entity_id, agent_name, score, result_data, bank_time) "
                      "VALUES (:e, :a, :s, CAST(:d AS jsonb), :t)"),
                 {"e": entity, "a": agent, "s": score, "d": json.dumps({"risk_score": score, **data}),
                  "t": T0 + timedelta(hours=1)})


@pytest.fixture
def mig(engine):
    db.migrate(engine)
    db.ensure_partitions(engine, T0.date(), 1)
    write_batch(engine, Batch(transactions=[_tx("t1", "A", "X"), _tx("t2", "B", "Y"), _tx("t3", "C", "Z"),
                                            _tx("t4", "D", "W")]))
    with engine.begin() as c:
        c.execute(text("INSERT INTO labels.schemes (scheme_id, start_bank, end_bank) VALUES "
                       "('S_now', :a, :b), ('S_old', :c, :d)"),
                  {"a": T0, "b": T0 + timedelta(hours=2), "c": T0 - timedelta(days=2), "d": T0 - timedelta(days=1)})
        c.execute(text("INSERT INTO labels.account_labels (account_id, reason, scheme_id, from_bank) VALUES "
                       "('A', 'scheme_account', 'S_now', :a), ('B', 'sanctions_exposure', NULL, :b), "
                       "('D', 'scheme_account', 'S_old', :c)"),  # D's scheme ended before the window
                  {"a": T0, "b": T0 + timedelta(minutes=60), "c": T0 - timedelta(days=2)})
        _score(c, "A", "decision", 90, risk_level="HIGH")
        _score(c, "C", "decision", 85, risk_level="HIGH")
        _score(c, "B", "decision", 10, risk_level="LOW")
        _score(c, "t1", "transaction", 95)  # flagged transfer: counts for A and X
    return engine


def test_scorecard_counts_account_level(mig):
    with mig.connect() as c:
        card = scorecard(c, T0)
    d = card["agents"]["decision"]
    assert (d["tp"], d["fp"], d["fn"], d["tn"]) == (1, 1, 1, 5)
    assert d["precision"] == 0.5 and d["recall"] == 0.5 and d["f1"] == 0.5
    assert card["positives"] == 2 and card["accounts"] == 8
    t = card["agents"]["transaction"]
    assert (t["tp"], t["fp"], t["fn"]) == (1, 1, 1)  # A (tp), X (fp), B (fn)
    assert card["schemes"] == {"planned": 1, "caught": 1}
    assert card["decision_recall_by_reason"] == {"sanctions_exposure": {"positives": 1, "caught": 0, "recall": 0.0},
                                                 "scheme_account": {"positives": 1, "caught": 1, "recall": 1.0}}


def test_scorecard_excludes_ingest_api_accounts(mig):
    write_batch(mig, Batch(transactions=[_tx("ext", "Q", "R")]), source="ingest_api")
    with mig.begin() as c:
        _score(c, "Q", "decision", 99, risk_level="HIGH")
        c.execute(text("INSERT INTO labels.account_labels (account_id, reason, from_bank) "
                       "VALUES ('R', 'sanctions_exposure', :t)"), {"t": T0 + timedelta(minutes=60)})
        card = scorecard(c, T0)
    assert card["accounts"] == 8 and card["positives"] == 2
    d = card["agents"]["decision"]
    assert (d["tp"], d["fp"], d["fn"]) == (1, 1, 1)


def test_alert_raised_before_the_scheme_started_does_not_count_as_caught(mig):
    with mig.begin() as c:
        c.execute(text("UPDATE live.agent_scores SET bank_time = :t WHERE entity_id = 'A'"), {"t": T0 - timedelta(hours=1)})
        c.execute(text("INSERT INTO live.alerts (alert_id, account_id, first_seen_bank, last_seen_bank) "
                       "VALUES ('ALT_a', 'A', :t, :t)"), {"t": T0 - timedelta(hours=1)})
        assert scorecard(c, T0 - timedelta(hours=2))["schemes"] == {"planned": 1, "caught": 0}
