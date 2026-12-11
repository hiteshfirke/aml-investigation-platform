"""Agent findings for the dashboard, read from the live worker's scores (live.agent_scores).

The worker keeps the latest score per (entity, agent); a finding's id is "<agent>:<entity_id>".
Batch runs over simulations are gone: the live worker is the only thing that runs the agents.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import Engine

from backend.services._live import rows, window_start

EVIDENCE_ROWS = 25
_FINDING = ("SELECT agent_name || ':' || entity_id AS result_id, 'live' AS run_id, entity_id, agent_name, "
            "CASE agent_name WHEN 'transaction' THEN 'TRANSACTION' WHEN 'osint' THEN 'COUNTERPARTY' ELSE 'ACCOUNT' END "
            "AS entity_type, score, result_data, bank_time AS created_at FROM live.agent_scores")


def get_agent_results(engine: Engine, window: timedelta | None, agent_name: str | None = None,
                      limit: int = 100, sort: str = "recent") -> dict[str, Any]:
    order = "score DESC, bank_time DESC, entity_id" if sort == "score" else "bank_time DESC, score DESC, entity_id"
    with engine.connect() as c:
        found = rows(c, _FINDING + " WHERE bank_time >= :since AND (CAST(:agent AS text) IS NULL OR agent_name = :agent) "
                                   f"ORDER BY {order} LIMIT :n",
                     since=window_start(c, window), agent=agent_name, n=max(1, min(limit, 1000)))
    return {"count": len(found), "results": found}


def get_agent_runs(engine: Engine, window: timedelta | None) -> list[dict[str, Any]]:
    """The live worker is one continuous run: a single entry summarising the window's findings."""
    with engine.connect() as c:
        run = rows(c, "SELECT 'live' AS run_id, max(bank_time) AS created_at, count(*) AS finding_count "
                      "FROM live.agent_scores WHERE bank_time >= :since HAVING count(*) > 0", since=window_start(c, window))
    return run


def get_investigation(engine: Engine, window: timedelta | None, result_id: str) -> dict[str, Any]:
    """A finding with the live evidence behind it (transactions, logins, counterparties) from the window."""
    agent_name, _, entity_id = result_id.partition(":")
    with engine.connect() as c:
        found = rows(c, _FINDING + " WHERE agent_name = :a AND entity_id = :e", a=agent_name, e=entity_id)
        if not entity_id or not found:
            raise FileNotFoundError("agent finding not found")
        finding = found[0]
        since = window_start(c, window)
        evidence: dict[str, Any] = {"transactions": [], "logins": [], "graph_neighbors": []}
        if agent_name == "transaction":
            evidence["transactions"] = rows(c, "SELECT * FROM live.transactions WHERE transaction_id = :e LIMIT 1", e=entity_id)
        elif agent_name == "osint":
            evidence["osint"] = (rows(c, "SELECT * FROM live.companies WHERE company_id = :e", e=entity_id)
                                 + rows(c, "SELECT * FROM live.beneficiaries WHERE beneficiary_id = :e", e=entity_id))
        elif agent_name == "scenario" and (finding["result_data"] or {}).get("transaction_ids"):
            evidence["transactions"] = rows(
                c, "SELECT * FROM live.transactions WHERE transaction_id = ANY(:ids) ORDER BY timestamp LIMIT :n",
                ids=list(finding["result_data"]["transaction_ids"]), n=EVIDENCE_ROWS)
        else:  # account-level agents
            evidence["transactions"] = rows(
                c, "SELECT * FROM live.transactions WHERE timestamp >= :since "
                   "AND (sender_account_id = :e OR receiver_account_id = :e) ORDER BY timestamp DESC LIMIT :n",
                since=since, e=entity_id, n=EVIDENCE_ROWS)
            evidence["logins"] = rows(
                c, "SELECT * FROM live.login_events WHERE timestamp >= :since AND account_id = :e "
                   "ORDER BY timestamp DESC LIMIT :n", since=since, e=entity_id, n=EVIDENCE_ROWS)
            evidence["graph_neighbors"] = rows(c, """
                SELECT 'TRANSFER' AS relationship, 'Account' AS entity_type,
                       CASE WHEN sender_account_id = :e THEN receiver_account_id ELSE sender_account_id END AS entity_id,
                       count(*) AS transfers
                FROM live.transactions WHERE timestamp >= :since AND (sender_account_id = :e OR receiver_account_id = :e)
                  AND sender_account_id IS NOT NULL AND receiver_account_id IS NOT NULL
                GROUP BY 3 ORDER BY 4 DESC, 3 LIMIT 50""", since=since, e=entity_id)
    return {"finding": finding, "evidence": evidence}
