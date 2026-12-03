from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any

from backend.services._utils import hour_bucket, parse_float, read_csv_rows


def hourly(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "transactions.csv")
    counts = Counter()
    for row in rows:
        hour = hour_bucket(row.get("timestamp"))
        if hour is not None:
            counts[hour] += 1
    return {"hours": [{"hour": hour, "count": counts.get(hour, 0)} for hour in range(24)]}


def device_distribution(sim_id: str) -> dict[str, Any]:
    """How many accounts sent transactions from 1, 2, 3 or 4+ distinct devices."""
    devices_per_account: dict[str, set[str]] = defaultdict(set)
    for row in read_csv_rows(sim_id, "transactions.csv"):
        if row.get("sender_account_id") and row.get("device_id"):
            devices_per_account[row["sender_account_id"]].add(row["device_id"])
    buckets = Counter(min(len(devices), 4) for devices in devices_per_account.values())
    return {"distribution": [{"devices": "4+" if n == 4 else str(n), "count": buckets.get(n, 0)} for n in (1, 2, 3, 4)]}


def beneficiary_growth(sim_id: str) -> dict[str, Any]:
    """Per week of the simulation: payees used for the first time, and the running total."""
    first_used: dict[str, datetime] = {}
    for row in read_csv_rows(sim_id, "transactions.csv"):
        beneficiary, stamp = row.get("beneficiary_id"), row.get("timestamp")
        if beneficiary and stamp:
            when = datetime.fromisoformat(stamp)
            if beneficiary not in first_used or when < first_used[beneficiary]:
                first_used[beneficiary] = when
    if not first_used:
        return {"weeks": []}
    start = min(first_used.values()).date()
    new_per_week = Counter((when.date() - start).days // 7 for when in first_used.values())
    weeks, total = [], 0
    for week in range(max(new_per_week) + 1):
        total += new_per_week.get(week, 0)
        weeks.append({"week": week + 1, "start": str(start + timedelta(days=7 * week)), "new_beneficiaries": new_per_week.get(week, 0), "total_beneficiaries": total})
    return {"weeks": weeks}


def _customer_type(name: str) -> str:
    """Accept the API's plural group names ("students") as well as customer types ("student")."""
    return name[:-1] if name.endswith("s") and not name.endswith("ss") else name


def customer_comparison(sim_id: str, group_a: str = "students", group_b: str = "employees") -> dict[str, Any]:
    customer_type = {c["customer_id"]: c.get("customer_type") for c in read_csv_rows(sim_id, "customers.csv")}
    account_type = {a["account_id"]: customer_type.get(a.get("customer_id")) for a in read_csv_rows(sim_id, "accounts.csv")}
    transactions = read_csv_rows(sim_id, "transactions.csv")
    timestamps = [t["timestamp"] for t in transactions if t.get("timestamp")]
    span_days = 30.0
    if timestamps:
        span_days = max(1.0, (datetime.fromisoformat(max(timestamps)) - datetime.fromisoformat(min(timestamps))).days + 1)

    counts: dict[str, int] = Counter()
    amounts: dict[str, list[float]] = defaultdict(list)
    for tx in transactions:
        account = tx.get("sender_account_id")
        if account:
            counts[account] += 1
            amounts[account].append(parse_float(tx.get("amount")))

    def group(name: str) -> dict[str, Any]:
        wanted = _customer_type(name)
        members = [a for a, t in account_type.items() if t == wanted]
        sent = [amount for a in members for amount in amounts.get(a, [])]
        tx_per_month = sum(counts.get(a, 0) for a in members) / len(members) * 30 / span_days if members else 0.0
        return {
            "name": wanted.replace("_", " ").title(),
            "accounts": len(members),
            "avg_tx_per_month": round(tx_per_month, 2),
            "avg_amount": round(sum(sent) / len(sent), 2) if sent else 0.0,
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
