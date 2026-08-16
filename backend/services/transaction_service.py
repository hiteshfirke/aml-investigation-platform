from pathlib import Path
import csv
from typing import List, Dict, Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUTS_DIR = PROJECT_ROOT / "outputs"


def get_transactions(sim_id: str, limit: int = 100, offset: int = 0) -> Dict[str, Any]:
    sim_dir = OUTPUTS_DIR / sim_id
    if not sim_dir.exists() or not sim_dir.is_dir():
        raise FileNotFoundError("simulation not found")
    csv_path = sim_dir / "transactions.csv"
    if not csv_path.exists():
        raise FileNotFoundError("transactions.csv not found")

    results: List[Dict[str, Any]] = []
    with csv_path.open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        # skip offset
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


# Convenience: first-N head
def stream_transactions_head(sim_id: str, rows: int = 100) -> Dict[str, Any]:
    return get_transactions(sim_id, limit=rows, offset=0)


# Placeholder: return a small transactions summary used by frontend mocks
def get_transactions_summary(sim_id: str) -> Dict[str, Any]:
    # Try to read simulation_report.json for summary, fall back to mock values
    report_path = OUTPUTS_DIR / sim_id / "simulation_report.json"
    if report_path.exists():
        try:
            import json
            with report_path.open("r", encoding="utf-8") as f:
                r = json.load(f)
            return r.get("transactions_summary", {})
        except Exception:
            pass
    # default mock summary
    return {"total_transactions": 2300000, "average_amount": 34200, "international_ratio": 0.12, "suspicious_ratio": 0.032}
