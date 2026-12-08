import os
from datetime import date

import psycopg
import pytest
from sqlalchemy import text

from live import db
from live.writer import Batch, write_batch

pytestmark = pytest.mark.skipif(not os.getenv("AML_TEST_POSTGRES_URI"), reason="AML_TEST_POSTGRES_URI not set")


def _tx(i, ts="2026-01-01 10:00:00"):
    return {"transaction_id": f"t{i}", "timestamp": ts, "sender_account_id": "a1", "receiver_account_id": "a2",
            "amount": 10.0 + i, "currency": "INR", "status": "completed"}


@pytest.fixture
def mig(engine):
    db.migrate(engine)
    db.ensure_partitions(engine, date(2026, 1, 1), 1)
    return engine


def _count(engine, table="live.transactions"):
    with engine.connect() as c:
        return c.execute(text(f"SELECT count(*) FROM {table}")).scalar()


def test_write_batch_inserts_and_assigns_increasing_seq(mig):
    res = write_batch(mig, Batch(transactions=[_tx(3), _tx(1), _tx(2)]))
    assert (res.inserted, res.duplicates) == (3, 0)
    with mig.connect() as c:
        rows = c.execute(text("SELECT transaction_id, source FROM live.transactions ORDER BY ingest_seq")).all()
    assert rows == [("t3", "generator"), ("t1", "generator"), ("t2", "generator")]


def test_duplicate_transaction_ids_ignored(mig):
    batch = Batch(transactions=[_tx(i) for i in range(3)])
    write_batch(mig, batch)
    res = write_batch(mig, batch)
    assert (res.inserted, res.duplicates) == (0, 3)
    assert _count(mig) == 3


def test_logins_labels_and_step_flags_written(mig):
    with mig.begin() as c:
        c.execute(text("INSERT INTO labels.scheme_steps (scheme_id, step_no) VALUES ('s1', 1)"))
    write_batch(mig, Batch(
        transactions=[_tx(1)],
        logins=[{"event_id": "e1", "account_id": "a1", "timestamp": "2026-01-01 09:00:00", "success": True}],
        transaction_labels=[{"transaction_id": "t1", "scheme_id": "s1", "reason": "layering"}],
        account_labels=[{"account_id": "a1", "reason": "mule", "scheme_id": "s1",
                         "from_bank": "2026-01-01 00:00:00", "to_bank": None}],
        scheme_steps_emitted=[("s1", 1, "t1")]))
    assert _count(mig, "live.login_events") == 1
    assert _count(mig, "labels.transaction_labels") == 1
    assert _count(mig, "labels.account_labels") == 1
    with mig.connect() as c:
        assert c.execute(text("SELECT emitted, transaction_id FROM labels.scheme_steps")).one() == (True, "t1")


def test_labels_rollback_with_data(mig):
    bad = Batch(transactions=[_tx(1)], transaction_labels=[{"transaction_id": None, "scheme_id": "s", "reason": "r"}])
    with pytest.raises(psycopg.errors.NotNullViolation):
        write_batch(mig, bad)
    assert _count(mig) == 0


def test_1000_rows_under_one_second(mig):
    res = write_batch(mig, Batch(transactions=[_tx(i) for i in range(1000)]))
    assert res.inserted == 1000 and res.seconds < 1.0


def test_duplicate_account_labels_ignored(mig):
    label = {"account_id": "a1", "reason": "sanctions", "scheme_id": None, "from_bank": "2026-01-01 00:00:00"}
    write_batch(mig, Batch(account_labels=[label]))
    write_batch(mig, Batch(account_labels=[label]))
    assert _count(mig, "labels.account_labels") == 1


def test_unknown_scheme_step_rolls_back_batch(mig):
    with pytest.raises(ValueError):
        write_batch(mig, Batch(transactions=[_tx(1)], scheme_steps_emitted=[("nope", 1, "t1")]))
    assert _count(mig) == 0
