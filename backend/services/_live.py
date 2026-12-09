"""Shared helpers for live-bank endpoints: window parsing and bank-time cut-offs."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import Connection, text

_WINDOWS = {"1h": timedelta(hours=1), "24h": timedelta(hours=24), "7d": timedelta(days=7), "all": None}
EPOCH = datetime(1970, 1, 1)


def parse_window(value: str) -> timedelta | None:
    """1h | 24h | 7d -> timedelta; all -> None (no lower bound). Anything else raises ValueError."""
    if value not in _WINDOWS:
        raise ValueError(f"window must be one of {sorted(_WINDOWS)}")
    return _WINDOWS[value]


def since_bank(conn: Connection, window: timedelta | None) -> datetime | None:
    """Lower bound in bank time for `window` (None = unbounded), measured back from bank_control.bank_time
    (real UTC now if the bank has not ticked yet)."""
    if window is None:
        return None
    return bank_now(conn) - window


def bank_now(conn: Connection) -> datetime:
    """bank_control.bank_time, or real UTC now (naive) if the bank has not ticked yet."""
    now = conn.execute(text("SELECT bank_time FROM live.bank_control WHERE id = 1")).scalar()
    return now or datetime.now(timezone.utc).replace(tzinfo=None)


MAX_ROWS = 5000  # no read endpoint returns more rows than this


def window_start(conn: Connection, window: timedelta | None) -> datetime:
    """since_bank, with the unbounded window mapped to EPOCH so SQL can always compare `timestamp >= :since`."""
    return since_bank(conn, window) or EPOCH


def rows(conn: Connection, sql: str, **params) -> list[dict]:
    return [dict(r) for r in conn.execute(text(sql), params).mappings()]


def one(conn: Connection, sql: str, **params) -> dict:
    return dict(conn.execute(text(sql), params).mappings().one())
