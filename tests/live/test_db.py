import os
from datetime import date

import pandas as pd
import pytest
from sqlalchemy import create_engine, text

from live import db

URI = os.getenv("AML_TEST_POSTGRES_URI")
pytestmark = pytest.mark.skipif(not URI, reason="AML_TEST_POSTGRES_URI not set")


def _reset(engine):
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS live CASCADE"))
        c.execute(text("DROP SCHEMA IF EXISTS labels CASCADE"))


@pytest.fixture
def engine():
    eng = create_engine(URI)
    _reset(eng)
    yield eng
    _reset(eng)
    eng.dispose()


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
