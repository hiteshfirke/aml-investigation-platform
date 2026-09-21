from __future__ import annotations

from collections import Counter
from typing import Any

from backend.services._utils import read_csv_rows


def list_scenarios(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "criminal_scenarios.csv")
    return {"scenarios": [row.get("scenario_type", "unknown") for row in rows]}


def prevalence(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "criminal_scenarios.csv")
    if not rows:
        return {"prevalence": []}
    counts = Counter(row.get("scenario_type", "unknown") for row in rows)
    return {"prevalence": [{"scenario": name, "count": count} for name, count in counts.items()]}


def multi_stage(sim_id: str, scenario_id: str | None = None) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "scenario_entities.csv")
    if not rows:
        return {"stages": []}
    if scenario_id:
        rows = [row for row in rows if row.get("scenario_id") == scenario_id]
    by_scenario = {}
    for row in rows:
        scenario = row.get("scenario_id")
        by_scenario.setdefault(scenario, []).append(row)
    if not by_scenario:
        return {"stages": []}
    stages = []
    for idx, (scenario, items) in enumerate(by_scenario.items(), start=1):
        stages.append({"stage": idx, "id": scenario, "entities": len(items), "roles": sorted({item.get("role", "unknown") for item in items})})
    return {"stages": stages}
