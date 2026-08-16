from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Dict, Any
import os
import json
import csv
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUTS_DIR = PROJECT_ROOT / "outputs"

app = FastAPI(title="SBS Data API", version="0.1")

# Allow CORS for local frontend dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4173", "http://127.0.0.1:4173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def list_simulation_dirs() -> List[str]:
    if not OUTPUTS_DIR.exists():
        return []
    return sorted([p.name for p in OUTPUTS_DIR.iterdir() if p.is_dir() and p.name.startswith("SIM_")])


@app.get("/api/simulations")
def get_simulations():
    sims = list_simulation_dirs()
    return JSONResponse({"simulations": sims})


@app.get("/api/simulations/{sim_id}/report")
def get_simulation_report(sim_id: str):
    sim_dir = OUTPUTS_DIR / sim_id
    if not sim_dir.exists() or not sim_dir.is_dir():
        raise HTTPException(status_code=404, detail="simulation not found")
    report_path = sim_dir / "simulation_report.json"
    if not report_path.exists():
        raise HTTPException(status_code=404, detail="simulation_report.json not found")
    with report_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return JSONResponse(data)


@app.get("/api/simulations/{sim_id}/transactions")
def get_transactions(sim_id: str, limit: int = Query(100, ge=1, le=5000), offset: int = Query(0, ge=0)):
    sim_dir = OUTPUTS_DIR / sim_id
    if not sim_dir.exists() or not sim_dir.is_dir():
        raise HTTPException(status_code=404, detail="simulation not found")
    csv_path = sim_dir / "transactions.csv"
    if not csv_path.exists():
        raise HTTPException(status_code=404, detail="transactions.csv not found")

    results: List[Dict[str, Any]] = []
    try:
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
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"error reading CSV: {e}")

    return JSONResponse({"count": len(results), "rows": results})


@app.get("/api/simulations/{sim_id}/transactions/stream")
def stream_transactions_head(sim_id: str, rows: int = Query(100, ge=1, le=10000)):
    # Convenience endpoint that returns the first N rows (like head)
    return get_transactions(sim_id, limit=rows, offset=0)


@app.get("/api/simulations/{sim_id}/customers")
def get_customers(sim_id: str, limit: int = Query(200, ge=1, le=2000), offset: int = Query(0, ge=0)):
    sim_dir = OUTPUTS_DIR / sim_id
    if not sim_dir.exists() or not sim_dir.is_dir():
        raise HTTPException(status_code=404, detail="simulation not found")
    csv_path = sim_dir / "customers.csv"
    if not csv_path.exists():
        raise HTTPException(status_code=404, detail="customers.csv not found")

    results: List[Dict[str, Any]] = []
    try:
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
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"error reading CSV: {e}")

    return JSONResponse({"count": len(results), "rows": results})


@app.get("/api/health")
def health():
    return JSONResponse({"status": "ok", "outputs_dir": str(OUTPUTS_DIR), "available_simulations": list_simulation_dirs()})
