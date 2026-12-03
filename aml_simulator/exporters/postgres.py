from __future__ import annotations

from typing import Any

import pandas as pd

from aml_simulator.schema import DATASET_SCHEMA, LABEL_DATASETS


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
    "transactions": ["timestamp", "sender_account_id", "receiver_account_id", "transaction_type", "status"],
    "login_events": ["account_id", "timestamp", "device_id", "ip_id", "success"],
    "criminal_scenarios": ["scenario_type", "start_time", "severity", "difficulty_level"],
    "scenario_entities": ["scenario_id", "entity_type", "entity_id"],
    "ground_truth": ["scenario_id", "entity_type", "entity_id", "label"],
    "agent_results": ["entity_type", "entity_id", "agent_name", "created_at"],
}

SIMULATION_ID_TABLES = set(DATASET_SCHEMA)

# Parent tables must be exported before tables that reference them. This is
# required when foreign keys are enabled on an append-only historical schema.
EXPORT_ORDER = [
    "customers",
    "companies",
    "merchants",
    "devices",
    "ip_addresses",
    "accounts",
    "criminal_scenarios",
    "beneficiaries",
    "company_ownership",
    "account_devices",
    "account_beneficiaries",
    "transactions",
    "login_events",
    "scenario_entities",
    "ground_truth",
    "agent_results",
]

FOREIGN_KEYS = {
    "accounts": [("customer_id", ("customers", "customer_id"))],
    "company_ownership": [
        ("company_id", ("companies", "company_id")),
        ("customer_id", ("customers", "customer_id")),
    ],
    "beneficiaries": [
        ("account_id", ("accounts", "account_id")),
        ("company_id", ("companies", "company_id")),
        ("merchant_id", ("merchants", "merchant_id")),
    ],
    "account_devices": [
        ("account_id", ("accounts", "account_id")),
        ("device_id", ("devices", "device_id")),
    ],
    "account_beneficiaries": [
        ("account_id", ("accounts", "account_id")),
        ("beneficiary_id", ("beneficiaries", "beneficiary_id")),
    ],
    "transactions": [
        ("sender_account_id", ("accounts", "account_id")),
        ("receiver_account_id", ("accounts", "account_id")),
        ("beneficiary_id", ("beneficiaries", "beneficiary_id")),
        ("company_id", ("companies", "company_id")),
        ("merchant_id", ("merchants", "merchant_id")),
        ("device_id", ("devices", "device_id")),
        ("ip_id", ("ip_addresses", "ip_id")),
    ],
    "login_events": [
        ("account_id", ("accounts", "account_id")),
        ("device_id", ("devices", "device_id")),
        ("ip_id", ("ip_addresses", "ip_id")),
    ],
    "scenario_entities": [("scenario_id", ("criminal_scenarios", "scenario_id"))],
    "ground_truth": [("scenario_id", ("criminal_scenarios", "scenario_id"))],
}

NULLABLE_COLUMNS = {
    "accounts": {"closed_at"},
    "beneficiaries": {"account_id", "company_id", "merchant_id"},
    "account_beneficiaries": {"last_used_at"},
    "transactions": {"sender_account_id", "receiver_account_id", "beneficiary_id", "company_id", "merchant_id", "device_id", "ip_id", "reference_transaction_id"},
    "login_events": {"device_id", "ip_id"},
    "criminal_scenarios": {"drift_period", "drift_profile", "difficulty_level"},
}


def _table_schema(table_name: str, schema: str, label_schema: str) -> str:
    """Answer-key tables live in their own schema so detection code reading `schema` never sees them."""
    return label_schema if table_name in LABEL_DATASETS else schema


def _fk_reference(target: tuple[str, str], schema: str, label_schema: str) -> str:
    table, column = target
    return f'"{_table_schema(table, schema, label_schema)}"."{table}"("{column}")'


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


def build_postgres_schema_sql(schema: str = "public", label_schema: str = "labels") -> str:
    statements: list[str] = []
    statements.append(f'CREATE SCHEMA IF NOT EXISTS "{schema}";')
    statements.append(f'CREATE SCHEMA IF NOT EXISTS "{label_schema}";')

    for table_name, columns in DATASET_SCHEMA.items():
        table_schema = _table_schema(table_name, schema, label_schema)
        column_lines = []
        column_names = list(columns)
        if table_name in SIMULATION_ID_TABLES:
            column_names.append("simulation_id")
        for column_name in column_names:
            column_type = _column_type(column_name)
            primary_key = column_name in PRIMARY_KEYS.get(table_name, [])
            clause = f'"{column_name}" {column_type}'
            if primary_key:
                clause += " PRIMARY KEY"
            elif column_name not in NULLABLE_COLUMNS.get(table_name, set()):
                clause += " NOT NULL"
            column_lines.append(clause)

        for fk_column, fk_target in FOREIGN_KEYS.get(table_name, []):
            column_lines.append(f'FOREIGN KEY ("{fk_column}") REFERENCES {_fk_reference(fk_target, schema, label_schema)}')

        table_sql = (
            f'CREATE TABLE IF NOT EXISTS "{table_schema}"."{table_name}" (\n'
            f"  {',\n  '.join(column_lines)}\n"
            f');'
        )
        statements.append(table_sql)

    for table_name, columns in DATASET_SCHEMA.items():
        table_schema = _table_schema(table_name, schema, label_schema)
        for column_name in INDEX_COLUMNS.get(table_name, []):
            if column_name in columns:
                statements.append(
                    f'CREATE INDEX IF NOT EXISTS idx_{table_schema}_{table_name}_{column_name} '
                    f'ON "{table_schema}"."{table_name}" ("{column_name}");'
                )

    return "\n\n".join(statements) + "\n"


def _prepare_dataframe(table_name: str, df: pd.DataFrame, timestamp_columns: frozenset[str] = frozenset()) -> pd.DataFrame:
    frame = df.copy()
    for column in frame.columns:
        series = frame[column]
        if column in timestamp_columns:
            # psycopg 3 binds strings as VARCHAR, which PostgreSQL will not put in a TIMESTAMP
            # column, so values for TIMESTAMP columns are sent as datetimes.
            parsed = pd.to_datetime(series, format="mixed")
            frame[column] = parsed.astype(object).where(parsed.notna(), None)
        elif pd.api.types.is_datetime64_any_dtype(series):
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
        constraint_name = f"{table_name}_pkey"
        exists = connection.execute(
            text(
                "SELECT 1 FROM pg_constraint c "
                "JOIN pg_class r ON r.oid = c.conrelid "
                "JOIN pg_namespace n ON n.oid = r.relnamespace "
                "WHERE c.conname = :constraint_name "
                "AND r.relname = :table_name AND n.nspname = :schema"
            ),
            {
                "constraint_name": constraint_name,
                "table_name": table_name,
                "schema": schema,
            },
        ).scalar()
        if exists:
            return
        sql = (
            f'ALTER TABLE "{schema}"."{table_name}" '
            f'ADD PRIMARY KEY ({columns_sql})'
        )
        connection.execute(text(sql))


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


def initialize_postgres_schema(connection_string: str, schema: str = "public", label_schema: str = "labels") -> None:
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
        _initialize_postgres_schema(connection, schema, label_schema=label_schema)


def _initialize_postgres_schema(
    connection: Any,
    schema: str = "public",
    *,
    label_schema: str = "labels",
    include_foreign_keys: bool = True,
) -> None:
    """Initialize the schema on an already-open PostgreSQL connection."""
    from sqlalchemy import text

    connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))
    connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{label_schema}"'))

    # Phase 1: create tables without foreign key lines
    for table_name, columns in DATASET_SCHEMA.items():
        table_schema = _table_schema(table_name, schema, label_schema)
        column_lines = []
        column_names = list(columns)
        if table_name in SIMULATION_ID_TABLES:
            column_names.append("simulation_id")
        for column_name in column_names:
            column_type = _column_type(column_name)
            primary_key = column_name in PRIMARY_KEYS.get(table_name, [])
            clause = f'"{column_name}" {column_type}'
            if primary_key:
                clause += " PRIMARY KEY"
            elif column_name not in NULLABLE_COLUMNS.get(table_name, set()):
                clause += " NOT NULL"
            column_lines.append(clause)

        table_sql = (
            f'CREATE TABLE IF NOT EXISTS "{table_schema}"."{table_name}" (\n'
            f"  {',\n  '.join(column_lines)}\n"
            f');'
        )
        connection.execute(text(table_sql))
        if table_name in SIMULATION_ID_TABLES:
            connection.execute(
                text(
                    f'ALTER TABLE "{table_schema}"."{table_name}" '
                    'ADD COLUMN IF NOT EXISTS "simulation_id" VARCHAR(64)'
                )
            )

    # Phase 2: add foreign keys using ALTER TABLE
    if include_foreign_keys:
        _create_foreign_keys(connection, schema, label_schema)

    # Phase 3: create indexes
    for table_name, columns in DATASET_SCHEMA.items():
        table_schema = _table_schema(table_name, schema, label_schema)
        for column_name in INDEX_COLUMNS.get(table_name, []):
            if column_name in columns:
                idx_sql = (
                    f'CREATE INDEX IF NOT EXISTS idx_{table_schema}_{table_name}_{column_name} '
                    f'ON "{table_schema}"."{table_name}" ("{column_name}");'
                )
                connection.execute(text(idx_sql))


def _create_foreign_keys(connection: Any, schema: str = "public", label_schema: str = "labels") -> None:
    """Add foreign keys after all dataset rows have been loaded."""
    from sqlalchemy import text

    for table_name, fks in FOREIGN_KEYS.items():
        table_schema = _table_schema(table_name, schema, label_schema)
        for fk_column, fk_target in fks:
            constraint_name = f"fk_{table_name}_{fk_column}"
            exists = connection.execute(
                text(
                    "SELECT 1 FROM pg_constraint c "
                    "JOIN pg_class r ON r.oid = c.conrelid "
                    "JOIN pg_namespace n ON n.oid = r.relnamespace "
                    "WHERE c.conname = :constraint_name AND r.relname = :table_name "
                    "AND n.nspname = :schema"
                ),
                {
                    "constraint_name": constraint_name,
                    "table_name": table_name,
                    "schema": table_schema,
                },
            ).scalar()
            if exists:
                continue
            alter_sql = (
                f'ALTER TABLE "{table_schema}"."{table_name}" '
                f'ADD CONSTRAINT {constraint_name} FOREIGN KEY ("{fk_column}") '
                f'REFERENCES {_fk_reference(fk_target, schema, label_schema)};'
            )
            connection.execute(text(alter_sql))


def export_to_postgres(
    datasets: dict[str, pd.DataFrame],
    connection_string: str,
    schema: str = "public",
    if_exists: str = "replace",
    simulation_id: str | None = None,
    label_schema: str = "labels",
) -> None:
    try:
        from sqlalchemy import DateTime, create_engine, inspect, text
    except ImportError as exc:
        raise ImportError(
            "PostgreSQL export requires SQLAlchemy. Install with `pip install sqlalchemy`."
        ) from exc

    engine = create_engine(connection_string)
    is_postgres = engine.dialect.name == "postgresql"

    with engine.begin() as connection:
        if is_postgres:
            _initialize_postgres_schema(
                connection,
                schema=schema,
                label_schema=label_schema,
                include_foreign_keys=False,
            )

        ordered_tables = [
            table_name
            for table_name in EXPORT_ORDER
            if table_name in datasets
        ]
        ordered_tables.extend(
            table_name
            for table_name in datasets
            if table_name not in ordered_tables
        )

        for table_name in ordered_tables:
            df = datasets[table_name]
            table_schema = _table_schema(table_name, schema, label_schema)
            timestamp_columns = frozenset()
            if is_postgres and inspect(connection).has_table(table_name, schema=table_schema):
                timestamp_columns = frozenset(
                    column["name"]
                    for column in inspect(connection).get_columns(table_name, schema=table_schema)
                    if isinstance(column["type"], DateTime)
                )
            frame = _prepare_dataframe(table_name, df, timestamp_columns)
            if table_name in SIMULATION_ID_TABLES:
                if not simulation_id:
                    raise ValueError("simulation_id is required for historical PostgreSQL exports")
                frame["simulation_id"] = simulation_id
            frame.to_sql(
                table_name,
                con=connection,
                schema=table_schema if is_postgres else None,
                if_exists="append",
                index=False,
                dtype={column: DateTime() for column in timestamp_columns if column in frame.columns},
            )
            if is_postgres:
                _create_table_constraints(connection, table_schema, table_name)
                _create_table_indexes(connection, table_schema, table_name)
        if is_postgres:
            _create_foreign_keys(connection, schema, label_schema)
