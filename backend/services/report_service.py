"""Overview: the bank's size (not windowed) and its traffic in the window, in the simulator report's keys."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import Engine

from backend.services._live import one, window_start
from backend.services.transaction_service import CROSS_BORDER


def overview_summary(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    with engine.connect() as c:
        since = window_start(c, window)
        s = one(c, f"""
            WITH tx AS (SELECT * FROM live.transactions WHERE timestamp >= :since)
            SELECT (SELECT count(*) FROM live.customers) AS customers, (SELECT count(*) FROM live.accounts) AS accounts,
                   (SELECT count(*) FROM live.companies) AS companies, (SELECT count(*) FROM live.devices) AS devices,
                   (SELECT count(*) FROM live.beneficiaries) AS beneficiaries,
                   (SELECT count(*) FROM live.alerts WHERE last_seen_bank >= :since) AS alerts,
                   (SELECT count(*) FROM live.login_events WHERE timestamp >= :since) AS logins,
                   count(*) AS transactions, count(DISTINCT merchant_id) AS merchants, count(DISTINCT ip_id) AS ips,
                   count(*) FILTER (WHERE sender_account_id IN (SELECT account_id FROM live.alerts)) AS flagged,
                   count(*) FILTER (WHERE {CROSS_BORDER}) AS cross_n,
                   count(*) FILTER (WHERE extract(hour FROM timestamp) < 6 OR extract(hour FROM timestamp) >= 22) AS night,
                   avg(amount) AS average, percentile_cont(0.5) WITHIN GROUP (ORDER BY amount) AS median,
                   percentile_cont(0.95) WITHIN GROUP (ORDER BY amount) AS p95,
                   extract(epoch FROM max(timestamp) - min(timestamp)) / 86400 AS span_days,
                   count(DISTINCT sender_account_id) FILTER (WHERE device_id IS NOT NULL) AS device_senders,
                   count(DISTINCT (sender_account_id, device_id)) FILTER (WHERE device_id IS NOT NULL) AS device_pairs,
                   count(DISTINCT sender_account_id) FILTER (WHERE beneficiary_id IS NOT NULL) AS payee_senders,
                   count(DISTINCT (sender_account_id, beneficiary_id)) FILTER (WHERE beneficiary_id IS NOT NULL) AS payee_pairs
            FROM tx""", since=since)
    n = s["transactions"]
    pct = lambda part: round(100 * part / n, 2) if n else 0.0  # noqa: E731
    money = lambda v: round(float(v), 2) if v is not None else 0.0  # noqa: E731
    days = window.total_seconds() / 86400 if window else max(1.0, float(s["span_days"] or 0))
    return {
        "customers": s["customers"],
        "accounts": s["accounts"],
        "companies": s["companies"],
        "merchants": s["merchants"],
        "devices": s["devices"],
        "ips": s["ips"],
        "beneficiaries": s["beneficiaries"],
        "transactions": n,
        "scenarios": s["alerts"],  # the live view: alerts raised by the agents in the window, not planted schemes
        "suspicious_transaction_pct": pct(s["flagged"]),
        "international_transaction_pct": pct(s["cross_n"]),
        "night_transaction_pct": pct(s["night"]),
        "average_amount": money(s["average"]),
        "median_amount": money(s["median"]),
        "amount_95th_percentile": money(s["p95"]),
        "avg_transactions_per_account_per_day": round(n / max(1, s["accounts"]) / days, 4),
        "avg_devices_per_account": round(s["device_pairs"] / s["device_senders"], 2) if s["device_senders"] else 0.0,
        "avg_beneficiaries_per_account": round(s["payee_pairs"] / s["payee_senders"], 2) if s["payee_senders"] else 0.0,
        "avg_accounts_per_customer": round(s["accounts"] / s["customers"], 2) if s["customers"] else 0.0,
        "valid_transaction_timestamps_pct": 100.0 if n else 0.0,  # timestamp is NOT NULL in live.transactions
        "valid_login_timestamps_pct": 100.0 if s["logins"] else 0.0,
    }
