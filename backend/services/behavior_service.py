"""Customer behaviour in a rolling window: timing, device use, payee growth, segment comparison."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import Engine

from backend.services._live import one, rows, window_start


def hourly(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    with engine.connect() as c:
        counts = {r["hour"]: r["count"] for r in rows(
            c, "SELECT extract(hour FROM timestamp)::int AS hour, count(*) AS count FROM live.transactions "
               "WHERE timestamp >= :since GROUP BY 1", since=window_start(c, window))}
    return {"hours": [{"hour": hour, "count": counts.get(hour, 0)} for hour in range(24)]}


def device_distribution(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    """How many accounts sent transactions from 1, 2, 3 or 4+ distinct devices."""
    with engine.connect() as c:
        buckets = {r["n"]: r["count"] for r in rows(c, """
            SELECT least(n, 4) AS n, count(*) AS count FROM (
                SELECT sender_account_id, count(DISTINCT device_id) AS n FROM live.transactions
                WHERE timestamp >= :since AND sender_account_id IS NOT NULL AND device_id IS NOT NULL
                GROUP BY 1) per_account GROUP BY 1""", since=window_start(c, window))}
    return {"distribution": [{"devices": "4+" if n == 4 else str(n), "count": buckets.get(n, 0)} for n in (1, 2, 3, 4)]}


def beneficiary_growth(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    """Per week of the window: payees used for the first time, and the running total."""
    with engine.connect() as c:
        per_week = rows(c, """
            WITH first_use AS (SELECT beneficiary_id, min(timestamp)::date AS day FROM live.transactions
                               WHERE timestamp >= :since AND beneficiary_id IS NOT NULL GROUP BY 1),
                 start AS (SELECT min(day) AS day FROM first_use)
            SELECT (f.day - s.day) / 7 AS week, (s.day + 7 * ((f.day - s.day) / 7))::text AS start, count(*) AS new
            FROM first_use f CROSS JOIN start s GROUP BY 1, 2 ORDER BY 1""", since=window_start(c, window))
    weeks, total = [], 0
    for w in per_week:
        total += w["new"]
        weeks.append({"week": w["week"] + 1, "start": w["start"], "new_beneficiaries": w["new"], "total_beneficiaries": total})
    return {"weeks": weeks}


def _customer_type(name: str) -> str:
    """Accept the API's plural group names ("students") as well as customer types ("student")."""
    return name[:-1] if name.endswith("s") and not name.endswith("ss") else name


def customer_comparison(engine: Engine, window: timedelta | None, group_a: str = "students",
                        group_b: str = "employees") -> dict[str, Any]:
    with engine.connect() as c:
        since = window_start(c, window)
        span = one(c, "SELECT greatest(1, coalesce(max(timestamp)::date - min(timestamp)::date + 1, 30)) AS days "
                      "FROM live.transactions WHERE timestamp >= :since", since=since)["days"]

        def group(name: str) -> dict[str, Any]:
            wanted = _customer_type(name)
            g = one(c, """
                WITH members AS (SELECT a.account_id FROM live.accounts a JOIN live.customers cu USING (customer_id)
                                 WHERE cu.customer_type = :t)
                SELECT (SELECT count(*) FROM members) AS accounts, count(t.amount) AS n, avg(t.amount) AS avg_amount
                FROM live.transactions t WHERE t.timestamp >= :since
                  AND t.sender_account_id IN (SELECT account_id FROM members)""", t=wanted, since=since)
            accounts = g["accounts"] or 0
            return {
                "name": wanted.replace("_", " ").title(),
                "accounts": accounts,
                "avg_tx_per_month": round(g["n"] / accounts * 30 / span, 2) if accounts else 0.0,
                "avg_amount": round(float(g["avg_amount"]), 2) if g["avg_amount"] is not None else 0.0,
            }

        a, b = group(group_a), group(group_b)
    return {
        "groupA": a,
        "groupB": b,
        "comparison": {
            "diff_tx_per_month": round(b["avg_tx_per_month"] - a["avg_tx_per_month"], 2),
            "diff_avg_amount": round(b["avg_amount"] - a["avg_amount"], 2),
        },
    }
