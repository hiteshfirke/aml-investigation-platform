"""Schema migration, daily partitions and retention for the live bank (schemas `live` and `labels`)."""
from __future__ import annotations

import logging
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import Engine, create_engine, text

from live.config import LiveConfig, load_live_config

log = logging.getLogger(__name__)

_TX_COLS = """
    transaction_id TEXT NOT NULL, timestamp TIMESTAMP NOT NULL,
    sender_account_id TEXT, receiver_account_id TEXT, beneficiary_id TEXT,
    company_id TEXT, merchant_id TEXT, amount DOUBLE PRECISION, currency TEXT,
    transaction_type TEXT, channel TEXT, sender_country TEXT, receiver_country TEXT,
    device_id TEXT, ip_id TEXT, status TEXT, reference_transaction_id TEXT,
    ingest_seq BIGINT DEFAULT nextval('live.ingest_seq'), source TEXT,
    PRIMARY KEY (transaction_id, timestamp)"""

_LOGIN_COLS = """
    event_id TEXT NOT NULL, account_id TEXT, timestamp TIMESTAMP NOT NULL,
    device_id TEXT, ip_id TEXT, country TEXT, city TEXT, event_type TEXT, success BOOLEAN,
    PRIMARY KEY (event_id, timestamp)"""

DDL = [
    "CREATE SCHEMA IF NOT EXISTS live",
    "CREATE SCHEMA IF NOT EXISTS labels",
    "CREATE SEQUENCE IF NOT EXISTS live.ingest_seq",
    """CREATE TABLE IF NOT EXISTS live.customers (
        customer_id TEXT PRIMARY KEY, customer_type TEXT, age INT, occupation TEXT, country TEXT,
        city TEXT, income_monthly DOUBLE PRECISION, customer_since TIMESTAMP, risk_profile TEXT, status TEXT)""",
    """CREATE TABLE IF NOT EXISTS live.accounts (
        account_id TEXT PRIMARY KEY, customer_id TEXT, account_type TEXT, currency TEXT, country TEXT,
        opened_at TIMESTAMP, closed_at TIMESTAMP, status TEXT, initial_balance DOUBLE PRECISION,
        current_balance DOUBLE PRECISION, profile JSONB)""",
    """CREATE TABLE IF NOT EXISTS live.devices (
        device_id TEXT PRIMARY KEY, device_type TEXT, os TEXT, browser TEXT, device_model TEXT, country TEXT,
        first_seen TIMESTAMP, last_seen TIMESTAMP, is_emulator BOOLEAN, is_vpn_capable BOOLEAN)""",
    """CREATE TABLE IF NOT EXISTS live.companies (
        company_id TEXT PRIMARY KEY, company_name TEXT, industry TEXT, country TEXT, city TEXT,
        registration_date TIMESTAMP, status TEXT, company_type TEXT, risk_profile TEXT)""",
    """CREATE TABLE IF NOT EXISTS live.beneficiaries (
        beneficiary_id TEXT PRIMARY KEY, beneficiary_type TEXT, account_id TEXT, company_id TEXT,
        merchant_id TEXT, country TEXT, created_at TIMESTAMP, risk_profile TEXT)""",
    """CREATE TABLE IF NOT EXISTS live.account_payees (
        account_id TEXT NOT NULL, payee_account_id TEXT NOT NULL, kind TEXT, weight DOUBLE PRECISION,
        PRIMARY KEY (account_id, payee_account_id))""",
    # real_source moved to labels.real_entities (agents must not see which counterparties are real).
    "ALTER TABLE live.companies DROP COLUMN IF EXISTS real_source",
    "ALTER TABLE live.beneficiaries DROP COLUMN IF EXISTS real_source",
    f"CREATE TABLE IF NOT EXISTS live.transactions ({_TX_COLS}) PARTITION BY RANGE (timestamp)",
    "CREATE INDEX IF NOT EXISTS ix_live_tx_ts ON live.transactions (timestamp)",
    "CREATE INDEX IF NOT EXISTS ix_live_tx_sender ON live.transactions (sender_account_id)",
    "CREATE INDEX IF NOT EXISTS ix_live_tx_receiver ON live.transactions (receiver_account_id)",
    "CREATE INDEX IF NOT EXISTS ix_live_tx_seq ON live.transactions (ingest_seq)",
    f"CREATE TABLE IF NOT EXISTS live.login_events ({_LOGIN_COLS}) PARTITION BY RANGE (timestamp)",
    "CREATE INDEX IF NOT EXISTS ix_live_login_ts ON live.login_events (timestamp)",
    "CREATE INDEX IF NOT EXISTS ix_live_login_account ON live.login_events (account_id)",
    """CREATE TABLE IF NOT EXISTS live.agent_scores (
        entity_id TEXT NOT NULL, agent_name TEXT NOT NULL, score DOUBLE PRECISION, result_data JSONB,
        bank_time TIMESTAMP, updated_at TIMESTAMP DEFAULT now(), PRIMARY KEY (entity_id, agent_name))""",
    """CREATE TABLE IF NOT EXISTS live.alerts (
        alert_id TEXT PRIMARY KEY, account_id TEXT NOT NULL UNIQUE, risk_level TEXT, probability DOUBLE PRECISION,
        agents JSONB, first_seen_bank TIMESTAMP, last_seen_bank TIMESTAMP, status TEXT NOT NULL DEFAULT 'open',
        case_id TEXT)""",
    # Investigator backoff: a failed alert waits until investigate_after before it is retried.
    "ALTER TABLE live.alerts ADD COLUMN IF NOT EXISTS investigation_attempts INT NOT NULL DEFAULT 0",
    "ALTER TABLE live.alerts ADD COLUMN IF NOT EXISTS investigate_after TIMESTAMP",
    # Mirrors public.agent_cases, keyed by alert_id instead of simulation_id/result_id.
    """CREATE TABLE IF NOT EXISTS live.cases (
        case_id VARCHAR(64) PRIMARY KEY, alert_id TEXT NOT NULL UNIQUE, run_id VARCHAR(64),
        status VARCHAR(32) NOT NULL DEFAULT 'OPEN', priority VARCHAR(32) NOT NULL DEFAULT 'MEDIUM',
        assignee VARCHAR(128), disposition VARCHAR(64) NOT NULL DEFAULT 'NONE', notes TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMP NOT NULL, updated_at TIMESTAMP NOT NULL)""",
    # public investigations are JSON files per case; here the narrative lives in a row.
    """CREATE TABLE IF NOT EXISTS live.investigations (
        investigation_id TEXT PRIMARY KEY, alert_id TEXT NOT NULL, case_id TEXT, status TEXT,
        narrative JSONB, created_at TIMESTAMP NOT NULL DEFAULT now(), updated_at TIMESTAMP NOT NULL DEFAULT now())""",
    "CREATE INDEX IF NOT EXISTS ix_live_investigations_alert ON live.investigations (alert_id)",
    """CREATE TABLE IF NOT EXISTS live.worker_state (
        id INT PRIMARY KEY CHECK (id = 1), last_seq BIGINT NOT NULL DEFAULT 0, last_cycle_at TIMESTAMP,
        lag_seq BIGINT, lag_seconds DOUBLE PRECISION)""",
    "INSERT INTO live.worker_state (id) VALUES (1) ON CONFLICT DO NOTHING",
    """CREATE TABLE IF NOT EXISTS live.bank_control (
        id INT PRIMARY KEY CHECK (id = 1), running BOOLEAN NOT NULL, level TEXT NOT NULL,
        compression DOUBLE PRECISION NOT NULL, bank_time TIMESTAMP, status JSONB)""",
    "INSERT INTO live.bank_control (id, running, level, compression) VALUES (1, false, 'normal', 10) ON CONFLICT DO NOTHING",
    """CREATE TABLE IF NOT EXISTS labels.schemes (
        scheme_id TEXT PRIMARY KEY, typology TEXT, source TEXT, plan JSONB, plan_text TEXT, status TEXT,
        start_bank TIMESTAMP, end_bank TIMESTAMP)""",
    """CREATE TABLE IF NOT EXISTS labels.scheme_steps (
        scheme_id TEXT NOT NULL, step_no INT NOT NULL, due_bank TIMESTAMP, from_account TEXT, to_account TEXT,
        amount DOUBLE PRECISION, channel TEXT, emitted BOOLEAN NOT NULL DEFAULT false, transaction_id TEXT,
        PRIMARY KEY (scheme_id, step_no))""",
    "ALTER TABLE labels.scheme_steps ADD COLUMN IF NOT EXISTS emit_time TIMESTAMP",
    """CREATE TABLE IF NOT EXISTS labels.real_entities (
        entity_id TEXT NOT NULL, entity_table TEXT NOT NULL, real_source TEXT NOT NULL,
        PRIMARY KEY (entity_id, entity_table))""",
    "CREATE TABLE IF NOT EXISTS labels.transaction_labels (transaction_id TEXT PRIMARY KEY, scheme_id TEXT, reason TEXT)",
    """CREATE TABLE IF NOT EXISTS labels.account_labels (
        account_id TEXT NOT NULL, reason TEXT, scheme_id TEXT, from_bank TIMESTAMP, to_bank TIMESTAMP)""",
    # Idempotent re-sends; NULLS NOT DISTINCT because scheme_id/from_bank may be NULL (e.g. sanctions exposure).
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_account_labels ON labels.account_labels "
    "(account_id, reason, scheme_id, from_bank) NULLS NOT DISTINCT",
]


def make_engine(cfg: LiveConfig) -> Engine:
    return create_engine(cfg.postgres_uri, pool_pre_ping=True)


def migrate(engine: Engine) -> None:
    with engine.begin() as conn:
        for stmt in DDL:
            conn.execute(text(stmt))


def _suffix(day: date) -> str:
    return day.strftime("%Y%m%d")


def ensure_partitions(engine: Engine, first_day: date, days: int) -> list[str]:
    created: list[str] = []
    with engine.begin() as conn:
        for parent, prefix in (("transactions", "transactions"), ("login_events", "login_events")):
            for i in range(days):
                day = first_day + timedelta(days=i)
                name = f"{prefix}_{_suffix(day)}"
                if conn.execute(text("SELECT to_regclass(:n)"), {"n": f"live.{name}"}).scalar():
                    continue
                conn.execute(text(
                    f"CREATE TABLE live.{name} PARTITION OF live.{parent} "
                    f"FOR VALUES FROM ('{day}') TO ('{day + timedelta(days=1)}')"
                ))
                created.append(name)
    return created


def _archive(engine: Engine, name: str, archive_dir: Path) -> None:
    archive_dir.mkdir(parents=True, exist_ok=True)
    frame = pd.read_sql(text(f"SELECT * FROM live.{name}"), engine)
    try:
        import pyarrow  # noqa: F401
        frame.to_parquet(archive_dir / f"{name}.parquet", index=False)
    except ImportError:
        log.warning("pyarrow not installed; archiving %s as CSV.gz", name)
        frame.to_csv(archive_dir / f"{name}.csv.gz", index=False)


def drop_old_partitions(engine: Engine, before: date, archive_dir: Path | None) -> list[str]:
    """Drop daily partitions whose day is earlier than `before`, archiving each first."""
    with engine.connect() as conn:
        names = [r[0] for r in conn.execute(text(
            "SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid "
            "JOIN pg_class p ON p.oid = i.inhparent JOIN pg_namespace n ON n.oid = p.relnamespace "
            "WHERE n.nspname = 'live' AND p.relname IN ('transactions', 'login_events') ORDER BY c.relname"))]
    cutoff = _suffix(before)
    dropped = []
    for name in names:
        if name.rsplit("_", 1)[1] >= cutoff:
            continue
        if archive_dir is not None:
            _archive(engine, name, archive_dir)
        with engine.begin() as conn:
            conn.execute(text(f"DROP TABLE live.{name}"))
        dropped.append(name)
    return dropped


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    engine = make_engine(load_live_config())
    migrate(engine)
    print(ensure_partitions(engine, date.today(), 3))


if __name__ == "__main__":
    main()
