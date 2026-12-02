from __future__ import annotations

import json
from typing import Any

from backend.services import _utils


def list_simulations() -> list[str]:
    """Complete simulations, oldest first (the dashboard selects the last one)."""
    outputs = _utils.OUTPUTS_DIR
    if not outputs.exists():
        return []
    # simulation_summary.txt is written last, so its presence marks a complete run.
    complete = [p for p in outputs.iterdir() if p.is_dir() and p.name.startswith("SIM_") and (p / "simulation_summary.txt").exists()]
    return [p.name for p in sorted(complete, key=lambda p: ((p / "simulation_summary.txt").stat().st_mtime, p.name))]


def get_simulation_report(sim_id: str):
    report_path = _utils.get_simulation_dir(sim_id) / "simulation_report.json"
    if not report_path.exists():
        raise FileNotFoundError("simulation_report.json not found")
    with report_path.open("r", encoding="utf-8") as f:
        return json.load(f)


def summary_for_dashboard(sim_id: str) -> dict[str, Any]:
    try:
        report = get_simulation_report(sim_id)
        summary = report.get("summary", {})
        return {
            "customers": summary.get("customers", 0),
            "accounts": summary.get("accounts", 0),
            "transactions": summary.get("transactions", 0),
            "companies": summary.get("companies", 0),
            "devices": summary.get("devices", 0),
            "suspicious_ratio": summary.get("suspicious_transaction_pct", 0.0),
        }
    except Exception:
        return {}
