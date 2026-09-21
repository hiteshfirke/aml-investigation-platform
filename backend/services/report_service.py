from __future__ import annotations

import json
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUTS_DIR = PROJECT_ROOT / "outputs"


def list_simulations() -> list[str]:
    if not OUTPUTS_DIR.exists():
        return []
    return sorted([p.name for p in OUTPUTS_DIR.iterdir() if p.is_dir() and p.name.startswith("SIM_")])


def get_simulation_report(sim_id: str):
    sim_dir = OUTPUTS_DIR / sim_id
    if not sim_dir.exists() or not sim_dir.is_dir():
        raise FileNotFoundError("simulation not found")
    report_path = sim_dir / "simulation_report.json"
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
