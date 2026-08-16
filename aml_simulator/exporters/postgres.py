from __future__ import annotations

from typing import Any

import pandas as pd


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
}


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
            connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{schema}"'))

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
