import os

import pytest
from sqlalchemy import text

from live import db
from live.warmup import prepare_db, warmup_uri



def test_warmup_refuses_aml_sim_and_missing_uri(monkeypatch):
    monkeypatch.delenv("AML_WARMUP_POSTGRES_URI", raising=False)
    with pytest.raises(SystemExit):
        warmup_uri(None)
    with pytest.raises(SystemExit, match="aml_sim"):
        warmup_uri("postgresql+psycopg://u:p@localhost:5432/aml_sim")


@pytest.mark.parametrize("db", ["aml_live", "aml_sim", "aml_live_test", "warmup", "aml_warmup_old"])
def test_warmup_refuses_any_database_not_named_warmup(db):
    with pytest.raises(SystemExit, match="_warmup"):
        warmup_uri(f"postgresql+psycopg://u:p@localhost:5432/{db}")


@pytest.mark.parametrize("db", ["aml_warmup", "scratch_warmup"])
def test_warmup_accepts_warmup_databases(db):
    uri = f"postgresql+psycopg://u:p@localhost:5432/{db}"
    assert warmup_uri(uri) == uri


@pytest.mark.skipif(not os.getenv("AML_TEST_POSTGRES_URI"), reason="AML_TEST_POSTGRES_URI not set")
def test_prepare_db_refuses_non_empty_unless_fresh(engine):
    db.migrate(engine)
    db.ensure_partitions(engine, __import__("datetime").date(2026, 1, 1), 1)
    with engine.begin() as c:
        c.execute(text("INSERT INTO live.transactions (transaction_id, timestamp) VALUES ('t', '2026-01-01')"))
    with pytest.raises(SystemExit, match="--fresh"):
        prepare_db(engine, fresh=False)
    prepare_db(engine, fresh=True)
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM live.transactions")).scalar() == 0
