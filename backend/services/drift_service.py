from pathlib import Path
import json
from typing import Dict, Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUTS_DIR = PROJECT_ROOT / "outputs"


def get_periods(sim_id: str) -> Dict[str, Any]:
    # Attempt to read from simulation report
    report_path = OUTPUTS_DIR / sim_id / "simulation_report.json"
    if report_path.exists():
        try:
            with report_path.open("r", encoding="utf-8") as f:
                r = json.load(f)
            return r.get("drift", {}).get("periods", {})
        except Exception:
            pass
    # Fallback mock
    return {"periods": ["2025-01","2025-02","2025-03"]}


def get_amounts(sim_id: str) -> Dict[str, Any]:
    return {"amounts": [{"period":"2025-01","mean":1200,"p95":9000}]}


def get_channels(sim_id: str) -> Dict[str, Any]:
    return {"channels": [{"period":"2025-01","UPI":0.45,"IMPS":0.15,"NEFT":0.1}]}


def get_international(sim_id: str) -> Dict[str, Any]:
    return {"international_ratio": 0.12}


def get_device_sharing(sim_id: str) -> Dict[str, Any]:
    return {"device_sharing_fraction": 0.07}
