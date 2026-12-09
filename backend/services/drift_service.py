"""Concept drift: each bank day in the window is a period, compared on the same metrics the simulator's
drift periods used (volume, amounts, timing, channels, borders, device sharing)."""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import Connection, Engine

from backend.services._live import EPOCH, bank_now, rows, window_start
from backend.services.transaction_service import CROSS_BORDER

_DAILY = f"""
    WITH tx AS (SELECT amount, timestamp, coalesce(channel, 'unknown') AS channel, {CROSS_BORDER} AS cross_border,
                       timestamp::date AS day FROM live.transactions WHERE timestamp >= :since),
         base AS (SELECT day, count(*) AS n, avg(amount) AS mean,
                         percentile_disc(0.5) WITHIN GROUP (ORDER BY amount) AS median,
                         percentile_disc(0.95) WITHIN GROUP (ORDER BY amount) AS p95,
                         count(*) FILTER (WHERE extract(hour FROM timestamp) < 6 OR extract(hour FROM timestamp) >= 22) AS night,
                         count(*) FILTER (WHERE cross_border) AS cross_n,
                         mode() WITHIN GROUP (ORDER BY channel) AS top_channel
                  FROM tx GROUP BY day),
         top AS (SELECT b.day, count(*) AS n FROM tx JOIN base b ON b.day = tx.day AND tx.channel = b.top_channel
                 GROUP BY b.day)
    SELECT base.*, top.n AS top_n FROM base JOIN top USING (day) ORDER BY day"""

# Share of devices that sent for more than one customer (one customer's accounts sharing a phone is normal).
_DEVICE_CUSTOMERS = """
    SELECT t.timestamp::date AS day, t.device_id,
           count(DISTINCT coalesce(a.customer_id, t.sender_account_id)) AS customers
    FROM live.transactions t LEFT JOIN live.accounts a ON a.account_id = t.sender_account_id
    WHERE t.timestamp >= :since AND t.device_id IS NOT NULL AND t.sender_account_id IS NOT NULL"""
_SHARING_PER_DAY = f"""
    SELECT day, count(*) AS devices, count(*) FILTER (WHERE customers > 1) AS shared
    FROM ({_DEVICE_CUSTOMERS} GROUP BY 1, 2) d GROUP BY day"""
_SHARING_OVERALL = f"""
    SELECT count(*) AS devices, count(*) FILTER (WHERE customers > 1) AS shared FROM (
        SELECT t.device_id, count(DISTINCT coalesce(a.customer_id, t.sender_account_id)) AS customers
        FROM live.transactions t LEFT JOIN live.accounts a ON a.account_id = t.sender_account_id
        WHERE t.timestamp >= :since AND (CAST(:day AS date) IS NULL OR t.timestamp::date = CAST(:day AS date))
          AND t.device_id IS NOT NULL AND t.sender_account_id IS NOT NULL GROUP BY 1) d"""


_EMPTY_DAY = {"n": 0, "mean": 0.0, "median": 0.0, "p95": 0.0, "night": 0, "cross_n": 0, "top_channel": None, "top_n": 0}


def _days(conn: Connection, since) -> list[dict[str, Any]]:
    """Every bank day from the window's first day (the first transaction's day for `all`) to today, with zero
    metrics for days without traffic (e.g. while the bank was paused)."""
    found = {r["day"]: r for r in rows(conn, _DAILY, since=since)}
    last = bank_now(conn).date()
    first = since.date() if since != EPOCH else min(found, default=last)
    count = max(0, (last - first).days + 1)
    return [found.get(day, {**_EMPTY_DAY, "day": day}) for day in (first + timedelta(days=i) for i in range(count))]


def _selected(days: list[dict[str, Any]], period: str | None) -> list[dict[str, Any]]:
    if period is None:
        return days
    chosen = [d for d in days if str(d["day"]) == period]
    if not chosen:
        raise FileNotFoundError(f"unknown drift period: {period}")
    return chosen


def _ratio(part: int, whole: int) -> float:
    return round(part / whole, 4) if whole else 0.0


def _sharing_per_day(conn: Connection, since) -> dict[date, float]:
    return {r["day"]: _ratio(r["shared"], r["devices"]) for r in rows(conn, _SHARING_PER_DAY, since=since)}


def get_periods(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    with engine.connect() as c:
        since = window_start(c, window)
        days = _days(c, since)
        sharing = _sharing_per_day(c, since)
    return {"periods": [{
        "id": str(d["day"]),
        "label": str(d["day"]),
        "start_day": i,
        "end_day": i,
        "profile": None,
        "transactions": d["n"],
        "transactions_per_day": float(d["n"]),
        "mean_amount": round(float(d["mean"]), 2),
        "median_amount": round(float(d["median"]), 2),
        "night_share": _ratio(d["night"], d["n"]),
        "top_channel": d["top_channel"],
        "top_channel_share": _ratio(d["top_n"], d["n"]),
        "cross_border_share": _ratio(d["cross_n"], d["n"]),
        "device_sharing_fraction": sharing.get(d["day"], 0.0),
    } for i, d in enumerate(days, start=1)]}


def get_amounts(engine: Engine, window: timedelta | None, period: str | None = None) -> dict[str, Any]:
    with engine.connect() as c:
        days = _selected(_days(c, window_start(c, window)), period)
    return {"amounts": [{"period": str(d["day"]), "count": d["n"], "mean": round(float(d["mean"]), 2),
                         "median": round(float(d["median"]), 2), "p95": round(float(d["p95"]), 2)} for d in days]}


def get_channels(engine: Engine, window: timedelta | None, period: str | None = None) -> dict[str, Any]:
    with engine.connect() as c:
        since = window_start(c, window)
        wanted = [str(d["day"]) for d in _selected(_days(c, since), period)]
        counts = rows(c, "SELECT timestamp::date::text AS day, coalesce(channel, 'unknown') AS channel, count(*) AS n "
                         "FROM live.transactions WHERE timestamp >= :since GROUP BY 1, 2 ORDER BY 1, 3 DESC, 2", since=since)
    result: dict[str, dict[str, Any]] = {day: {"period": day} for day in wanted}  # traffic-free days stay empty
    totals: dict[str, int] = {}
    for r in counts:
        if r["day"] in wanted:
            totals[r["day"]] = totals.get(r["day"], 0) + r["n"]
    for r in counts:
        if r["day"] in wanted:
            result[r["day"]][r["channel"]] = _ratio(r["n"], totals[r["day"]])
    return {"channels": list(result.values())}


def get_international(engine: Engine, window: timedelta | None, period: str | None = None) -> dict[str, Any]:
    with engine.connect() as c:
        days = _selected(_days(c, window_start(c, window)), period)
    return {
        "international": [{"period": str(d["day"]), "international_ratio": _ratio(d["cross_n"], d["n"])} for d in days],
        "international_ratio": _ratio(sum(d["cross_n"] for d in days), sum(d["n"] for d in days)),
    }


def get_device_sharing(engine: Engine, window: timedelta | None, period: str | None = None) -> dict[str, Any]:
    with engine.connect() as c:
        since = window_start(c, window)
        days = _selected(_days(c, since), period)
        per_day = _sharing_per_day(c, since)
        overall = rows(c, _SHARING_OVERALL, since=since, day=days[0]["day"] if period else None)[0]
    return {
        "device_sharing": [{"period": str(d["day"]), "device_sharing_fraction": per_day.get(d["day"], 0.0)} for d in days],
        "device_sharing_fraction": _ratio(overall["shared"], overall["devices"]),
    }
