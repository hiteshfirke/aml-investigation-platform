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


def test_cycle_labels_and_alert_metrics_follow_serve_semantics():
    from datetime import datetime, timedelta

    from live.warmup import alert_metrics, cycle_labels

    t0 = datetime(2026, 3, 6)
    labels = [("S1", "scheme_account", "SCH1", t0, t0 + timedelta(hours=2)),
              ("S2", "scheme_account", "SCH1", t0, t0 + timedelta(hours=2)),
              ("X", "sanctions_exposure", None, t0, t0)]
    hi, lo = [1, 1, 0, 0, 0, 2, 0], [0, 0, 0, 0, 0, 0, 0]
    log_rows = [(t0 - timedelta(hours=1), "S1", hi),  # before its scheme: a negative cycle
                (t0 + timedelta(hours=1), "S1", hi), (t0 + timedelta(hours=1), "S2", lo),
                (t0 + timedelta(hours=1), "N1", hi), (t0 + timedelta(hours=1), "N2", lo),
                (t0 + timedelta(hours=80), "X", lo)]  # past the window after its label
    assert [y for _, _, y in cycle_labels(log_rows, labels, 72)] == [0, 1, 1, 0, 0, 0]
    weights = {"weights": [5, 5, 0, 0, 0, 0, 5], "intercept": -4, "thresholds": {"high": 0.5, "medium": 0.1}}
    m = alert_metrics(log_rows, weights, labels, {"S1", "S2", "X", "N1", "N2"}, t0)
    assert m["recall_by_reason"]["scheme_account"] == {"positives": 2, "alerted": 1, "recall": 0.5}
    assert m["recall_by_reason"]["sanctions_exposure"]["recall"] == 0.0
    assert m["schemes"] == {"active": 1, "caught": 1}
    assert (m["normal_accounts"], m["normal_alerted"], m["precision"]) == (2, 1, 0.5)
