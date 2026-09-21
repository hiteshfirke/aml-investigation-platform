from __future__ import annotations

from collections import Counter
from typing import Any

from backend.services._utils import parse_float, read_csv_rows, read_report


def get_periods(sim_id: str) -> dict[str, Any]:
    report = read_report(sim_id)
    summary = report.get("summary", {})
    return {
        "periods": [
            {"id": "baseline", "start_day": 1, "end_day": 90, "label": "Baseline"},
            {"id": "drift_1", "start_day": 91, "end_day": 180, "label": "Drift Period 1"},
            {"id": "drift_2", "start_day": 181, "end_day": 270, "label": "Drift Period 2"},
            {"id": "drift_3", "start_day": 271, "end_day": 365, "label": "Drift Period 3"},
        ],
        "simulation_summary": summary,
    }


def get_amounts(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "transactions.csv")
    if not rows:
        return {"amounts": [{"period": "baseline", "mean": 0, "p95": 0}]}
    amounts = [parse_float(row.get("amount"), 0.0) for row in rows]
    p95 = sorted(amounts)[max(0, int(len(amounts) * 0.95) - 1)]
    mean = sum(amounts) / max(1, len(amounts))
    return {"amounts": [{"period": "baseline", "mean": round(mean, 2), "p95": round(p95, 2)}]}


def get_channels(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "transactions.csv")
    if not rows:
        return {"channels": [{"period": "baseline", "UPI": 0.0, "IMPS": 0.0, "NEFT": 0.0}]}
    channel_counts = Counter(row.get("channel", "unknown") for row in rows)
    total = sum(channel_counts.values()) or 1
    channel_weights = {channel: round(count / total, 4) for channel, count in channel_counts.items()}
    return {"channels": [{"period": "baseline", **channel_weights}]}


def get_international(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "transactions.csv")
    if not rows:
        return {"international_ratio": 0.0}
    cross_border = sum(1 for row in rows if row.get("sender_country") and row.get("receiver_country") and row.get("sender_country") != row.get("receiver_country"))
    return {"international_ratio": round(cross_border / len(rows), 4)}


def get_device_sharing(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "transactions.csv")
    if not rows:
        return {"device_sharing_fraction": 0.0}
    shared = 0
    device_count: dict[str, set[str]] = {}
    for row in rows:
        device = row.get("device_id")
        account = row.get("sender_account_id") or row.get("receiver_account_id")
        if device and account:
            device_count.setdefault(device, set()).add(account)
    for accounts in device_count.values():
        if len(accounts) > 1:
            shared += 1
    return {"device_sharing_fraction": round(shared / max(1, len(device_count)), 4)}
