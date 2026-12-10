"""Analyst cases in live.cases: at most one per alert, created from the alert queue and worked by hand."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Engine, text

from backend.services._live import MAX_ROWS, rows, window_start

VALID_STATUSES = {"OPEN", "INVESTIGATING", "ESCALATED", "CLOSED"}
VALID_DISPOSITIONS = {"SUSPICIOUS", "NOT_SUSPICIOUS", "INSUFFICIENT_EVIDENCE", "NONE"}
VALID_PRIORITIES = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}


def list_cases(engine: Engine, window: timedelta | None, status: str | None = None) -> list[dict[str, Any]]:
    """Cases whose alert was seen in the window, most recently updated first."""
    if status and status not in VALID_STATUSES:
        raise ValueError("invalid case status")
    with engine.connect() as c:
        return rows(c, "SELECT k.* FROM live.cases k JOIN live.alerts a USING (alert_id) "
                       "WHERE a.last_seen_bank >= :since AND (CAST(:status AS text) IS NULL OR k.status = :status) "
                       "ORDER BY k.updated_at DESC, k.case_id LIMIT :n",
                    since=window_start(c, window), status=status, n=MAX_ROWS)


def _check_text(values: dict[str, Any]) -> None:
    """notes and assignee are free text: a string or null (anything else would reach the driver)."""
    for key in ("notes", "assignee"):
        if key in values and values[key] is not None and not isinstance(values[key], str):
            raise TypeError(f"{key} must be a string or null")


def create_case(engine: Engine, alert_id: str, priority: str = "MEDIUM", assignee: str | None = None,
                notes: str = "") -> dict[str, Any]:
    """Open a case for an alert, or return the one already open for it. Unknown alert: FileNotFoundError."""
    _check_text({"notes": notes, "assignee": assignee})
    if not isinstance(priority, str) or priority not in VALID_PRIORITIES:
        raise ValueError("invalid case priority")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with engine.begin() as c:
        if not c.execute(text("SELECT 1 FROM live.alerts WHERE alert_id = :a"), {"a": alert_id}).first():
            raise FileNotFoundError(f"alert {alert_id} does not exist")
        c.execute(text(
            "INSERT INTO live.cases (case_id, alert_id, status, priority, assignee, disposition, notes, created_at, "
            "updated_at) VALUES (:case_id, :alert_id, 'OPEN', :priority, :assignee, 'NONE', :notes, :now, :now) "
            "ON CONFLICT (alert_id) DO NOTHING"),
            {"case_id": f"CASE_{uuid.uuid4().hex[:12]}", "alert_id": alert_id, "priority": priority,
             "assignee": assignee, "notes": notes or "", "now": now})
        case = rows(c, "SELECT * FROM live.cases WHERE alert_id = :a", a=alert_id)[0]
        c.execute(text("UPDATE live.alerts SET case_id = :k WHERE alert_id = :a"), {"k": case["case_id"], "a": alert_id})
        return case


def update_case(engine: Engine, case_id: str, changes: dict[str, Any]) -> dict[str, Any]:
    allowed = {"status", "priority", "assignee", "disposition", "notes"}
    updates = {key: value for key, value in changes.items() if key in allowed and value is not None}
    _check_text(updates)
    for key in ("status", "disposition", "priority"):
        if key in updates and not isinstance(updates[key], str):
            raise TypeError(f"{key} must be a string")
    if not updates:
        raise ValueError("no case fields supplied")
    if "status" in updates and updates["status"] not in VALID_STATUSES:
        raise ValueError("invalid case status")
    if "disposition" in updates and updates["disposition"] not in VALID_DISPOSITIONS:
        raise ValueError("invalid case disposition")
    if "priority" in updates and updates["priority"] not in VALID_PRIORITIES:
        raise ValueError("invalid case priority")
    updates["updated_at"] = datetime.now(timezone.utc).replace(tzinfo=None)
    with engine.begin() as c:
        found = rows(c, "UPDATE live.cases SET " + ", ".join(f"{key} = :{key}" for key in updates)
                     + " WHERE case_id = :case_id RETURNING *", **updates, case_id=case_id)
        if found and updates.get("status") == "CLOSED":  # one-way: a later HIGH on the account opens a new alert
            c.execute(text("UPDATE live.alerts SET status = 'closed' WHERE alert_id = :a"), {"a": found[0]["alert_id"]})
    if not found:
        raise FileNotFoundError("case not found")
    return found[0]
