from __future__ import annotations

from collections import Counter
from typing import Any

from backend.services._utils import read_csv_rows, read_report


def get_customers(sim_id: str, limit: int = 200, offset: int = 0) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "customers.csv")
    if not rows:
        raise FileNotFoundError("customers.csv not found")
    start = offset
    end = offset + limit
    page = rows[start:end]
    return {"count": len(page), "rows": page}


def customer_types(sim_id: str) -> dict[str, Any]:
    report = read_report(sim_id)
    summary = report.get("summary", {})
    rows = read_csv_rows(sim_id, "customers.csv")
    if rows:
        counts = Counter(row.get("customer_type", "unknown") for row in rows)
        breakdown = [{"type": key, "count": value} for key, value in counts.items()]
        return {"total": len(rows), "breakdown": breakdown}
    fallback_total = int(summary.get("customers") or 0)
    return {"total": fallback_total, "breakdown": [{"type": "employee", "count": fallback_total}]}


def income_distribution(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "customers.csv")
    if not rows:
        return {"bins": []}
    incomes = [float(row.get("income_monthly", 0) or 0) for row in rows]
    bins = [
        {"min": 0, "max": 10000, "count": sum(1 for value in incomes if 0 <= value < 10000)},
        {"min": 10000, "max": 25000, "count": sum(1 for value in incomes if 10000 <= value < 25000)},
        {"min": 25000, "max": 50000, "count": sum(1 for value in incomes if 25000 <= value < 50000)},
        {"min": 50000, "max": 100000, "count": sum(1 for value in incomes if 50000 <= value < 100000)},
        {"min": 100000, "max": 250000, "count": sum(1 for value in incomes if 100000 <= value < 250000)},
    ]
    return {"bins": bins}


def age_distribution(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "customers.csv")
    if not rows:
        return {"buckets": []}
    buckets = [
        {"age_range": "18-24", "count": sum(1 for row in rows if 18 <= int(row.get("age", 0) or 0) <= 24)},
        {"age_range": "25-34", "count": sum(1 for row in rows if 25 <= int(row.get("age", 0) or 0) <= 34)},
        {"age_range": "35-44", "count": sum(1 for row in rows if 35 <= int(row.get("age", 0) or 0) <= 44)},
        {"age_range": "45-54", "count": sum(1 for row in rows if 45 <= int(row.get("age", 0) or 0) <= 54)},
        {"age_range": "55-64", "count": sum(1 for row in rows if 55 <= int(row.get("age", 0) or 0) <= 64)},
        {"age_range": "65+", "count": sum(1 for row in rows if int(row.get("age", 0) or 0) >= 65)},
    ]
    return {"buckets": buckets}


def geography(sim_id: str) -> dict[str, Any]:
    """Customers per country, with the transactions sent from it and how many crossed a border."""
    rows = read_csv_rows(sim_id, "customers.csv")
    if not rows:
        return {"countries": []}
    customers = Counter(row.get("country", "unknown") for row in rows)
    sent, cross = Counter(), Counter()
    for tx in read_csv_rows(sim_id, "transactions.csv"):
        country = tx.get("sender_country")
        if country:
            sent[country] += 1
            if tx.get("receiver_country") and tx["receiver_country"] != country:
                cross[country] += 1
    total = sum(customers.values())
    countries = [
        {
            "country": country,
            "count": count,
            "share": round(count / total, 4),
            "transactions_sent": sent[country],
            "cross_border_share": round(cross[country] / sent[country], 4) if sent[country] else 0.0,
        }
        for country, count in customers.most_common(10)
    ]
    return {"countries": countries}
