"""Investigation cases for the dashboard: live alerts grouped into cases, rebuilt from live.* the way the investigator sees it."""
from __future__ import annotations

import json
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Engine, text

from backend.services._live import rows, window_start
from live.config import load_live_config
from live.worker import alert_case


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
# ponytail: one alert_case (a 72 h account query + build_cases) per representative alert on every list call;
# cap the alerts considered, and persist the investigator's case summary if this gets slow.
MAX_CASE_ALERTS = 500


def _complete(alert: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    """alert_case output with every key the case views read (an alert without transfers has a bare case)."""
    defaults = {
        "signals": list(alert["agents"] or []), "amount_entered": 0.0, "amount_at_risk": 0.0, "origins": {},
        "holders": [], "companies": [], "shared_devices": {},
        "start_time": alert["first_seen_bank"].isoformat(), "end_time": alert["last_seen_bank"].isoformat(),
    }
    return {**defaults, **case, "simulation_id": LIVE,
            "typology_label": TYPOLOGY_LABELS.get(case["typology"], case["typology_label"])}


def list_cases(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    """Cases for the alerts seen in the window, ordered by money at risk.

    Each case is exactly what get_case (and the investigator) builds for its alert. Alerts are grouped the way
    simulation cases were: the highest-probability alert's case claims every other alerted account that plays a
    role in it, so the accounts of one scheme are one case (its `alert_ids`), not one case per mule."""
    with engine.connect() as c:
        alerts = rows(c, "SELECT * FROM live.alerts WHERE last_seen_bank >= :since "
                         "ORDER BY probability DESC, last_seen_bank DESC, alert_id LIMIT :n",
                      since=window_start(c, window), n=MAX_CASE_ALERTS)
        hours = load_live_config().window_bank_hours
        alert_of = {a["account_id"]: a["alert_id"] for a in alerts}
        covered: set[str] = set()
        cases = []
        for alert in alerts:
            if alert["alert_id"] in covered:
                continue
            case = _complete(alert, alert_case(c, alert, hours))
            members = [alert["alert_id"]] + sorted(
                alert_of[acc] for acc in case["roles"] if acc in alert_of and alert_of[acc] not in covered
                and alert_of[acc] != alert["alert_id"])
            covered.update(members)
            cases.append({**_summary(case), "alert_ids": members})
    cases.sort(key=lambda x: (-x["amount_at_risk"], x["start_time"], x["case_id"]))
    return {
        "simulation_id": LIVE,
        "total_amount_at_risk": round(sum(x["amount_at_risk"] for x in cases), 2),
        "cases": cases,
    }


def _summary(case: dict[str, Any]) -> dict[str, Any]:
    return {
        "case_id": case["case_id"],
        "typology": case["typology"],
        "typology_label": case["typology_label"],
        "risk_score": case["risk_score"],
        "amount_entered": case["amount_entered"],
        "amount_at_risk": case["amount_at_risk"],
        "account_count": len(case["accounts"]),
        "transfer_count": len(case["trail"]),
        "start_time": case["start_time"],
        "end_time": case["end_time"],
    }


def get_case(engine: Engine, case_id: str) -> dict[str, Any]:
    """The alert's case as the investigator sees it (worker.alert_case), with every key the detail view reads."""
    with engine.connect() as c:
        alerts = rows(c, "SELECT * FROM live.alerts WHERE alert_id = :a", a=case_id)
        if not alerts:
            raise FileNotFoundError("case not found")
        return _complete(alerts[0], alert_case(c, alerts[0], load_live_config().window_bank_hours))


def get_narrative(engine: Engine, case_id: str, case: dict[str, Any] | None = None) -> dict[str, Any]:
    """The latest narrative in live.investigations, re-verified against the case as it is now.

    The trail moves with the bank, so a narrative written earlier can cite ids or amounts the case no longer
    has: `verification` is recomputed here and `stale` is true when the narrative is no longer grounded."""
    from backend.agents import llm_investigator

    with engine.connect() as c:
        found = rows(c, "SELECT narrative FROM live.investigations WHERE alert_id = :a AND narrative IS NOT NULL "
                        "ORDER BY updated_at DESC LIMIT 1", a=case_id)
    if not found:
        raise FileNotFoundError("narrative not generated for this case yet")
    narrative = found[0]["narrative"]
    check = llm_investigator.verify(narrative, case or get_case(engine, case_id))
    return {**narrative, "case_id": case_id, "verification": check, "stale": not check["grounded"]}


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
        narrative = get_narrative(engine, case_id, case)
    except FileNotFoundError:
        narrative = None
    if narrative and narrative.get("source") == "llm" and not narrative["stale"]:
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
        if narrative and narrative.get("source") == "llm":
            grounds += ["", "_A saved LLM narrative exists for this alert but no longer matches the current case "
                            "data (stale); it was not used. Regenerate it to include it._"]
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
