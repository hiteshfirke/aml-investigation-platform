"""Transactions in a rolling bank-time window over live.transactions, aggregated in SQL."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import Engine

from backend.services._live import MAX_ROWS, one, rows, window_start

_COLUMNS = ("transaction_id, timestamp, sender_account_id, receiver_account_id, beneficiary_id, company_id, "
            "merchant_id, amount, currency, transaction_type, channel, sender_country, receiver_country, device_id, "
            "ip_id, status, reference_transaction_id")
_SEARCHED = ("transaction_id", "sender_account_id", "receiver_account_id", "beneficiary_id", "company_id",
             "merchant_id", "device_id", "ip_id")
CROSS_BORDER = "(sender_country IS NOT NULL AND receiver_country IS NOT NULL AND sender_country <> receiver_country)"


def get_transactions(
    engine: Engine,
    window: timedelta | None,
    limit: int = 100,
    offset: int = 0,
    search: str | None = None,
    country: str | None = None,
    transaction_type: str | None = None,
) -> dict[str, Any]:
    limit = max(1, min(limit, MAX_ROWS))
    conditions = ["timestamp >= :since"]
    params: dict[str, Any] = {}
    if search:
        conditions.append("(" + " OR ".join(f"{col} ILIKE :search" for col in _SEARCHED) + ")")
        params["search"] = f"%{search}%"
    if country:
        conditions.append("(sender_country ILIKE :country OR receiver_country ILIKE :country)")
        params["country"] = country
    if transaction_type:
        conditions.append("transaction_type ILIKE :transaction_type")
        params["transaction_type"] = transaction_type
    where = " AND ".join(conditions)
    with engine.connect() as c:
        params["since"] = window_start(c, window)
        total = one(c, f"SELECT count(*) AS n FROM live.transactions WHERE {where}", **params)["n"]
        page = rows(c, f"SELECT {_COLUMNS} FROM live.transactions WHERE {where} "
                       "ORDER BY timestamp DESC, transaction_id LIMIT :limit OFFSET :offset",
                    **params, limit=limit, offset=offset)
    return {"count": len(page), "total": total, "offset": offset, "limit": limit,
            "has_more": offset + len(page) < total, "rows": page}


def get_transactions_summary(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    """Volume, average amount, cross-border share and the share sent by alerted accounts (the agents' view)."""
    with engine.connect() as c:
        s = one(c, f"""
            SELECT count(*) AS total, coalesce(avg(amount), 0) AS average,
                   count(*) FILTER (WHERE {CROSS_BORDER}) AS cross_n,
                   count(*) FILTER (WHERE sender_account_id IN (SELECT account_id FROM live.alerts)) AS flagged
            FROM live.transactions WHERE timestamp >= :since""", since=window_start(c, window))
    total = s["total"]
    average = round(float(s["average"]), 2)
    international = round(s["cross_n"] / total, 4) if total else 0.0
    suspicious = round(s["flagged"] / total, 4) if total else 0.0
    return {"total": total, "total_transactions": total, "average_amount": average, "average": average,
            "international": international, "international_ratio": international,
            "suspicious": suspicious, "suspicious_ratio": suspicious}


def _top(engine: Engine, window: timedelta | None, column: str, key: str) -> list[dict[str, Any]]:
    with engine.connect() as c:
        return rows(c, f"SELECT coalesce({column}, 'unknown') AS {key}, count(*) AS count FROM live.transactions "
                       "WHERE timestamp >= :since GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 10", since=window_start(c, window))


def get_transaction_type_distribution(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    return {"types": _top(engine, window, "transaction_type", "type")}


def get_channel_distribution(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    return {"channels": _top(engine, window, "channel", "channel")}


def get_domestic_vs_international(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    with engine.connect() as c:
        s = one(c, f"SELECT count(*) AS total, count(*) FILTER (WHERE {CROSS_BORDER}) AS cross_n "
                   "FROM live.transactions WHERE timestamp >= :since", since=window_start(c, window))
    if not s["total"]:
        return {"domestic": 0, "international": 0}
    international = round(s["cross_n"] / s["total"], 4)
    return {"domestic": round(1 - international, 4), "international": international}


def get_daily_activity(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    """Transactions per bank day."""
    with engine.connect() as c:
        days = rows(c, "SELECT to_char(timestamp, 'YYYY-MM-DD') AS day, count(*) AS count FROM live.transactions "
                       "WHERE timestamp >= :since GROUP BY 1 ORDER BY 1 LIMIT :n", since=window_start(c, window), n=MAX_ROWS)
    return {"daily": days}


def get_filter_options(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    """Countries and transaction types that occur in the window, for the explorer filters."""
    with engine.connect() as c:
        since = window_start(c, window)
        countries = rows(c, "SELECT country FROM (SELECT sender_country AS country FROM live.transactions "
                            "WHERE timestamp >= :since UNION SELECT receiver_country FROM live.transactions "
                            "WHERE timestamp >= :since) x WHERE country IS NOT NULL ORDER BY 1 LIMIT :n",
                         since=since, n=MAX_ROWS)
        types = rows(c, "SELECT DISTINCT transaction_type AS t FROM live.transactions WHERE timestamp >= :since "
                        "AND transaction_type IS NOT NULL ORDER BY 1 LIMIT :n", since=since, n=MAX_ROWS)
    return {"countries": [r["country"] for r in countries], "transaction_types": [r["t"] for r in types]}
