"""Live scorecard: each agent against the hidden answer key (`labels.*`), per account (spec 6.1).

An account is positive when one of its `labels.account_labels` rows overlaps the window (a scheme account
while its scheme ran, or a sanctions exposure). Only accounts seen in `source='generator'` traffic are
scored: `/api/ingest` rows carry no labels. Reads `labels.*`; agents and the worker never import this.
"""
from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy import Connection, text

AGENTS = ("transaction", "behavior", "anomaly", "graph", "similarity", "scenario", "osint", "decision")
# A stored score means the agent flagged the entity (agents only emit findings above their own cut-off);
# OSINT needs a sanctions-level score (an offshore-leaks match alone scores 40). Decision: level HIGH.
THRESHOLDS = {"osint": 80}


def _confusion(predicted: set[str], positives: set[str], accounts: int) -> dict:
    tp, fp, fn = len(predicted & positives), len(predicted - positives), len(positives - predicted)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": accounts - tp - fp - fn,
            "precision": round(precision, 3), "recall": round(recall, 3), "f1": round(f1, 3)}


def _predictions(conn: Connection, since: datetime) -> dict[str, set[str]]:
    by_agent: dict[str, set[str]] = {a: set() for a in AGENTS}
    tx_ids, counterparties = [], set()
    for entity, agent, score, data in conn.execute(text(
            "SELECT entity_id, agent_name, score, result_data FROM live.agent_scores WHERE bank_time >= :s"),
            {"s": since}):
        data = json.loads(data) if isinstance(data, str) else (data or {})
        if agent == "decision":
            if data.get("risk_level") == "HIGH":
                by_agent["decision"].add(entity)
        elif (score or 0) < THRESHOLDS.get(agent, 0):
            continue
        elif agent == "transaction":
            tx_ids.append(entity)
        elif agent == "osint":
            counterparties.add(entity)
        elif agent == "scenario":
            by_agent["scenario"].update(data.get("accounts") or [entity])
        else:
            by_agent.setdefault(agent, set()).add(entity)
    for s, r in conn.execute(text("SELECT sender_account_id, receiver_account_id FROM live.transactions "
                                  "WHERE transaction_id = ANY(:ids)"), {"ids": tx_ids}):
        by_agent["transaction"].update(a for a in (s, r) if a)
    by_agent["osint"].update(r[0] for r in conn.execute(text(
        "SELECT DISTINCT sender_account_id FROM live.transactions WHERE timestamp >= :s "
        "AND (beneficiary_id = ANY(:e) OR company_id = ANY(:e))"), {"s": since, "e": list(counterparties)}))
    by_agent["decision"].update(r[0] for r in conn.execute(text(  # alerts = High at some cycle in the window
        "SELECT account_id FROM live.alerts WHERE last_seen_bank >= :s"), {"s": since}))
    return by_agent


def generator_accounts(conn: Connection, since: datetime, until: datetime | None = None) -> set[str]:
    """Accounts that sent or received generator traffic in [since, until)."""
    cut = "" if until is None else " AND timestamp < :u"
    return {a for (a,) in conn.execute(text(
        f"SELECT sender_account_id FROM live.transactions WHERE source = 'generator' AND timestamp >= :s{cut} UNION "
        f"SELECT receiver_account_id FROM live.transactions WHERE source = 'generator' AND timestamp >= :s{cut}"),
        {"s": since, "u": until}) if a}


def labelled_accounts(conn: Connection, since: datetime, until: datetime | None = None) -> list[tuple[str, str | None]]:
    """(account, scheme id) for label rows overlapping [since, until): a scheme account from the scheme's start
    to its end, a sanctions exposure at the exposing transfer."""
    cut = "" if until is None else " AND l.from_bank < :u"
    return [tuple(r) for r in conn.execute(text(
        "SELECT l.account_id, l.scheme_id FROM labels.account_labels l LEFT JOIN labels.schemes s USING (scheme_id) "
        f"WHERE coalesce(l.to_bank, s.end_bank, l.from_bank) >= :s{cut}"), {"s": since, "u": until})]


def scorecard(conn: Connection, since_bank: datetime) -> dict:
    accounts = generator_accounts(conn, since_bank)
    positives, scheme_accounts = set(), {}
    for account, scheme in labelled_accounts(conn, since_bank):
        if account in accounts:
            positives.add(account)
        if scheme:
            scheme_accounts.setdefault(scheme, set()).add(account)
    predicted = {a: p & accounts for a, p in _predictions(conn, since_bank).items()}
    planned = [s for (s,) in conn.execute(text("SELECT scheme_id FROM labels.schemes WHERE end_bank >= :s"),
                                          {"s": since_bank})]
    caught = sum(bool(scheme_accounts.get(s, set()) & predicted["decision"]) for s in planned)
    return {"agents": {a: _confusion(p, positives, len(accounts)) for a, p in predicted.items()},
            "positives": len(positives), "accounts": len(accounts),
            "schemes": {"planned": len(planned), "caught": caught}}
