"""Population: who banks here (live.customers / live.accounts, not windowed) and where money is sent from."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import Engine

from backend.services._live import one, rows, window_start

INCOME_BINS = [(0, 10000), (10000, 25000), (25000, 50000), (50000, 100000), (100000, 250000)]
AGE_BUCKETS = [("18-24", 18, 24), ("25-34", 25, 34), ("35-44", 35, 44), ("45-54", 45, 54), ("55-64", 55, 64),
               ("65+", 65, 200)]


def get_customers(engine: Engine, window: timedelta | None, limit: int = 200, offset: int = 0) -> dict[str, Any]:
    with engine.connect() as c:
        page = rows(c, "SELECT * FROM live.customers ORDER BY customer_id LIMIT :n OFFSET :o", n=min(limit, 2000), o=offset)
    return {"count": len(page), "rows": page}


def customer_types(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    with engine.connect() as c:
        breakdown = rows(c, "SELECT coalesce(customer_type, 'unknown') AS type, count(*) AS count FROM live.customers "
                            "GROUP BY 1 ORDER BY 2 DESC, 1")
    return {"total": sum(b["count"] for b in breakdown), "breakdown": breakdown}


def income_distribution(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    with engine.connect() as c:
        counts = one(c, "SELECT " + ", ".join(
            f"count(*) FILTER (WHERE income_monthly >= {lo} AND income_monthly < {hi}) AS b{i}"
            for i, (lo, hi) in enumerate(INCOME_BINS)) + " FROM live.customers")
    return {"bins": [{"min": lo, "max": hi, "count": counts[f"b{i}"]} for i, (lo, hi) in enumerate(INCOME_BINS)]}


def age_distribution(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    with engine.connect() as c:
        counts = one(c, "SELECT " + ", ".join(
            f"count(*) FILTER (WHERE age BETWEEN {lo} AND {hi}) AS b{i}" for i, (_, lo, hi) in enumerate(AGE_BUCKETS))
            + " FROM live.customers")
    return {"buckets": [{"age_range": label, "count": counts[f"b{i}"]} for i, (label, _, _) in enumerate(AGE_BUCKETS)]}


def geography(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    """Top 10 customer countries, with the transactions sent from each in the window and the cross-border share."""
    with engine.connect() as c:
        since = window_start(c, window)
        countries = rows(c, """
            WITH cust AS (SELECT coalesce(country, 'unknown') AS country, count(*) AS count FROM live.customers GROUP BY 1),
                 sent AS (SELECT sender_country AS country, count(*) AS n,
                                 count(*) FILTER (WHERE receiver_country IS NOT NULL AND receiver_country <> sender_country) AS cross_n
                          FROM live.transactions WHERE timestamp >= :since AND sender_country IS NOT NULL GROUP BY 1)
            SELECT cust.country, cust.count,
                   round((cust.count::numeric / sum(cust.count) OVER ()), 4)::float AS share,
                   coalesce(sent.n, 0) AS transactions_sent,
                   CASE WHEN sent.n > 0 THEN round(sent.cross_n::numeric / sent.n, 4)::float ELSE 0.0 END AS cross_border_share
            FROM cust LEFT JOIN sent USING (country) ORDER BY cust.count DESC, cust.country LIMIT 10""", since=since)
    return {"countries": countries}
