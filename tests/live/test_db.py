import os
import time
from datetime import date

import pandas as pd
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from live import db

URI = os.getenv("AML_TEST_POSTGRES_URI")
pytestmark = pytest.mark.skipif(not URI, reason="AML_TEST_POSTGRES_URI not set")


def test_migrate_is_idempotent(engine):
    db.migrate(engine)
    db.migrate(engine)
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM live.bank_control")).scalar() == 1
        assert c.execute(text("SELECT running, level, compression FROM live.bank_control")).one() == (False, "normal", 10)


def test_migrate_leaves_public_untouched(engine):
    with engine.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS public.sentinel"))
        c.execute(text("CREATE TABLE public.sentinel (x int)"))
        c.execute(text("INSERT INTO public.sentinel VALUES (1)"))
    try:
        db.migrate(engine)
        with engine.connect() as c:
            assert c.execute(text("SELECT x FROM public.sentinel")).scalar() == 1
    finally:
        with engine.begin() as c:
            c.execute(text("DROP TABLE public.sentinel"))


def test_ensure_partitions_creates_daily_ranges(engine):
    db.migrate(engine)
    names = db.ensure_partitions(engine, date(2026, 1, 1), 3)
    assert len(names) == 6
    assert "transactions_20260101" in names and "login_events_20260103" in names
    assert db.ensure_partitions(engine, date(2026, 1, 1), 3) == []


def test_drop_old_partitions_archives_then_drops(engine, tmp_path):
    db.migrate(engine)
    db.ensure_partitions(engine, date(2026, 1, 1), 2)
    with engine.begin() as c:
        c.execute(text("INSERT INTO live.transactions (transaction_id, timestamp, amount) "
                       "VALUES ('t1', '2026-01-01 10:00', 5.0)"))
    dropped = db.drop_old_partitions(engine, date(2026, 1, 2), tmp_path)
    assert "transactions_20260101" in dropped and "transactions_20260102" not in dropped
    assert len(pd.read_parquet(tmp_path / "transactions_20260101.parquet")) == 1
    with engine.connect() as c:
        assert c.execute(text("SELECT to_regclass('live.transactions_20260101')")).scalar() is None
        assert c.execute(text("SELECT to_regclass('live.transactions_20260102')")).scalar() is not None


def _tables(engine, name):
    with engine.connect() as c:
        return c.execute(text("SELECT to_regclass(:n)"), {"n": f"live.{name}"}).scalar()


def test_drop_gives_up_after_lock_timeout_behind_a_reader_and_finishes_on_retry(engine):
    db.migrate(engine)
    db.ensure_partitions(engine, date(2026, 1, 1), 2)
    reader = engine.connect()
    reader.execute(text("SELECT count(*) FROM live.transactions")).scalar()  # an open read transaction
    try:
        start = time.monotonic()
        with pytest.raises(OperationalError, match="lock timeout"):
            db.drop_old_partitions(engine, date(2026, 1, 2), None, lock_timeout_s=0.3, detach_wait_s=0.3)
        assert time.monotonic() - start < 5
        assert _tables(engine, "transactions_20260101") is not None
        with engine.connect() as c:  # the reader never blocked anyone else: new reads still run
            assert c.execute(text("SELECT count(*) FROM live.transactions")).scalar() == 0
    finally:
        reader.rollback()
        reader.close()
    assert "transactions_20260101" in db.drop_old_partitions(engine, date(2026, 1, 2), None)
    assert _tables(engine, "transactions_20260101") is None and _tables(engine, "transactions_20260102") is not None


def test_archive_streams_in_chunks(engine, tmp_path, monkeypatch):
    monkeypatch.setattr(db, "ARCHIVE_CHUNK_ROWS", 2)
    db.migrate(engine)
    db.ensure_partitions(engine, date(2026, 1, 1), 1)
    with engine.begin() as c:
        for i in range(5):
            c.execute(text("INSERT INTO live.transactions (transaction_id, timestamp, amount) "
                           "VALUES (:t, '2026-01-01 10:00', :a)"), {"t": f"t{i}", "a": float(i)})
    assert "transactions_20260101" in db.drop_old_partitions(engine, date(2026, 1, 2), tmp_path)
    frame = pd.read_parquet(tmp_path / "transactions_20260101.parquet")
    assert sorted(frame["transaction_id"]) == [f"t{i}" for i in range(5)] and frame["channel"].isna().all()
    assert not list(tmp_path.glob("*.part"))
