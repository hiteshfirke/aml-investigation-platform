from __future__ import annotations

from typing import Any

from backend.services._utils import read_report


def simulation_report(sim_id: str) -> dict[str, Any]:
    return read_report(sim_id)


def behavior_report(sim_id: str) -> dict[str, Any]:
    report = read_report(sim_id)
    return {"behavior_summary": report.get("summary", {})}


def drift_report(sim_id: str) -> dict[str, Any]:
    report = read_report(sim_id)
    return {"drift_summary": {"concept_drift_enabled": report.get("concept_drift_enabled", False), "difficulty_level": report.get("difficulty_level", "medium")}}
