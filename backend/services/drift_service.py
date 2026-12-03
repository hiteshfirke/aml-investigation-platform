from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime
from typing import Any

from backend.services._utils import PROJECT_ROOT, parse_float, read_csv_rows, read_report


def _period_definitions(sim_id: str) -> tuple[list[dict[str, Any]], date | None]:
    """Drift periods recorded with the simulation (older runs: the current config)."""
    report = read_report(sim_id)
    periods = report.get("drift_periods")
    if periods is None:
        try:
            import yaml

            config = yaml.safe_load((PROJECT_ROOT / "config" / "simulation.yaml").read_text(encoding="utf-8"))
            drift = config.get("concept_drift", {}) or {}
            periods = drift.get("periods", []) if drift.get("enabled") else []
        except (OSError, ImportError):
            periods = []
    start = report.get("simulation_start")
    return periods, date.fromisoformat(start) if start else None


def _rows_by_period(sim_id: str) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, str]]]]:
    rows = read_csv_rows(sim_id, "transactions.csv")
    periods, start = _period_definitions(sim_id)
    if start is None and rows:
        start = min(datetime.fromisoformat(r["timestamp"]).date() for r in rows if r.get("timestamp"))
    by_period: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        if not row.get("timestamp") or start is None:
            continue
        day = (datetime.fromisoformat(row["timestamp"]).date() - start).days + 1
        for period in periods:
            if period["start_day"] <= day <= period["end_day"]:
                by_period[period["name"]].append(row)
                break
        else:
            by_period["outside_periods"].append(row)
    if not periods:
        by_period = {"all": rows}
        periods = [{"name": "all", "start_day": 1, "end_day": None, "profile": None}]
    return periods, by_period


def _selected(periods, by_period, period: str | None):
    names = [p["name"] for p in periods]
    if period:
        if period not in by_period and period not in names:
            raise FileNotFoundError(f"unknown drift period: {period}")
        names = [period]
    return [(name, by_period.get(name, [])) for name in names]


def _period_metrics(rows: list[dict[str, str]], days: int | None, owners: dict[str, str]) -> dict[str, Any]:
    """What a drift period changes: volume, amounts, timing, channels, borders, device sharing."""
    if not rows:
        return {}
    amounts = sorted(parse_float(r.get("amount")) for r in rows)
    hours = [datetime.fromisoformat(r["timestamp"]).hour for r in rows if r.get("timestamp")]
    channels = Counter(r.get("channel") or "unknown" for r in rows)
    channel, channel_count = channels.most_common(1)[0]
    return {
        "transactions_per_day": round(len(rows) / days, 1) if days else None,
        "mean_amount": round(sum(amounts) / len(amounts), 2),
        "median_amount": round(amounts[len(amounts) // 2], 2),
        "night_share": round(sum(1 for h in hours if h < 6 or h >= 22) / len(hours), 4) if hours else 0.0,
        "top_channel": channel,
        "top_channel_share": round(channel_count / len(rows), 4),
        "cross_border_share": _international_ratio(rows),
        "device_sharing_fraction": _device_sharing(rows, owners),
    }


def get_periods(sim_id: str) -> dict[str, Any]:
    periods, by_period = _rows_by_period(sim_id)
    owners = _account_owners(sim_id)
    result = []
    for p in periods:
        rows = by_period.get(p["name"], [])
        days = p["end_day"] - p["start_day"] + 1 if p.get("end_day") else None
        result.append({
            "id": p["name"],
            "label": p["name"].replace("_", " ").title(),
            "start_day": p["start_day"],
            "end_day": p["end_day"],
            "profile": p.get("profile"),
            "transactions": len(rows),
            **_period_metrics(rows, days, owners),
        })
    return {"periods": result}


def get_amounts(sim_id: str, period: str | None = None) -> dict[str, Any]:
    periods, by_period = _rows_by_period(sim_id)
    result = []
    for name, rows in _selected(periods, by_period, period):
        amounts = sorted(parse_float(r.get("amount")) for r in rows)
        result.append({
            "period": name,
            "count": len(amounts),
            "mean": round(sum(amounts) / len(amounts), 2) if amounts else 0.0,
            "median": round(amounts[len(amounts) // 2], 2) if amounts else 0.0,
            "p95": round(amounts[min(len(amounts) - 1, int(len(amounts) * 0.95))], 2) if amounts else 0.0,
        })
    return {"amounts": result}


def get_channels(sim_id: str, period: str | None = None) -> dict[str, Any]:
    periods, by_period = _rows_by_period(sim_id)
    result = []
    for name, rows in _selected(periods, by_period, period):
        counts = Counter(r.get("channel") or "unknown" for r in rows)
        total = sum(counts.values()) or 1
        result.append({"period": name, **{c: round(n / total, 4) for c, n in counts.most_common()}})
    return {"channels": result}


def _international_ratio(rows) -> float:
    cross = sum(1 for r in rows if r.get("sender_country") and r.get("receiver_country") and r["sender_country"] != r["receiver_country"])
    return round(cross / len(rows), 4) if rows else 0.0


def get_international(sim_id: str, period: str | None = None) -> dict[str, Any]:
    periods, by_period = _rows_by_period(sim_id)
    selected = _selected(periods, by_period, period)
    return {
        "international": [{"period": name, "international_ratio": _international_ratio(rows)} for name, rows in selected],
        "international_ratio": _international_ratio([r for _, rows in selected for r in rows]),
    }


def _account_owners(sim_id: str) -> dict[str, str]:
    return {a["account_id"]: a.get("customer_id") or a["account_id"] for a in read_csv_rows(sim_id, "accounts.csv")}


def _device_sharing(rows, owners: dict[str, str]) -> float:
    """Share of devices that sent transactions for more than one customer.

    One customer's accounts sharing their own phone is normal, so accounts are mapped to customers.
    """
    customers_per_device: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        if r.get("device_id") and r.get("sender_account_id"):
            customers_per_device[r["device_id"]].add(owners.get(r["sender_account_id"], r["sender_account_id"]))
    shared = sum(1 for customers in customers_per_device.values() if len(customers) > 1)
    return round(shared / len(customers_per_device), 4) if customers_per_device else 0.0


def get_device_sharing(sim_id: str, period: str | None = None) -> dict[str, Any]:
    periods, by_period = _rows_by_period(sim_id)
    selected = _selected(periods, by_period, period)
    owners = _account_owners(sim_id)
    return {
        "device_sharing": [{"period": name, "device_sharing_fraction": _device_sharing(rows, owners)} for name, rows in selected],
        "device_sharing_fraction": _device_sharing([r for _, rows in selected for r in rows], owners),
    }
