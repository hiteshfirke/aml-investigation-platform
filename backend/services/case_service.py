from __future__ import annotations

from datetime import datetime, timezone
import uuid
from typing import Any

import pandas as pd
from sqlalchemy import text

from backend.agents.runner import postgres_engine


VALID_STATUSES = {"OPEN", "INVESTIGATING", "ESCALATED", "CLOSED"}
VALID_DISPOSITIONS = {"SUSPICIOUS", "NOT_SUSPICIOUS", "INSUFFICIENT_EVIDENCE", "NONE"}


def _ensure_table(engine: Any) -> None:
    with engine.begin() as connection:
        connection.execute(text(
            """
            CREATE TABLE IF NOT EXISTS public.agent_cases (
                case_id VARCHAR(64) PRIMARY KEY,
                simulation_id VARCHAR(64) NOT NULL,
                result_id VARCHAR(64) NOT NULL,
                run_id VARCHAR(64),
                status VARCHAR(32) NOT NULL DEFAULT 'OPEN',
                priority VARCHAR(32) NOT NULL DEFAULT 'MEDIUM',
                assignee VARCHAR(128),
                disposition VARCHAR(64) NOT NULL DEFAULT 'NONE',
                notes TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMP NOT NULL,
                updated_at TIMESTAMP NOT NULL
            )
            """
        ))
        connection.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_cases_sim_result "
            "ON public.agent_cases (simulation_id, result_id)"
        ))


def _serialize(row: dict[str, Any]) -> dict[str, Any]:
    for key in ("created_at", "updated_at"):
        if hasattr(row.get(key), "isoformat"):
            row[key] = row[key].isoformat()
    return row


def list_cases(sim_id: str, status: str | None = None) -> list[dict[str, Any]]:
    engine = postgres_engine()
    try:
        _ensure_table(engine)
        query = "SELECT * FROM public.agent_cases WHERE simulation_id = :simulation_id"
        params: dict[str, Any] = {"simulation_id": sim_id}
        if status:
            if status not in VALID_STATUSES:
                raise ValueError("invalid case status")
            query += " AND status = :status"
            params["status"] = status
        query += " ORDER BY updated_at DESC"
        rows = pd.read_sql_query(text(query), engine, params=params).to_dict("records")
        return [_serialize(row) for row in rows]
    finally:
        engine.dispose()


def create_case(
    sim_id: str,
    result_id: str,
    run_id: str | None = None,
    priority: str = "MEDIUM",
    assignee: str | None = None,
    notes: str = "",
) -> dict[str, Any]:
    engine = postgres_engine()
    try:
        _ensure_table(engine)
        if priority not in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}:
            raise ValueError("invalid case priority")
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        case_id = f"CASE_{uuid.uuid4().hex[:12]}"
        with engine.begin() as connection:
            existing = connection.execute(text(
                "SELECT * FROM public.agent_cases "
                "WHERE simulation_id = :simulation_id AND result_id = :result_id"
            ), {"simulation_id": sim_id, "result_id": result_id}).mappings().first()
            if existing:
                return _serialize(dict(existing))
            finding = connection.execute(text(
                "SELECT 1 FROM public.agent_results "
                "WHERE simulation_id = :simulation_id AND result_id = :result_id"
            ), {"simulation_id": sim_id, "result_id": result_id}).first()
            if not finding:
                raise ValueError(f"finding {result_id} does not exist in simulation {sim_id}")
            connection.execute(text(
                "INSERT INTO public.agent_cases "
                "(case_id, simulation_id, result_id, run_id, status, priority, assignee, disposition, notes, created_at, updated_at) "
                "VALUES (:case_id, :simulation_id, :result_id, :run_id, 'OPEN', :priority, :assignee, 'NONE', :notes, :created_at, :updated_at)"
            ), {
                "case_id": case_id, "simulation_id": sim_id, "result_id": result_id,
                "run_id": run_id, "priority": priority, "assignee": assignee,
                "notes": notes, "created_at": now, "updated_at": now,
            })
            created = connection.execute(text(
                "SELECT * FROM public.agent_cases WHERE case_id = :case_id"
            ), {"case_id": case_id}).mappings().first()
            return _serialize(dict(created))
    finally:
        engine.dispose()


def update_case(case_id: str, sim_id: str, changes: dict[str, Any]) -> dict[str, Any]:
    allowed = {"status", "priority", "assignee", "disposition", "notes"}
    updates = {key: value for key, value in changes.items() if key in allowed and value is not None}
    if not updates:
        raise ValueError("no case fields supplied")
    if "status" in updates and updates["status"] not in VALID_STATUSES:
        raise ValueError("invalid case status")
    if "disposition" in updates and updates["disposition"] not in VALID_DISPOSITIONS:
        raise ValueError("invalid case disposition")
    if "priority" in updates and updates["priority"] not in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}:
        raise ValueError("invalid case priority")

    engine = postgres_engine()
    try:
        _ensure_table(engine)
        updates["updated_at"] = datetime.now(timezone.utc).replace(tzinfo=None)
        assignments = ", ".join(f"{key} = :{key}" for key in updates)
        with engine.begin() as connection:
            connection.execute(text(
                f"UPDATE public.agent_cases SET {assignments} "
                "WHERE case_id = :case_id AND simulation_id = :simulation_id"
            ), {**updates, "case_id": case_id, "simulation_id": sim_id})
            row = connection.execute(text(
                "SELECT * FROM public.agent_cases WHERE case_id = :case_id AND simulation_id = :simulation_id"
            ), {"case_id": case_id, "simulation_id": sim_id}).mappings().first()
            if not row:
                raise FileNotFoundError("case not found")
            return _serialize(dict(row))
    finally:
        engine.dispose()
