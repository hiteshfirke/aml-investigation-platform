"""Live-bank API routes."""
from __future__ import annotations

import hmac
import logging
import os
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Body, Depends, Header, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import text

from aml_simulator.schema import DATASET_SCHEMA
from backend.guards import STATE_CHANGING
from live.config import load_live_config
from live.db import make_engine
from live.ingest import _parse_ts, validate_rows
from live.writer import Batch, write_batch

router = APIRouter()
log = logging.getLogger(__name__)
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
    except Exception as exc:  # noqa: BLE001 - no DB / no table / no row: fall back
        log.warning("bank_time unavailable (%s); using real UTC now", type(exc).__name__)
    return datetime.now(timezone.utc).replace(tzinfo=None)


def require_ingest_key(x_ingest_key: str | None = Header(default=None)) -> None:
    """Fail closed: no configured key -> 503; missing/wrong key -> 401. The key is never logged."""
    expected = os.getenv("AML_INGEST_KEY", "")
    if not expected:
        raise HTTPException(status_code=503, detail="ingest disabled: AML_INGEST_KEY not set")
    if not hmac.compare_digest((x_ingest_key or "").encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="invalid or missing X-Ingest-Key")


@router.post("/api/ingest/transactions", dependencies=[*STATE_CHANGING, Depends(require_ingest_key)])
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
