"""Row validation for the ingest API (pure; no DB)."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from aml_simulator.schema import DATASET_SCHEMA

MAX_AMOUNT = 1e12
MAX_STR = 128
REQUIRED = ["transaction_id", "timestamp", "sender_account_id", "receiver_account_id", "amount", "currency", "channel"]


def _parse_ts(v: Any) -> datetime:
    """ISO-8601; naive = bank convention (naive local, as the bank's own rows); aware -> local naive."""
    d = datetime.fromisoformat(v)
    return d.astimezone().replace(tzinfo=None) if d.tzinfo else d


def _check(row: dict, now_bank: datetime, currencies: frozenset[str], retention_days: int | None) -> tuple[str, str] | None:
    for f in REQUIRED:
        if row.get(f) in (None, ""):
            return f, "required"
    for f in DATASET_SCHEMA["transactions"]:  # every column write_batch will read
        v = row.get(f)
        if f in ("amount", "timestamp") or v is None:
            continue
        if not isinstance(v, str):
            return f, "must be a string"
        if "\x00" in v or len(v) > MAX_STR:
            return f, f"must be <= {MAX_STR} chars with no NUL bytes"
    if "\x00" in str(row["timestamp"]):
        return "timestamp", "must be an ISO-8601 string"
    a = row["amount"]
    if isinstance(a, bool) or not isinstance(a, (int, float)):
        return "amount", "must be a number"
    if not 0 < a <= MAX_AMOUNT:  # exact int/float compare: no float() conversion; NaN fails
        return "amount", f"must be finite and in (0, {MAX_AMOUNT:g}]"
    if row["currency"] not in currencies:
        return "currency", f"must be one of {sorted(currencies)}"
    try:
        ts = _parse_ts(row["timestamp"])
    except (ValueError, TypeError, OverflowError):
        return "timestamp", "must be an ISO-8601 string"
    if ts > now_bank + timedelta(days=1):
        return "timestamp", "more than 1 day ahead of bank time"
    if retention_days is not None and ts.date() < now_bank.date() - timedelta(days=retention_days):
        return "timestamp", (f"older than the {retention_days}-bank-day retention window (earliest "
                             f"{now_bank.date() - timedelta(days=retention_days)}); re-base old data, e.g. "
                             "scripts/replay_csv.py --shift-to-now")
    return None


def validate_rows(rows: list[Any], now_bank: datetime, extra_currencies: tuple[str, ...] = (),
                  retention_days: int | None = None) -> tuple[list[dict], list[dict]]:
    """Accepted timestamps: from the first day still inside retention (older partitions are dropped) up to one
    day ahead of bank time."""
    currencies = frozenset({"INR", *extra_currencies})
    valid, errors = [], []
    for i, row in enumerate(rows):
        err = ("row", "must be an object") if not isinstance(row, dict) else _check(row, now_bank, currencies, retention_days)
        if err:
            errors.append({"index": i, "field": err[0], "message": err[1]})
        else:
            valid.append(row)
    return valid, errors
