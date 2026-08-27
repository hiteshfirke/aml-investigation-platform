from __future__ import annotations

from typing import Any

import pandas as pd

from aml_simulator.schema import DATASET_SCHEMA


PRIMARY_KEYS = {
    "customers": ["customer_id"],
    "accounts": ["account_id"],
    "companies": ["company_id"],
    "company_ownership": ["ownership_id"],
    "merchants": ["merchant_id"],
    "devices": ["device_id"],
    "ip_addresses": ["ip_id"],
    "beneficiaries": ["beneficiary_id"],
    "account_devices": ["id"],
    "account_beneficiaries": ["id"],
    "transactions": ["transaction_id"],
    "login_events": ["event_id"],
    "criminal_scenarios": ["scenario_id"],
    "scenario_entities": ["id"],
    "ground_truth": ["ground_truth_id"],
    "agent_results": ["result_id"],
}

INDEX_COLUMNS = {
    "customers": ["customer_id", "country", "risk_profile", "status"],
    "accounts": ["customer_id", "country", "status", "account_type"],
    "companies": ["company_id", "country", "status", "industry"],
    "company_ownership": ["company_id", "customer_id", "start_date"],
    "merchants": ["merchant_id", "merchant_category", "risk_profile"],
    "devices": ["device_id", "device_type", "country", "is_emulator"],
    "ip_addresses": ["ip_id", "country", "is_vpn", "is_proxy"],
    "beneficiaries": ["beneficiary_id", "beneficiary_type", "country"],
    "account_devices": ["account_id", "device_id", "is_primary"],
    "account_beneficiaries": ["account_id", "beneficiary_id", "transaction_count"],
    "transactions": ["timestamp", "sender_account_id", "receiver_account_id", "scenario_id", "transaction_type", "status"],
    "login_events": ["account_id", "timestamp", "device_id", "ip_id", "success"],
    "criminal_scenarios": ["scenario_type", "start_time", "severity", "difficulty_level"],
    "scenario_entities": ["scenario_id", "entity_type", "entity_id"],
    "ground_truth": ["scenario_id", "entity_type", "entity_id", "label"],
    "agent_results": ["entity_type", "entity_id", "agent_name", "created_at"],
}

FOREIGN_KEYS = {
    "accounts": [("customer_id", '"customers"("customer_id")')],
    "company_ownership": [
        ("company_id", '"companies"("company_id")'),
        ("customer_id", '"customers"("customer_id")'),
    ],
    "beneficiaries": [
        ("account_id", '"accounts"("account_id")'),
        ("company_id", '"companies"("company_id")'),
        ("merchant_id", '"merchants"("merchant_id")'),
    ],
    "account_devices": [
        ("account_id", '"accounts"("account_id")'),
        ("device_id", '"devices"("device_id")'),
    ],
    "account_beneficiaries": [
        ("account_id", '"accounts"("account_id")'),
        ("beneficiary_id", '"beneficiaries"("beneficiary_id")'),
    ],
    "transactions": [
        ("sender_account_id", '"accounts"("account_id")'),
        ("receiver_account_id", '"accounts"("account_id")'),
        ("beneficiary_id", '"beneficiaries"("beneficiary_id")'),
        ("company_id", '"companies"("company_id")'),
        ("merchant_id", '"merchants"("merchant_id")'),
        ("device_id", '"devices"("device_id")'),
        ("ip_id", '"ip_addresses"("ip_id")'),
        ("scenario_id", '"criminal_scenarios"("scenario_id")'),
    ],
    "login_events": [
        ("account_id", '"accounts"("account_id")'),
        ("device_id", '"devices"("device_id")'),
        ("ip_id", '"ip_addresses"("ip_id")'),
    ],
    "scenario_entities": [("scenario_id", '"criminal_scenarios"("scenario_id")')],
    "ground_truth": [("scenario_id", '"criminal_scenarios"("scenario_id")')],
}

NULLABLE_COLUMNS = {
    "accounts": {"closed_at"},
    "beneficiaries": {"account_id", "company_id", "merchant_id"},
    "account_beneficiaries": {"last_used_at"},
    "transactions": {"sender_account_id", "receiver_account_id", "beneficiary_id", "company_id", "merchant_id", "device_id", "ip_id", "reference_transaction_id", "scenario_id"},
    "login_events": {"device_id", "ip_id"},
    "criminal_scenarios": {"drift_period", "drift_profile", "difficulty_level"},
}


def _column_type(column_name: str) -> str:
    normalized = column_name.lower()
    if normalized in {"customer_id", "account_id", "company_id", "ownership_id", "merchant_id", "device_id", "ip_id", "beneficiary_id", "transaction_id", "event_id", "scenario_id", "ground_truth_id", "result_id", "id", "entity_id", "sender_account_id", "receiver_account_id", "beneficiary_id", "company_id", "merchant_id", "device_id", "ip_id", "account_id", "customer_id", "customer_id"}:
        return "VARCHAR(64)"
    if normalized.endswith("_id"):
        return "VARCHAR(64)"
    if normalized in {"age", "transaction_count"}:
        return "INTEGER"
    if normalized in {"is_emulator", "is_vpn_capable", "is_vpn", "is_proxy", "is_tor", "is_primary", "success", "created_by_simulator", "is_suspicious", "is_critical"}:
        return "BOOLEAN"
    if normalized in {"amount", "income_monthly", "initial_balance", "current_balance", "ownership_percentage", "confidence"}:
        return "DECIMAL(18,2)" if normalized != "confidence" else "DECIMAL(4,3)"
    if normalized in {"country", "currency", "status", "city", "device_type", "sector", "customer_type", "occupation", "merchant_category", "scenario_type", "entity_type", "event_type", "transaction_type", "channel", "role", "browser", "os", "risk_profile", "severity", "difficulty_level", "drift_period", "drift_profile", "agent_name", "result_type", "label"}:
        if normalized in {"country", "currency"}:
            return "VARCHAR(8)"
        if normalized in {"status", "market", "role", "channel", "event_type", "transaction_type", "device_type", "scenario_type", "entity_type"}:
            return "VARCHAR(64)"
        if normalized in {"city"}:
            return "VARCHAR(128)"
        return "VARCHAR(128)"
    if normalized.endswith("_at") or normalized.endswith("_date") or normalized.endswith("_time") or normalized in {"timestamp", "customer_since", "opened_at", "closed_at", "registration_date", "start_date", "first_seen", "last_seen", "created_at", "last_used_at", "added_at", "start_time", "end_time", "created_by_simulator"}:
        return "TIMESTAMP"
    if normalized in {"description", "result_data"}:
        return "TEXT"
    return "VARCHAR(255)"


def build_postgres_schema_sql(schema: str = "public") -> str:
    statements: list[str] = []
    statements.append(f'CREATE SCHEMA IF NOT EXISTS "{schema}";')

    for table_name, columns in DATASET_SCHEMA.items():
        column_lines = []
        for column_name in columns:
            column_type = _column_type(column_name)
            primary_key = column_name in PRIMARY_KEYS.get(table_name, [])
            clause = f'"{column_name}" {column_type}'
            if primary_key:
                clause += " PRIMARY KEY"
            elif column_name not in NULLABLE_COLUMNS.get(table_name, set()):
                clause += " NOT NULL"
            column_lines.append(clause)

        for fk_column, fk_target in FOREIGN_KEYS.get(table_name, []):
            column_lines.append(f'FOREIGN KEY ("{fk_column}") REFERENCES {fk_target}')

        table_sql = (
            f'CREATE TABLE IF NOT EXISTS "{schema}"."{table_name}" (\n'
            f"  {',\n  '.join(column_lines)}\n"
            f');'
        )
        statements.append(table_sql)

    for table_name, columns in DATASET_SCHEMA.items():
        for column_name in INDEX_COLUMNS.get(table_name, []):
            if column_name in columns:
                statements.append(
                    f'CREATE INDEX IF NOT EXISTS idx_{schema}_{table_name}_{column_name} '
                    f'ON "{schema}"."{table_name}" ("{column_name}");'
                )

    return "\n\n".join(statements) + "\n"


def _prepare_dataframe(table_name: str, df: pd.DataFrame) -> pd.DataFrame:
    frame = df.copy()
    for column in frame.columns:
        series = frame[column]
        if pd.api.types.is_datetime64_any_dtype(series):
            frame[column] = series.dt.strftime("%Y-%m-%dT%H:%M:%S").where(series.notna(), None)
        elif pd.api.types.is_object_dtype(series) and series.map(lambda value: isinstance(value, (list, dict, tuple))).any():
            frame[column] = series.map(lambda value: str(value) if value is not None else None)
        else:
            frame[column] = frame[column].where(pd.notna(frame[column]), None)
    return frame


def _create_table_constraints(connection: Any, schema: str, table_name: str) -> None:
    try:
        from sqlalchemy import text
    except ImportError as exc:
        raise ImportError(
            "PostgreSQL export requires SQLAlchemy. Install with `pip install sqlalchemy`."
        ) from exc

    pk_columns = PRIMARY_KEYS.get(table_name)
    if pk_columns:
        columns_sql = ", ".join(f'"{column}"' for column in pk_columns)
        sql = (
            f'ALTER TABLE "{schema}"."{table_name}" '
            f'ADD PRIMARY KEY ({columns_sql})'
        )
        try:
            connection.execute(text(sql))
        except Exception:
            pass


def _create_table_indexes(connection: Any, schema: str, table_name: str) -> None:
    try:
        from sqlalchemy import text
    except ImportError as exc:
        raise ImportError(
            "PostgreSQL export requires SQLAlchemy. Install with `pip install sqlalchemy`."
        ) from exc

    for column in INDEX_COLUMNS.get(table_name, []):
        sql = (
            f'CREATE INDEX IF NOT EXISTS idx_{schema}_{table_name}_{column} '
            f'ON "{schema}"."{table_name}" ("{column}")'
        )
        try:
            connection.execute(text(sql))
        except Exception:
            pass


def initialize_postgres_schema(connection_string: str, schema: str = "public") -> None:
    """
    Create the Postgres schema in two phases to avoid FK ordering problems:
    1. Create all tables WITHOUT foreign key clauses
    2. Add foreign key constraints via ALTER TABLE
    3. Create indexes
    """
    try:
        from sqlalchemy import create_engine, text
    except ImportError as exc:
        raise ImportError(
            "PostgreSQL export requires SQLAlchemy. Install with `pip install sqlalchemy`."
        ) from exc

    engine = create_engine(connection_string)
    if engine.dialect.name != "postgresql":
        return

    with engine.begin() as connection:
        # Phase 1: create tables without foreign key lines
        for table_name, columns in DATASET_SCHEMA.items():
            column_lines = []
            for column_name in columns:
                column_type = _column_type(column_name)
                primary_key = column_name in PRIMARY_KEYS.get(table_name, [])
                clause = f'"{column_name}" {column_type}'
                if primary_key:
                    clause += " PRIMARY KEY"
                elif column_name not in NULLABLE_COLUMNS.get(table_name, set()):
                    clause += " NOT NULL"
                column_lines.append(clause)

            table_sql = (
                f'CREATE TABLE IF NOT EXISTS "{schema}"."{table_name}" (\n'
                f"  {',\n  '.join(column_lines)}\n"
                f');'
            )
            connection.execute(text(table_sql))

        # Phase 2: add foreign keys using ALTER TABLE
        for table_name, fks in FOREIGN_KEYS.items():
            for fk_column, fk_target in fks:
                alter_sql = (
                    f'ALTER TABLE "{schema}"."{table_name}" '
                    f'ADD CONSTRAINT fk_{table_name}_{fk_column} FOREIGN KEY ("{fk_column}") REFERENCES {fk_target};'
                )
                try:
                    connection.execute(text(alter_sql))
                except Exception:
                    # ignore if constraint already exists or if there is an ordering issue
                    pass

        # Phase 3: create indexes
        for table_name, columns in DATASET_SCHEMA.items():
            for column_name in INDEX_COLUMNS.get(table_name, []):
                if column_name in columns:
                    idx_sql = (
                        f'CREATE INDEX IF NOT EXISTS idx_{schema}_{table_name}_{column_name} '
                        f'ON "{schema}"."{table_name}" ("{column_name}");'
                    )
                    try:
                        connection.execute(text(idx_sql))
                    except Exception:
                        pass


def export_to_postgres(
    datasets: dict[str, pd.DataFrame],
    connection_string: str,
    schema: str = "public",
    if_exists: str = "replace",
) -> None:
    try:
        from sqlalchemy import create_engine, text
    except ImportError as exc:
        raise ImportError(
            "PostgreSQL export requires SQLAlchemy. Install with `pip install sqlalchemy`."
        ) from exc

    engine = create_engine(connection_string)
    target_schema = schema if engine.dialect.name == "postgresql" else None

    with engine.begin() as connection:
        if engine.dialect.name == "postgresql":
            # If replacing, drop schema cascade to avoid dependency errors, then recreate
            if if_exists == "replace":
                try:
                    connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
                except Exception:
                    pass
                connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
                # initialize in two phases (create tables, add FKs and indexes)
                initialize_postgres_schema(connection_string, schema=schema)
            else:
                connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
                initialize_postgres_schema(connection_string, schema=schema)

        for table_name, df in datasets.items():
            frame = _prepare_dataframe(table_name, df)
            frame.to_sql(
                table_name,
                con=connection,
                schema=target_schema,
                if_exists=if_exists,
                index=False,
            )
            if engine.dialect.name == "postgresql":
                _create_table_constraints(connection, schema, table_name)
                _create_table_indexes(connection, schema, table_name)
