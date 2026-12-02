from __future__ import annotations

from collections import Counter
from typing import Any

from aml_simulator.exporters.postgres import NULLABLE_COLUMNS, PRIMARY_KEYS
from aml_simulator.schema import DATASET_SCHEMA
from backend.services._utils import get_simulation_dir, read_csv_rows, read_report


def data_quality(sim_id: str) -> dict[str, Any]:
    """Measured over every exported dataset: empty required cells, duplicate primary keys."""
    get_simulation_dir(sim_id)
    report = read_report(sim_id)
    rows_total = required_cells = missing = duplicates = 0
    tables = 0
    for table, columns in DATASET_SCHEMA.items():
        rows = read_csv_rows(sim_id, f"{table}.csv")
        if not rows:
            continue
        tables += 1
        rows_total += len(rows)
        required = [c for c in columns if c not in NULLABLE_COLUMNS.get(table, set())]
        required_cells += len(rows) * len(required)
        missing += sum(1 for r in rows for c in required if not r.get(c))
        key = PRIMARY_KEYS.get(table, [])
        if key:
            counts = Counter(tuple(r.get(k) for k in key) for r in rows)
            duplicates += sum(n - 1 for n in counts.values() if n > 1)
    return {
        "tables": tables,
        "rows": rows_total,
        "missing_values_pct": round(100 * missing / required_cells, 3) if required_cells else 0.0,
        "duplicate_rows": duplicates,
        "invalid_references": int(report.get("data_integrity", {}).get("total_issues", 0)),
    }


def checklist(sim_id: str) -> dict[str, Any]:
    report = read_report(sim_id)
    quality = data_quality(sim_id)
    scenario_issues = int(report.get("integrity", {}).get("total_issues", 0))
    checks = [
        ("Referential integrity", quality["invalid_references"] == 0, f"{quality['invalid_references']} invalid references"),
        ("Required values present", quality["missing_values_pct"] == 0, f"{quality['missing_values_pct']}% of required cells empty"),
        ("Unique primary keys", quality["duplicate_rows"] == 0, f"{quality['duplicate_rows']} duplicate keys"),
        ("Scenario integrity", scenario_issues == 0, f"{scenario_issues} scenario issues"),
        ("Drift report generated", bool(report.get("drift")), "drift metrics present" if report.get("drift") else "no drift metrics"),
    ]
    return {"checklist": [{"name": name, "ok": ok, "status": "ok" if ok else "warn", "detail": detail} for name, ok, detail in checks]}


def summary(sim_id: str) -> dict[str, Any]:
    items = checklist(sim_id)["checklist"]
    passed = sum(item["ok"] for item in items)
    return {
        "validation_score": round(100 * passed / len(items), 1),
        "checks_passed": passed == len(items),
        "passed": passed,
        "total": len(items),
        "data_quality": data_quality(sim_id),
    }
