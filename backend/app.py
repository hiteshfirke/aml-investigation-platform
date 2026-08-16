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


from backend.services import report_service, transaction_service, population_service


@app.get("/api/simulations")
def get_simulations():
    sims = report_service.list_simulations()
    return JSONResponse({"simulations": sims})


@app.get("/api/simulations/{sim_id}/report")
def get_simulation_report(sim_id: str):
    try:
        data = report_service.get_simulation_report(sim_id)
        return JSONResponse(data)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/simulations/{sim_id}/transactions")
def get_transactions(sim_id: str, limit: int = Query(100, ge=1, le=5000), offset: int = Query(0, ge=0)):
    try:
        data = transaction_service.get_transactions(sim_id, limit=limit, offset=offset)
        return JSONResponse(data)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/simulations/{sim_id}/transactions/stream")
def stream_transactions_head(sim_id: str, rows: int = Query(100, ge=1, le=10000)):
    try:
        data = transaction_service.stream_transactions_head(sim_id, rows=rows)
        return JSONResponse(data)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/simulations/{sim_id}/customers")
def get_customers(sim_id: str, limit: int = Query(200, ge=1, le=2000), offset: int = Query(0, ge=0)):
    try:
        data = population_service.get_customers(sim_id, limit=limit, offset=offset)
        return JSONResponse(data)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/health")
def health():
    # Lightweight health that uses the service layer
    sims = report_service.list_simulations()
    return JSONResponse({"status": "ok", "outputs_dir": str(OUTPUTS_DIR), "available_simulations": sims})
