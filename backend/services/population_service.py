from pathlib import Path
import csv
from typing import List, Dict, Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUTS_DIR = PROJECT_ROOT / "outputs"


def get_customers(sim_id: str, limit: int = 200, offset: int = 0) -> Dict[str, Any]:
    sim_dir = OUTPUTS_DIR / sim_id
    if not sim_dir.exists() or not sim_dir.is_dir():
        raise FileNotFoundError("simulation not found")
    csv_path = sim_dir / "customers.csv"
    if not csv_path.exists():
        raise FileNotFoundError("customers.csv not found")

    results: List[Dict[str, Any]] = []
    with csv_path.open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for _ in range(offset):
            try:
                next(reader)
            except StopIteration:
                break
        for i, row in enumerate(reader):
            if i >= limit:
                break
            results.append(row)

    return {"count": len(results), "rows": results}


# Placeholder population endpoints used by frontend

def customer_types(sim_id: str) -> Dict[str, Any]:
    # Try to locate a population summary in simulation_report.json
    report_path = OUTPUTS_DIR / sim_id / "simulation_report.json"
    if report_path.exists():
        try:
            import json
            with report_path.open("r", encoding="utf-8") as f:
                r = json.load(f)
            return r.get("population", {}).get("customer_types", {})
        except Exception:
            pass
    return {"total": 100000, "breakdown": [{"type": "retail", "count": 80000}, {"type": "business", "count": 20000}]}
