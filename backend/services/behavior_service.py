from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from backend.services._utils import hour_bucket, month_bucket, read_csv_rows


def hourly(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "transactions.csv")
    counts = Counter()
    for row in rows:
        hour = hour_bucket(row.get("timestamp"))
        if hour is not None:
            counts[hour] += 1
    return {"hours": [{"hour": hour, "count": counts.get(hour, 0)} for hour in range(24)]}


def device_distribution(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "transactions.csv")
    counts = Counter(row.get("device_id") or "UNKNOWN" for row in rows)
    distribution = [{"devices": 1, "count": value} for _, value in sorted(counts.items(), key=lambda item: item[1], reverse=True)[:4]]
    return {"distribution": distribution}


def beneficiary_growth(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "transactions.csv")
    month_map: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        bucket = month_bucket(row.get("timestamp"))
        beneficiary = row.get("beneficiary_id")
        if bucket and beneficiary:
            month_map[bucket].add(beneficiary)
    growth = [{"month": month, "total_beneficiaries": len(values)} for month, values in sorted(month_map.items())]
    return {"months": growth}


def customer_comparison(sim_id: str) -> dict[str, Any]:
    customers = read_csv_rows(sim_id, "customers.csv")
    transactions = read_csv_rows(sim_id, "transactions.csv")
    account_to_type = {}
    for customer in customers:
        account_id = customer.get("customer_id")
        account_to_type[account_id] = customer.get("customer_type", "unknown")

    account_counts: dict[str, int] = Counter()
    for tx in transactions:
        for key in ("sender_account_id", "receiver_account_id"):
            account = tx.get(key)
            if account:
                account_counts[account] += 1

    by_type: dict[str, list[int]] = defaultdict(list)
    for account, count in account_counts.items():
        customer_type = account_to_type.get(account)
        if customer_type:
            by_type[customer_type].append(count)

    if not by_type:
        return {"groupA": {"avg_tx_per_month": 0, "suspicious_share": 0}, "groupB": {"avg_tx_per_month": 0, "suspicious_share": 0}, "comparison": {"diff_tx_per_month": 0, "diff_suspicious_share": 0}}

    ordered = sorted(by_type.items())
    group_a = ordered[0][1]
    group_b = ordered[-1][1] if len(ordered) > 1 else ordered[0][1]
    avg_a = sum(group_a) / max(1, len(group_a))
    avg_b = sum(group_b) / max(1, len(group_b))
    return {
        "groupA": {"avg_tx_per_month": round(avg_a, 2), "suspicious_share": 0.0},
        "groupB": {"avg_tx_per_month": round(avg_b, 2), "suspicious_share": 0.0},
        "comparison": {"diff_tx_per_month": round(avg_b - avg_a, 2), "diff_suspicious_share": 0.0},
    }
