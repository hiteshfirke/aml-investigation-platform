from pathlib import Path
import json
from typing import List

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUTS_DIR = PROJECT_ROOT / "outputs"


def list_simulations() -> List[str]:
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


# Lightweight placeholder for other report operations
def summary_for_dashboard(sim_id: str):
    try:
        r = get_simulation_report(sim_id)
        return r.get("overview", {})
    except Exception:
        return {}
