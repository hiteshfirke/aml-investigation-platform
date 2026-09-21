from aml_simulator.exporters.postgres import build_postgres_schema_sql


def test_postgres_schema_contains_canonical_tables_and_indexes():
    sql = build_postgres_schema_sql()

    assert 'CREATE SCHEMA IF NOT EXISTS "public";' in sql
    for table in ["customers", "accounts", "transactions", "criminal_scenarios", "ground_truth"]:
        assert f'CREATE TABLE IF NOT EXISTS "public"."{table}"' in sql

    assert 'FOREIGN KEY ("customer_id") REFERENCES "customers"("customer_id")' in sql
    assert 'CREATE INDEX IF NOT EXISTS idx_public_transactions_timestamp' in sql
    assert 'CREATE INDEX IF NOT EXISTS idx_public_scenario_entities_scenario_id' in sql
