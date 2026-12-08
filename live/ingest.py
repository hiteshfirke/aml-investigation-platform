"""Row validation for the ingest API (pure; no DB)."""
from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any

REQUIRED = ["transaction_id", "timestamp", "sender_account_id", "receiver_account_id", "amount", "currency", "channel"]


def _parse_ts(v: Any) -> datetime:
    """ISO-8601; naive = bank convention (naive local, as the bank's own rows); aware -> local naive."""
    d = datetime.fromisoformat(v)
    return d.astimezone().replace(tzinfo=None) if d.tzinfo else d


def _check(row: dict, now_bank: datetime, currencies: frozenset[str]) -> tuple[str, str] | None:
    for f in REQUIRED:
        if row.get(f) in (None, ""):
            return f, "required"
    a = row["amount"]
    if isinstance(a, bool) or not isinstance(a, (int, float)):
        return "amount", "must be a number"
    if not math.isfinite(a) or a <= 0:
        return "amount", "must be finite and > 0"
    if row["currency"] not in currencies:
        return "currency", f"must be one of {sorted(currencies)}"
    try:
        ts = _parse_ts(row["timestamp"])
    except (ValueError, TypeError):
        return "timestamp", "must be an ISO-8601 string"
    if ts > now_bank + timedelta(days=1):
        return "timestamp", "more than 1 day ahead of bank time"
    return None


def validate_rows(rows: list[Any], now_bank: datetime,
                  extra_currencies: tuple[str, ...] = ()) -> tuple[list[dict], list[dict]]:
    currencies = frozenset({"INR", *extra_currencies})
    valid, errors = [], []
    for i, row in enumerate(rows):
        err = ("row", "must be an object") if not isinstance(row, dict) else _check(row, now_bank, currencies)
        if err:
            errors.append({"index": i, "field": err[0], "message": err[1]})
        else:
            valid.append(row)
    return valid, errors
