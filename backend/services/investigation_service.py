"""Investigation cases for the dashboard: one per live alert, rebuilt from live.* the way the investigator sees it."""
from __future__ import annotations

import json
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Engine, text

from backend.services._live import MAX_ROWS, rows, window_start
from live.config import load_live_config
from live.worker import alert_case

MAX_CASES = MAX_ROWS

TYPOLOGY_LABELS = {
    "money_mule": "Money mule ring",
    "structuring": "Structuring",
    "layering": "Layering",
    "circular_transfer": "Circular transfer",
    "funnel_account": "Funnel account",
    "shell_company": "Shell company pass-through",
    "dormant_account_activation": "Dormant account reactivation",
    "cross_border_chain": "Cross-border chain",
    "rapid_fan_out": "Rapid fan-out",
}

ROLE_LABELS = {
    "ORIGIN": "Origin (funds entered here)",
    "INTERMEDIARY": "Intermediary (received and passed on)",
    "COLLECTOR": "Collector (received from 3+ accounts)",
    "DISTRIBUTOR": "Distributor (split funds to 3+ accounts)",
    "EXIT": "Exit (funds stopped here)",
}


LIVE = "live"  # value of the legacy `simulation_id` key: every case now comes from the live bank


def list_cases(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    """One case per alert seen in the window (case_id = alert_id), ordered by money at risk.

    Amounts are the account's own flows in the window (entered = received, at risk = received minus sent);
    the full trail with roles is built per case by get_case."""
    with engine.connect() as c:
        cases = rows(c, """
            SELECT a.alert_id AS case_id, a.probability, a.first_seen_bank, a.last_seen_bank,
                   coalesce(s.result_data -> 'typologies' ->> 0, 'unclassified') AS typology,
                   coalesce(f.amount_in, 0) AS amount_entered,
                   greatest(coalesce(f.amount_in, 0) - coalesce(f.amount_out, 0), 0) AS amount_at_risk,
                   coalesce(f.counterparties, 0) + 1 AS account_count, coalesce(f.transfers, 0) AS transfer_count
            FROM live.alerts a
            LEFT JOIN live.agent_scores s ON s.entity_id = a.account_id AND s.agent_name = 'decision'
            LEFT JOIN LATERAL (
                SELECT sum(amount) FILTER (WHERE receiver_account_id = a.account_id) AS amount_in,
                       sum(amount) FILTER (WHERE sender_account_id = a.account_id) AS amount_out,
                       count(DISTINCT CASE WHEN sender_account_id = a.account_id THEN receiver_account_id
                                           ELSE sender_account_id END) AS counterparties,
                       count(*) AS transfers
                FROM live.transactions
                WHERE timestamp >= :since AND (sender_account_id = a.account_id OR receiver_account_id = a.account_id)
            ) f ON true
            WHERE a.last_seen_bank >= :since
            ORDER BY amount_at_risk DESC, a.probability DESC, a.alert_id LIMIT :n""",
                     since=window_start(c, window), n=MAX_CASES)
    return {
        "simulation_id": LIVE,
        "total_amount_at_risk": round(sum(float(x["amount_at_risk"]) for x in cases), 2),
        "cases": [
            {
                "case_id": x["case_id"],
                "typology": x["typology"],
                "typology_label": TYPOLOGY_LABELS.get(x["typology"], x["typology"].replace("_", " ").capitalize()),
                "risk_score": round(100 * float(x["probability"] or 0)),
                "amount_entered": round(float(x["amount_entered"]), 2),
                "amount_at_risk": round(float(x["amount_at_risk"]), 2),
                "account_count": x["account_count"],
                "transfer_count": x["transfer_count"],
                "start_time": x["first_seen_bank"].isoformat() if x["first_seen_bank"] else None,
                "end_time": x["last_seen_bank"].isoformat() if x["last_seen_bank"] else None,
            }
            for x in cases
        ],
    }


def get_case(engine: Engine, case_id: str) -> dict[str, Any]:
    """The alert's case as the investigator sees it (worker.alert_case), with every key the detail view reads."""
    with engine.connect() as c:
        alerts = rows(c, "SELECT * FROM live.alerts WHERE alert_id = :a", a=case_id)
        if not alerts:
            raise FileNotFoundError("case not found")
        alert = alerts[0]
        case = alert_case(c, alert, load_live_config().window_bank_hours)
    defaults = {
        "signals": list(alert["agents"] or []), "amount_entered": 0.0, "amount_at_risk": 0.0, "origins": {},
        "holders": [], "companies": [], "shared_devices": {},
        "start_time": alert["first_seen_bank"].isoformat(), "end_time": alert["last_seen_bank"].isoformat(),
    }
    return {**defaults, **case, "simulation_id": LIVE,
            "typology_label": TYPOLOGY_LABELS.get(case["typology"], case["typology_label"])}


def get_narrative(engine: Engine, case_id: str) -> dict[str, Any]:
    """The latest narrative in live.investigations (written by the investigator or generate_narrative)."""
    with engine.connect() as c:
        found = rows(c, "SELECT narrative FROM live.investigations WHERE alert_id = :a AND narrative IS NOT NULL "
                        "ORDER BY updated_at DESC LIMIT 1", a=case_id)
    if not found:
        raise FileNotFoundError("narrative not generated for this case yet")
    return {**found[0]["narrative"], "case_id": case_id}


class GenerationInProgress(RuntimeError):
    """A narrative for this case is already being generated."""


_generation_locks: dict[str, threading.Lock] = defaultdict(threading.Lock)
_locks_guard = threading.Lock()


def generate_narrative(engine: Engine, case_id: str) -> dict[str, Any]:
    """Generate and store a narrative; one generation per case at a time (each one runs a model)."""
    from backend.agents import llm_investigator

    case = get_case(engine, case_id)
    with _locks_guard:
        lock = _generation_locks[case_id]
    if not lock.acquire(blocking=False):
        raise GenerationInProgress("a narrative for this case is already being generated")
    try:
        narrative = {**llm_investigator.generate(case), "case_id": case_id}
        with engine.begin() as c:  # same row the live investigator writes
            c.execute(text(
                "INSERT INTO live.investigations (investigation_id, alert_id, status, narrative) "
                "VALUES (:i, :a, 'done', CAST(:n AS JSONB)) ON CONFLICT (investigation_id) DO UPDATE SET "
                "status = EXCLUDED.status, narrative = EXCLUDED.narrative, updated_at = now()"),
                {"i": f"INV_{case_id}", "a": case_id, "n": json.dumps(narrative, default=str)})
        return narrative
    finally:
        lock.release()


def _money(value: float) -> str:
    return f"INR {value:,.2f}"


def _grounds(case: dict[str, Any]) -> str:
    start, end = case["start_time"].replace("T", " "), case["end_time"].replace("T", " ")
    origins = ", ".join(f"{a} ({_money(v)})" for a, v in sorted(case["origins"].items(), key=lambda kv: -kv[1]))
    holders = ", ".join(f"{a} ({_money(case['holdings'][a])})" for a in case["holders"]) or "no single account"
    return (
        f"Between {start} and {end}, {len(case['trail'])} transfers moved funds through "
        f"{len(case['roles'])} accounts in a pattern consistent with {TYPOLOGY_LABELS.get(case['typology'], case['typology']).lower()}. "
        f"A total of {_money(case['amount_entered'])} entered the scheme from {origins}. "
        f"At the end of the observed period, {_money(case['amount_at_risk'])} sat in accounts other than where it "
        f"entered; the main holders were {holders}. "
        f"Detection signals: {', '.join(s.replace('_', ' ') for s in case['signals'])}."
    )


def str_draft(engine: Engine, case_id: str) -> str:
    """Markdown draft of a suspicious transaction report for one case.

    The sections follow the content an STR to FIU-IND asks for (grounds of
    suspicion, accounts, transactions, linked entities, action taken). It is a
    working draft for a reviewer, not the official FINnet filing format.
    """
    case = get_case(engine, case_id)
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    try:
        narrative = get_narrative(engine, case_id)
    except FileNotFoundError:
        narrative = None
    if narrative and narrative.get("source") == "llm" and narrative.get("verification", {}).get("grounded"):
        grounds = [
            narrative["summary"],
            "",
            narrative["narrative"],
            "",
            f"_Drafted by the LLM Investigator ({narrative.get('model')}) and checked against the case data: "
            f"{narrative['verification']['ids_checked']} ids verified"
            + (f"; amounts not found in the data, to check: {', '.join(narrative['verification']['unmatched_amounts'])}"
               if narrative["verification"]["unmatched_amounts"] else "; all stated amounts match the data")
            + "._",
        ]
    else:
        grounds = [_grounds(case)]
    lines = [
        f"# Suspicious Transaction Report: DRAFT for review ({case['case_id']})",
        "",
        "> Generated automatically from the live bank's data. Sections follow the content "
        "an STR to FIU-IND requires; verify against the current FINnet reporting format before filing. "
        "Must be reviewed and approved by the Principal Officer.",
        "",
        "## 1. Report details",
        "",
        f"- Draft generated: {generated}",
        f"- Case reference: {case['case_id']} (alert)",
        f"- Suspected typology: {case['typology_label']}",
        f"- Risk score: {case['risk_score']} / 100",
        f"- Period of activity: {case['start_time'].replace('T', ' ')} to {case['end_time'].replace('T', ' ')}",
        f"- Amount involved: {_money(case['amount_entered'])}; amount still at risk: {_money(case['amount_at_risk'])}",
        "",
        "## 2. Grounds of suspicion",
        "",
        *grounds,
        "",
        "## 3. Accounts involved",
        "",
        "| Account | Role in scheme | Received | Sent | Held at end |",
        "|---|---|---:|---:|---:|",
        *[
            f"| {a['account_id']} | {ROLE_LABELS.get(a['role'], a['role'])} | {_money(a['amount_in'])} | "
            f"{_money(a['amount_out'])} | {_money(a['amount_held'])} |"
            for a in case["accounts"]
        ],
        "",
        "## 4. Transactions",
        "",
        "| # | Transaction | Date and time | From | To | Amount | Route |",
        "|---:|---|---|---|---|---:|---|",
        *[
            f"| {i} | {s['transaction_id']} | {s['timestamp'].replace('T', ' ')} | {s['sender']} | {s['receiver']} | "
            f"{_money(s['amount'])} | {s['sender_country'] or '?'} to {s['receiver_country'] or '?'} |"
            for i, s in enumerate(case["trail"], start=1)
        ],
        "",
        "## 5. Linked entities",
        "",
        f"- Companies referenced in the transfers: {', '.join(case['companies']) or 'none'}",
        "- Devices used by more than one account in the scheme: "
        + ("; ".join(f"{d} ({', '.join(users)})" for d, users in case["shared_devices"].items()) or "none"),
        "",
        "## 6. Action taken (to be completed by the investigator)",
        "",
        "- [ ] Customer due diligence and KYC records reviewed",
        "- [ ] Account statements and supporting documents obtained",
        "- [ ] Customer contacted / explanation sought (where appropriate)",
        "- [ ] Decision on account restrictions recorded",
        "- [ ] Report approved by the Principal Officer",
        "",
    ]
    return "\n".join(lines)
