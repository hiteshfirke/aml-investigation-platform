"""Live-bank API routes."""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, StreamingResponse
import psycopg
from pydantic import BaseModel, ConfigDict, StrictBool, field_validator
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from aml_simulator.schema import DATASET_SCHEMA
from backend.guards import STATE_CHANGING
from live.config import load_live_config
from backend.services._live import EPOCH, parse_window, since_bank
from live.db import ensure_partition_days, free_disk_gb, make_engine
from live.ingest import _parse_ts, validate_rows
from live.profiles import load_profiles
from live.realism import realism_report
from live.scorecard import scorecard
from live.writer import Batch, write_batch

router = APIRouter()
log = logging.getLogger(__name__)
MAX_INGEST_ROWS = 5000
_TX_COLS = DATASET_SCHEMA["transactions"]


@lru_cache(maxsize=1)
def _engine():
    cfg = load_live_config()
    return make_engine(cfg, statement_timeout_s=cfg.api_statement_timeout_s)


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
    if free_disk_gb() < cfg.min_free_disk_gb:  # the bank pauses on the same check
        raise HTTPException(status_code=503, detail="ingest paused: low disk space on the bank host",
                            headers={"Retry-After": "60"})
    valid, errors = validate_rows(rows, bank_now(), cfg.extra_currencies, cfg.retention_bank_days)
    if errors:
        return JSONResponse({"errors": errors, "accepted": 0}, status_code=422)
    txs = [{**{c: r.get(c) for c in _TX_COLS}, "timestamp": _parse_ts(r["timestamp"]),
            "status": r.get("status") or "COMPLETED"} for r in valid]
    try:
        ensure_partition_days(_engine(), {t["timestamp"].date() for t in txs})  # bounded by validate_rows
        res = write_batch(_engine(), Batch(transactions=txs), source="ingest_api")
    except (SQLAlchemyError, psycopg.Error):
        log.exception("ingest write failed")  # details stay in the server log
        raise HTTPException(status_code=503, detail="database unavailable; retry later",
                            headers={"Retry-After": "5"}) from None
    return {"accepted": res.inserted, "duplicates": res.duplicates}


# --- read + control API ---------------------------------------------------------------------------------------
_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def _check_id(value: str) -> str:
    if not _ID.match(value):
        raise HTTPException(status_code=422, detail="invalid id")
    return value


def _window(value: str):
    try:
        return parse_window(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _rows(conn, sql: str, **params) -> list[dict]:
    return [dict(r) for r in conn.execute(text(sql), params).mappings()]


def _control(conn) -> dict:
    r = conn.execute(text("SELECT running, level, compression, bank_time, status FROM live.bank_control WHERE id = 1")).mappings().one()
    return jsonable_encoder(dict(r))


class ControlUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    running: StrictBool | None = None
    level: str | None = None
    compression: float | None = None

    @field_validator("level")
    @classmethod
    def _level(cls, v):
        if v is not None and v not in load_live_config().levels:
            raise ValueError(f"level must be one of {list(load_live_config().levels)}")
        return v

    @field_validator("compression", mode="before")
    @classmethod
    def _compression(cls, v):
        if v is None:
            return v
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 1 <= v <= 60:
            raise ValueError("compression must be a number from 1 to 60")
        return v


@router.get("/api/live/control")
def get_control():
    with _engine().connect() as c:
        return _control(c)


@router.put("/api/live/control", dependencies=STATE_CHANGING)
def put_control(body: ControlUpdate):
    changes = body.model_dump(exclude_none=True)
    with _engine().begin() as c:
        if changes:
            c.execute(text("UPDATE live.bank_control SET " + ", ".join(f"{k} = :{k}" for k in changes)), changes)
        return _control(c)


@router.get("/api/live/alerts")
def list_alerts(status: str = "open", limit: int = 100):
    limit = max(1, min(limit, 500))
    with _engine().connect() as c:
        return jsonable_encoder(_rows(
            c, "SELECT alert_id, account_id, risk_level, probability, agents, first_seen_bank, last_seen_bank, status, "
               "case_id FROM live.alerts WHERE status = :s ORDER BY last_seen_bank DESC, alert_id LIMIT :n", s=status, n=limit))


@router.get("/api/live/alerts/{alert_id}")
def get_alert(alert_id: str):
    _check_id(alert_id)
    with _engine().connect() as c:
        alerts = _rows(c, "SELECT * FROM live.alerts WHERE alert_id = :a", a=alert_id)
        if not alerts:
            raise HTTPException(status_code=404, detail="alert not found")
        alert = alerts[0]
        scores = _rows(c, "SELECT agent_name, score, result_data, bank_time FROM live.agent_scores "
                          "WHERE entity_id = :e ORDER BY agent_name", e=alert["account_id"])
        inv = _rows(c, "SELECT investigation_id, status, narrative, created_at, updated_at FROM live.investigations "
                       "WHERE alert_id = :a ORDER BY updated_at DESC LIMIT 1", a=alert_id)
    return jsonable_encoder({**alert, "scores": scores, "investigation": inv[0] if inv else None})


@router.get("/api/live/scorecard")
def get_scorecard(window: str = "24h"):
    delta = _window(window)
    with _engine().connect() as c:
        return scorecard(c, since_bank(c, delta) or EPOCH)


@router.get("/api/live/realism")
def get_realism(window: str = "24h"):
    delta = _window(window)
    try:
        profiles = load_profiles()
    except FileNotFoundError:
        return {"overall": None, "metrics": {}, "rhythm_source": None, "note": "profiles not built"}
    with _engine().connect() as c:
        return realism_report(c, profiles, since_bank(c, delta) or EPOCH,
                              target_tx_per_account_day=load_live_config().tx_per_account_day)


def _require_reveal(reveal: bool) -> None:
    if not reveal:  # before any lookup: absence of the flag must not reveal whether an id exists
        raise HTTPException(status_code=403, detail="answer key hidden: pass reveal=true")


def _scheme_alerts(conn, scheme_ids: list[str]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for r in conn.execute(text(
            "SELECT DISTINCT l.scheme_id, a.alert_id FROM labels.account_labels l JOIN live.alerts a USING (account_id) "
            "WHERE l.scheme_id = ANY(:ids) ORDER BY 1, 2"), {"ids": scheme_ids}):
        out.setdefault(r[0], []).append(r[1])
    return out


@router.get("/api/live/schemes")
def list_schemes(reveal: bool = False, limit: int = 100):
    _require_reveal(reveal)
    with _engine().connect() as c:
        schemes = _rows(c, "SELECT * FROM labels.schemes ORDER BY start_bank DESC NULLS LAST, scheme_id LIMIT :n",
                        n=max(1, min(limit, 500)))
        alerts = _scheme_alerts(c, [s["scheme_id"] for s in schemes])
    return jsonable_encoder([{**s, "alert_ids": alerts.get(s["scheme_id"], [])} for s in schemes])


@router.get("/api/live/schemes/{scheme_id}")
def get_scheme(scheme_id: str, reveal: bool = False):
    _require_reveal(reveal)
    _check_id(scheme_id)
    with _engine().connect() as c:
        schemes = _rows(c, "SELECT * FROM labels.schemes WHERE scheme_id = :s", s=scheme_id)
        if not schemes:
            raise HTTPException(status_code=404, detail="scheme not found")
        steps = _rows(c, "SELECT * FROM labels.scheme_steps WHERE scheme_id = :s ORDER BY step_no", s=scheme_id)
        alerts = _scheme_alerts(c, [scheme_id])
    return jsonable_encoder({**schemes[0], "steps": steps, "alert_ids": alerts.get(scheme_id, [])})


# --- SSE stream (reads live.* only) ---------------------------------------------------------------------------
def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(jsonable_encoder(data))}\n\n"


def _tick_state(engine, cursor: dict) -> tuple[dict, list[dict]]:
    """One poll: the tick payload plus alerts opened since the previous poll. `cursor` carries state between polls."""
    with engine.connect() as c:
        ctl = c.execute(text("SELECT bank_time, status FROM live.bank_control WHERE id = 1")).mappings().one()
        lag = c.execute(text("SELECT lag_seconds FROM live.worker_state WHERE id = 1")).scalar()
        recent = _rows(c, "SELECT transaction_id, timestamp, sender_account_id, receiver_account_id, amount, currency, "
                          "channel, transaction_type, status, ingest_seq FROM live.transactions "
                          "ORDER BY ingest_seq DESC LIMIT 20")
        last_seq = cursor.get("seq")
        if last_seq is None:  # first poll: existing rows/alerts are history, not news
            n, v, alerts = 0, 0.0, []
            ids = [r[0] for r in c.execute(text("SELECT alert_id FROM live.alerts"))]
            cursor["seen"] = set(ids)
            cursor["alert_from"] = c.execute(text("SELECT max(first_seen_bank) FROM live.alerts")).scalar()
        else:
            n, v = c.execute(text("SELECT count(*), coalesce(sum(amount), 0) FROM live.transactions "
                                  "WHERE ingest_seq > :s AND ingest_seq <= :e"),
                                 {"s": last_seq, "e": recent[0]["ingest_seq"] if recent else last_seq}).one()
            alerts = [a for a in _rows(c, "SELECT alert_id, account_id, risk_level, probability, agents, first_seen_bank, "
                                          "status FROM live.alerts WHERE first_seen_bank >= coalesce(:f, :e) "
                                          "ORDER BY first_seen_bank, alert_id", f=cursor["alert_from"], e=EPOCH)
                      if a["alert_id"] not in cursor["seen"]]
    now = time.monotonic()
    elapsed = max(now - cursor.get("t", now), 1e-9)
    tps = n / elapsed if cursor.get("t") else 0.0
    cursor["t"] = now
    cursor["seq"] = recent[0]["ingest_seq"] if recent else (last_seq or 0)
    for a in alerts:
        cursor["seen"].add(a["alert_id"])
        cursor["alert_from"] = max(filter(None, [cursor.get("alert_from"), a["first_seen_bank"]]))
    status = ctl["status"] or {}
    tick = {"bank_time": ctl["bank_time"], "tps": round(tps, 1), "volume_inr": float(v),
            "recent": recent, "worker_lag_s": lag, "bank_status": status, "planner": status.get("planner")}
    return tick, alerts


async def stream_events(request: Request, engine, interval: float = 1.0):
    """Yield SSE chunks until the client disconnects; every DB read goes through the threadpool."""
    cursor: dict = {}
    while not await request.is_disconnected():
        tick, alerts = await run_in_threadpool(_tick_state, engine, cursor)
        yield _sse("tick", tick)
        for a in alerts:
            yield _sse("alert", a)
        await asyncio.sleep(interval)


@router.get("/api/live/stream")
async def stream(request: Request):
    return StreamingResponse(stream_events(request, _engine()), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
