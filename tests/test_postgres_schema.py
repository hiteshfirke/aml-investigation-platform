from aml_simulator.exporters.postgres import build_postgres_schema_sql
from aml_simulator.schema import LABEL_DATASETS


def test_postgres_schema_contains_canonical_tables_and_indexes():
    sql = build_postgres_schema_sql()

    assert 'CREATE SCHEMA IF NOT EXISTS "public";' in sql
    assert 'CREATE SCHEMA IF NOT EXISTS "labels";' in sql
    for table in ["customers", "accounts", "transactions"]:
        assert f'CREATE TABLE IF NOT EXISTS "public"."{table}"' in sql

    assert 'FOREIGN KEY ("customer_id") REFERENCES "public"."customers"("customer_id")' in sql
    assert 'CREATE INDEX IF NOT EXISTS idx_public_transactions_timestamp' in sql
    assert 'CREATE INDEX IF NOT EXISTS idx_labels_scenario_entities_scenario_id' in sql


def test_label_tables_are_isolated_from_observable_schema():
    sql = build_postgres_schema_sql()

    for table in LABEL_DATASETS:
        assert f'CREATE TABLE IF NOT EXISTS "labels"."{table}"' in sql
        assert f'"public"."{table}"' not in sql
    assert '"scenario_id"' not in sql.split('"public"."transactions" (')[1].split(");")[0]
    assert 'FOREIGN KEY ("scenario_id") REFERENCES "labels"."criminal_scenarios"("scenario_id")' in sql


def test_timestamp_columns_are_sent_as_datetimes():
    """psycopg 3 binds strings as VARCHAR, which PostgreSQL rejects for TIMESTAMP columns."""
    import datetime

    import pandas as pd

    from aml_simulator.exporters.postgres import _prepare_dataframe

    frame = _prepare_dataframe(
        "accounts",
        pd.DataFrame({"opened_at": ["2025-07-09", "2025-07-10T08:30:00"], "closed_at": [None, None], "status": ["A", "B"]}),
        frozenset({"opened_at", "closed_at"}),
    )
    assert all(isinstance(value, datetime.datetime) for value in frame["opened_at"])
    assert frame["closed_at"].tolist() == [None, None]
    assert frame["status"].tolist() == ["A", "B"]
