"""Atomic COPY writer: one DB transaction per batch (data, labels and step flags together)."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from sqlalchemy import Engine

from aml_simulator.schema import DATASET_SCHEMA

TX_WRITE_LOCK = 0x4C495645  # advisory lock key ("LIVE") serialising live.transactions writers
_TX = list(DATASET_SCHEMA["transactions"])
_LOGIN = list(DATASET_SCHEMA["login_events"])
_TX_LABEL = ["transaction_id", "scheme_id", "reason"]
_ACC_LABEL = ["account_id", "reason", "scheme_id", "from_bank", "to_bank"]


@dataclass
class Batch:
    transactions: list[dict] = field(default_factory=list)
    logins: list[dict] = field(default_factory=list)
    transaction_labels: list[dict] = field(default_factory=list)
    account_labels: list[dict] = field(default_factory=list)
    scheme_steps_emitted: list[tuple[str, int, str]] = field(default_factory=list)  # (scheme_id, step_no, transaction_id)


@dataclass
class WriteResult:
    inserted: int
    duplicates: int
    seconds: float


def _stage(cur, name: str, like: str, cols: list[str], rows: list[tuple]) -> None:
    """Temp staging table typed like `like`, plus `rn` to preserve offer order, filled via COPY."""
    cur.execute(f"CREATE TEMP TABLE {name} ON COMMIT DROP AS SELECT {', '.join(cols)}, 0 AS rn "
                f"FROM {like} WITH NO DATA")
    with cur.copy(f"COPY {name} ({', '.join(cols)}, rn) FROM STDIN") as cp:
        for i, row in enumerate(rows):
            cp.write_row((*row, i))


def _rows(dicts: list[dict], cols: list[str]) -> list[tuple]:
    return [tuple(d.get(c) for c in cols) for d in dicts]


def write_batch(engine: Engine, batch: Batch, source: str = "generator") -> WriteResult:
    start = time.perf_counter()
    inserted = 0
    raw = engine.raw_connection()
    try:
        cur = raw.cursor()
        if batch.transactions:
            # ingest_seq is drawn at insert but visible at commit; writers take turns until commit so seq
            # order equals commit order and the worker's `ingest_seq > last_seq` cursor never skips a row.
            cur.execute("SELECT pg_advisory_xact_lock(%s)", (TX_WRITE_LOCK,))
            _stage(cur, "stg_tx", "live.transactions", _TX, _rows(batch.transactions, _TX))
            cur.execute(f"INSERT INTO live.transactions ({', '.join(_TX)}, source) "
                        f"SELECT {', '.join(_TX)}, %s FROM stg_tx ORDER BY rn ON CONFLICT DO NOTHING", (source,))
            inserted = cur.rowcount
        if batch.logins:
            _stage(cur, "stg_login", "live.login_events", _LOGIN, _rows(batch.logins, _LOGIN))
            cur.execute(f"INSERT INTO live.login_events ({', '.join(_LOGIN)}) "
                        f"SELECT {', '.join(_LOGIN)} FROM stg_login ORDER BY rn ON CONFLICT DO NOTHING")
        if batch.transaction_labels:
            _stage(cur, "stg_txl", "labels.transaction_labels", _TX_LABEL, _rows(batch.transaction_labels, _TX_LABEL))
            cur.execute("INSERT INTO labels.transaction_labels (transaction_id, scheme_id, reason) "
                        "SELECT transaction_id, scheme_id, reason "
                        "FROM stg_txl ORDER BY rn ON CONFLICT DO NOTHING")
        if batch.account_labels:
            _stage(cur, "stg_accl", "labels.account_labels", _ACC_LABEL, _rows(batch.account_labels, _ACC_LABEL))
            cur.execute(f"INSERT INTO labels.account_labels ({', '.join(_ACC_LABEL)}) "
                        f"SELECT {', '.join(_ACC_LABEL)} FROM stg_accl ORDER BY rn ON CONFLICT DO NOTHING")
        if batch.scheme_steps_emitted:
            for sid, no, tid in batch.scheme_steps_emitted:
                cur.execute("UPDATE labels.scheme_steps SET emitted = true, transaction_id = %s "
                            "WHERE scheme_id = %s AND step_no = %s", (tid, sid, no))
                if cur.rowcount != 1:
                    raise ValueError(f"unknown scheme step ({sid!r}, {no})")
        raw.commit()
    except BaseException:
        raw.rollback()
        raise
    finally:
        raw.close()
    return WriteResult(inserted, len(batch.transactions) - inserted, time.perf_counter() - start)
