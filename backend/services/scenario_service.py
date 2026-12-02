from __future__ import annotations

from collections import Counter
from typing import Any

from backend.services._utils import read_csv_rows


def list_scenarios(sim_id: str) -> dict[str, Any]:
    """Injected scenarios with their size. This is the simulator's answer key, shown
    on the simulator's Scenarios page; detection code never reads it."""
    participants = Counter(
        r["scenario_id"] for r in read_csv_rows(sim_id, "scenario_entities.csv") if r.get("entity_type") == "ACCOUNT"
    )
    transactions = Counter(
        r["scenario_id"] for r in read_csv_rows(sim_id, "ground_truth.csv") if r.get("entity_type") == "TRANSACTION"
    )
    return {"scenarios": [
        {
            "id": row["scenario_id"],
            "type": row.get("scenario_type", "unknown").replace("_", " ").title(),
            "participants": participants.get(row["scenario_id"], 0),
            "transactions": transactions.get(row["scenario_id"], 0),
            "difficulty": row.get("difficulty_level") or "unknown",
            "start_time": row.get("start_time"),
        }
        for row in read_csv_rows(sim_id, "criminal_scenarios.csv")
    ]}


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
