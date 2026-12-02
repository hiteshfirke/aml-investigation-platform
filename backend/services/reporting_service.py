from __future__ import annotations

from typing import Any

from aml_simulator.schema import DATASET_SCHEMA
from backend.services import drift_service
from backend.services._utils import get_simulation_dir, read_report

# Files the API may serve from a simulation folder. Anything else is refused.
REPORT_FILES = {
    "simulation_report.json": "Simulation & validation report (JSON)",
    "simulation_validation.txt": "Validation report (text)",
    "simulation_summary.txt": "Simulation summary (text)",
    "dashboard.html": "Static simulation dashboard (HTML)",
}
DATASET_FILES = {f"{name}.csv": f"Dataset: {name}" for name in DATASET_SCHEMA if name != "agent_results"}
DOWNLOADABLE = {**REPORT_FILES, **DATASET_FILES}


def file_url(sim_id: str, name: str) -> str:
    return f"/api/simulations/{sim_id}/files/{name}"


def resolve_file(sim_id: str, name: str):
    if name not in DOWNLOADABLE:
        raise FileNotFoundError("file not available")
    path = get_simulation_dir(sim_id) / name
    if not path.is_file():
        raise FileNotFoundError("file not available")
    return path


def simulation_report(sim_id: str) -> dict[str, Any]:
    folder = get_simulation_dir(sim_id)
    report = read_report(sim_id)
    files = [
        {"name": name, "label": label, "url": file_url(sim_id, name)}
        for name, label in DOWNLOADABLE.items()
        if (folder / name).is_file()
    ]
    return {"simulation_id": sim_id, "summary": report.get("summary", {}), "files": files}


def behavior_report(sim_id: str) -> dict[str, Any]:
    return {"behavior_summary": read_report(sim_id).get("summary", {}), "report_url": file_url(sim_id, "simulation_report.json")}


def drift_report(sim_id: str) -> dict[str, Any]:
    report = read_report(sim_id)
    return {
        "drift_summary": {
            "concept_drift_enabled": report.get("concept_drift_enabled", False),
            "difficulty_level": report.get("difficulty_level"),
            "periods": drift_service.get_periods(sim_id)["periods"],
            **report.get("drift", {}),
        },
        "report_url": file_url(sim_id, "simulation_report.json"),
    }
