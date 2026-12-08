"""Live-bank API routes."""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import text

from aml_simulator.schema import DATASET_SCHEMA
from backend.guards import STATE_CHANGING
from live.config import load_live_config
from live.db import make_engine
from live.ingest import _parse_ts, validate_rows
from live.writer import Batch, write_batch

router = APIRouter()
MAX_INGEST_ROWS = 5000
_TX_COLS = DATASET_SCHEMA["transactions"]


@lru_cache(maxsize=1)
def _engine():
    return make_engine(load_live_config())


def bank_now() -> datetime:
    """Bank time from live.bank_control; real UTC-now (naive) if the table/row/DB is unavailable."""
    try:
        with _engine().connect() as c:
            t = c.execute(text("SELECT bank_time FROM live.bank_control")).scalar()
        if t:
            return t
    except Exception:  # noqa: BLE001 - no DB / no table / no row: fall back
        pass
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.post("/api/ingest/transactions", dependencies=STATE_CHANGING)
def ingest_transactions(body: dict[str, Any] = Body(...)):
    rows = body.get("transactions")
    if not isinstance(rows, list):
        raise HTTPException(status_code=422, detail='body must be {"transactions": [...]}')
    if len(rows) > MAX_INGEST_ROWS:
        raise HTTPException(status_code=413, detail=f"at most {MAX_INGEST_ROWS} transactions per request")
    cfg = load_live_config()
    valid, errors = validate_rows(rows, bank_now(), cfg.extra_currencies)
    if errors:
        return JSONResponse({"errors": errors, "accepted": 0}, status_code=422)
    txs = [{**{c: r.get(c) for c in _TX_COLS}, "timestamp": _parse_ts(r["timestamp"]),
            "status": r.get("status") or "COMPLETED"} for r in valid]
    res = write_batch(_engine(), Batch(transactions=txs), source="ingest_api")
    return {"accepted": res.inserted, "duplicates": res.duplicates}
