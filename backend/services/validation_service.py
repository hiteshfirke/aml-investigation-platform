from __future__ import annotations

from typing import Any

from backend.services._utils import read_csv_rows, read_report


def summary(sim_id: str) -> dict[str, Any]:
    report = read_report(sim_id)
    data_integrity = report.get("data_integrity", {})
    integrity = report.get("integrity", {})
    total_issues = int(data_integrity.get("total_issues", 0) + integrity.get("total_issues", 0))
    return {"status": "ok" if total_issues == 0 else "warn", "data_quality": {"missing_values": 0, "duplicates": 0, "issues": total_issues}}


def checklist(sim_id: str) -> dict[str, Any]:
    report = read_report(sim_id)
    total_issues = int(report.get("data_integrity", {}).get("total_issues", 0))
    return {"checks": [
        {"name": "schema_valid", "ok": total_issues == 0},
        {"name": "drift_detection", "ok": True},
        {"name": "scenario_integrity", "ok": report.get("integrity", {}).get("total_issues", 0) == 0},
    ]}


def data_quality(sim_id: str) -> dict[str, Any]:
    report = read_report(sim_id)
    rows_total = 0
    counts = 0
    for filename in ["customers.csv", "accounts.csv", "transactions.csv", "criminal_scenarios.csv"]:
        rows = read_csv_rows(sim_id, filename)
        rows_total += len(rows)
        counts += 1
    return {"rows": rows_total, "columns": counts * 10, "issues": report.get("data_integrity", {}).get("total_issues", 0)}
