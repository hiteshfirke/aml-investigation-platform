from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Iterable

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTPUTS_DIR = PROJECT_ROOT / "outputs"


def get_simulation_dir(sim_id: str) -> Path:
    sim_dir = (OUTPUTS_DIR / sim_id).resolve()
    # sim_id comes from the URL: only accept a direct child of OUTPUTS_DIR ("..", "/" etc. rejected).
    if sim_dir.parent != OUTPUTS_DIR.resolve() or not sim_dir.is_dir():
        raise FileNotFoundError("simulation not found")
    return sim_dir


def read_report(sim_id: str) -> dict[str, Any]:
    report_path = get_simulation_dir(sim_id) / "simulation_report.json"
    if not report_path.exists():
        return {}
    with report_path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def read_csv_rows(sim_id: str, filename: str) -> list[dict[str, str]]:
    csv_path = get_simulation_dir(sim_id) / filename
    if not csv_path.exists():
        return []
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        return list(reader)


def parse_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def month_bucket(timestamp: str | None) -> str | None:
    if not timestamp:
        return None
    try:
        return timestamp[:7]
    except Exception:
        return None


def hour_bucket(timestamp: str | None) -> int | None:
    if not timestamp:
        return None
    try:
        return int(timestamp[11:13])
    except (IndexError, ValueError):
        return None
