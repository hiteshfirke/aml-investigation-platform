"""Schema migration, daily partitions and retention for the live bank (schemas `live` and `labels`)."""
from __future__ import annotations

import gzip
import logging
import shutil
from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import Engine, create_engine, text

from live.config import LiveConfig, load_live_config

log = logging.getLogger(__name__)
LOCK_TIMEOUT_S = 2.0  # DDL on the partitioned parents gives up rather than stall every reader queued behind it
DETACH_WAIT_S = 60.0  # DETACH ... CONCURRENTLY blocks no reader, so it may wait out a long worker cycle
ARCHIVE_CHUNK_ROWS = 50_000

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
        alert_id TEXT PRIMARY KEY, account_id TEXT NOT NULL, risk_level TEXT, probability DOUBLE PRECISION,
        agents JSONB, first_seen_bank TIMESTAMP, last_seen_bank TIMESTAMP, status TEXT NOT NULL DEFAULT 'open',
        case_id TEXT)""",
    # Investigator backoff: a failed alert waits until investigate_after before it is retried.
    "ALTER TABLE live.alerts ADD COLUMN IF NOT EXISTS investigation_attempts INT NOT NULL DEFAULT 0",
    "ALTER TABLE live.alerts ADD COLUMN IF NOT EXISTS investigate_after TIMESTAMP",
    # One active alert per account; a closed alert stays closed and a new HIGH opens a fresh one.
    "ALTER TABLE live.alerts DROP CONSTRAINT IF EXISTS alerts_account_id_key",
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_live_alerts_active_account ON live.alerts (account_id) "
    "WHERE status <> 'closed'",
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


def make_engine(cfg: LiveConfig, statement_timeout_s: float | None = None) -> Engine:
    """`statement_timeout_s` caps every statement on the engine's connections (the API's: no page or SSE query can
    hold locks for minutes); None leaves the server default (the bank, worker and warm-up)."""
    args = {"options": f"-c statement_timeout={int(statement_timeout_s * 1000)}"} if statement_timeout_s else {}
    return create_engine(cfg.postgres_uri, pool_pre_ping=True, connect_args=args)


def migrate(engine: Engine) -> None:
    with engine.begin() as conn:
        for stmt in DDL:
            conn.execute(text(stmt))


def free_disk_gb(path: str = ".") -> float:
    return shutil.disk_usage(path).free / 1e9


def _suffix(day: date) -> str:
    return day.strftime("%Y%m%d")


def ensure_partition_days(engine: Engine, days: Iterable[date], lock_timeout_s: float = LOCK_TIMEOUT_S) -> list[str]:
    """Create the daily partitions of both tables for `days` (existing ones are skipped). CREATE ... PARTITION OF
    locks the parent, so it gives up after `lock_timeout_s` instead of queueing every reader behind it."""
    created: list[str] = []
    days = sorted(set(days))
    with engine.begin() as conn:
        conn.execute(text(f"SET LOCAL lock_timeout = '{int(lock_timeout_s * 1000)}ms'"))
        for parent in ("transactions", "login_events"):
            for day in days:
                name = f"{parent}_{_suffix(day)}"
                if conn.execute(text("SELECT to_regclass(:n)"), {"n": f"live.{name}"}).scalar():
                    continue
                conn.execute(text(
                    f"CREATE TABLE IF NOT EXISTS live.{name} PARTITION OF live.{parent} "  # bank/retention/ingest may race
                    f"FOR VALUES FROM ('{day}') TO ('{day + timedelta(days=1)}')"
                ))
                created.append(name)
    return created


def ensure_partitions(engine: Engine, first_day: date, days: int) -> list[str]:
    return ensure_partition_days(engine, [first_day + timedelta(days=i) for i in range(days)])


def _archive(engine: Engine, name: str, archive_dir: Path) -> None:
    """Stream one partition to Parquet (CSV.gz without pyarrow) in bounded chunks; written to a .part file and
    renamed, so a file under its final name is always complete and a retry skips it."""
    archive_dir.mkdir(parents=True, exist_ok=True)
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError:
        pa = None
    final = archive_dir / f"{name}.{'parquet' if pa else 'csv.gz'}"
    if final.exists():
        return
    part = final.with_name(final.name + ".part")
    raw = engine.raw_connection()
    try:
        conn = raw.driver_connection
        if pa is None:
            log.warning("pyarrow not installed; archiving %s as CSV.gz", name)
            with gzip.open(part, "wb") as out, conn.cursor().copy(
                    f"COPY live.{name} TO STDOUT WITH (FORMAT csv, HEADER)") as cp:
                for block in cp:
                    out.write(block)
        else:
            types = {"text": pa.string(), "timestamp without time zone": pa.timestamp("us"), "bigint": pa.int64(),
                     "double precision": pa.float64(), "integer": pa.int32(), "boolean": pa.bool_()}
            cols = conn.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema = "
                                "'live' AND table_name = %s ORDER BY ordinal_position", (name,)).fetchall()
            schema = pa.schema([(c, types[t]) for c, t in cols])
            with conn.cursor(name=f"archive_{name}") as cur, pq.ParquetWriter(part, schema) as writer:
                cur.execute(f"SELECT {', '.join(c for c, _ in cols)} FROM live.{name}")
                while rows := cur.fetchmany(ARCHIVE_CHUNK_ROWS):
                    writer.write_table(pa.Table.from_arrays(
                        [pa.array(col, type=f.type) for col, f in zip(zip(*rows), schema)], schema=schema))
        part.replace(final)
    finally:
        part.unlink(missing_ok=True)
        raw.rollback()
        raw.close()


def drop_old_partitions(engine: Engine, before: date, archive_dir: Path | None,
                        lock_timeout_s: float = LOCK_TIMEOUT_S, detach_wait_s: float = DETACH_WAIT_S) -> list[str]:
    """Drop daily partitions whose day is earlier than `before`, archiving each first.

    Each one is detached with DETACH PARTITION ... CONCURRENTLY (Postgres 14+), which never blocks readers of the
    parent (it waits up to `detach_wait_s` for transactions already reading it, e.g. a worker cycle), then the
    detached table is dropped. Before 14 the DROP itself would block readers, so it waits only `lock_timeout_s`.
    Any timeout raises and the caller retries later; a partition left half-detached or detached-but-not-dropped
    by an earlier failure is finished on the retry."""
    cutoff = _suffix(before)
    with engine.connect() as conn:
        conn.execution_options(isolation_level="AUTOCOMMIT")  # DETACH ... CONCURRENTLY refuses a transaction block
        found = conn.execute(text(
            "SELECT c.relname, p.relname, coalesce(i.inhdetachpending, false) FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace LEFT JOIN pg_inherits i ON i.inhrelid = c.oid "
            "LEFT JOIN pg_class p ON p.oid = i.inhparent WHERE n.nspname = 'live' AND c.relkind = 'r' "
            "AND c.relname ~ '^(transactions|login_events)_[0-9]{8}$' ORDER BY 1")).all()
        concurrently = conn.dialect.server_version_info >= (14,)
        dropped = []
        wait = detach_wait_s if concurrently else lock_timeout_s
        conn.execute(text(f"SET lock_timeout = '{int(wait * 1000)}ms'"))
        try:
            for name, parent, pending in found:
                if name.rsplit("_", 1)[1] >= cutoff:
                    continue
                if archive_dir is not None:
                    _archive(engine, name, archive_dir)
                if parent and concurrently:
                    conn.execute(text(f"ALTER TABLE live.{parent} DETACH PARTITION live.{name} "
                                      + ("FINALIZE" if pending else "CONCURRENTLY")))
                conn.execute(text(f"DROP TABLE live.{name}"))  # pre-14: DROP waits at most lock_timeout too
                dropped.append(name)
        finally:
            conn.execute(text("RESET lock_timeout"))
    return dropped


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    engine = make_engine(load_live_config())
    migrate(engine)
    print(ensure_partitions(engine, date.today(), 3))


if __name__ == "__main__":
    main()
