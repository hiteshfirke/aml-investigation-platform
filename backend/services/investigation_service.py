"""Investigation cases for the dashboard, built from a simulation's observable CSVs."""
from __future__ import annotations

import hashlib
import json
import threading
from collections import defaultdict
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from backend.agents.investigation import build_cases
from backend.services._utils import get_simulation_dir, read_csv_rows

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


@lru_cache(maxsize=8)
def _cases(sim_id: str) -> tuple[dict[str, Any], ...]:
    # Simulation outputs are written once and never modified, so caching by id is safe.
    get_simulation_dir(sim_id)
    cases = build_cases(read_csv_rows(sim_id, "transactions.csv"), read_csv_rows(sim_id, "accounts.csv"))
    return tuple(case.to_dict() for case in cases)


def _flows(case: dict[str, Any]) -> dict[str, dict[str, float]]:
    flows: dict[str, dict[str, float]] = defaultdict(lambda: {"in": 0.0, "out": 0.0})
    for step in case["trail"]:
        flows[step["sender"]]["out"] += step["amount"]
        flows[step["receiver"]]["in"] += step["amount"]
    return flows


def list_cases(sim_id: str) -> dict[str, Any]:
    cases = _cases(sim_id)
    return {
        "simulation_id": sim_id,
        "total_amount_at_risk": round(sum(c["amount_at_risk"] for c in cases), 2),
        "cases": [
            {
                "case_id": c["case_id"],
                "typology": c["typology"],
                "typology_label": TYPOLOGY_LABELS.get(c["typology"], c["typology"]),
                "risk_score": c["risk_score"],
                "amount_entered": c["amount_entered"],
                "amount_at_risk": c["amount_at_risk"],
                "account_count": len(c["roles"]),
                "transfer_count": len(c["trail"]),
                "start_time": c["start_time"],
                "end_time": c["end_time"],
            }
            for c in cases
        ],
    }


def get_case(sim_id: str, case_id: str) -> dict[str, Any]:
    for case in _cases(sim_id):
        if case["case_id"] == case_id:
            flows = _flows(case)
            return {
                **case,
                "simulation_id": sim_id,
                "typology_label": TYPOLOGY_LABELS.get(case["typology"], case["typology"]),
                "accounts": [
                    {
                        "account_id": account,
                        "role": role,
                        "amount_in": round(flows[account]["in"], 2),
                        "amount_out": round(flows[account]["out"], 2),
                        "amount_held": case["holdings"].get(account, 0.0),
                    }
                    for account, role in case["roles"].items()
                ],
            }
    raise FileNotFoundError("case not found")


def _fingerprint(case: dict[str, Any]) -> str:
    """Identifies a case by its transactions, so a saved narrative is never shown for a different case."""
    return hashlib.sha256(",".join(sorted(s["transaction_id"] for s in case["trail"])).encode()).hexdigest()[:16]


def _narrative_path(sim_id: str, case_id: str):
    # case_id has already been matched against this simulation's cases by get_case().
    return get_simulation_dir(sim_id) / "investigations" / f"{case_id}.narrative.json"


def get_narrative(sim_id: str, case_id: str) -> dict[str, Any]:
    case = get_case(sim_id, case_id)
    path = _narrative_path(sim_id, case_id)
    if path.exists():
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved.get("case_fingerprint") == _fingerprint(case):
            return saved
    raise FileNotFoundError("narrative not generated for this case yet")


class GenerationInProgress(RuntimeError):
    """A narrative for this case is already being generated."""


_generation_locks: dict[tuple[str, str], threading.Lock] = defaultdict(threading.Lock)
_locks_guard = threading.Lock()


def generate_narrative(sim_id: str, case_id: str) -> dict[str, Any]:
    """Generate and save a narrative; one generation per case at a time (each one runs a model)."""
    from backend.agents import llm_investigator

    case = get_case(sim_id, case_id)
    with _locks_guard:
        lock = _generation_locks[(sim_id, case_id)]
    if not lock.acquire(blocking=False):
        raise GenerationInProgress("a narrative for this case is already being generated")
    try:
        narrative = {**llm_investigator.generate(case), "case_id": case_id, "case_fingerprint": _fingerprint(case)}
        path = _narrative_path(sim_id, case_id)
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(narrative, indent=2), encoding="utf-8")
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


def str_draft(sim_id: str, case_id: str) -> str:
    """Markdown draft of a suspicious transaction report for one case.

    The sections follow the content an STR to FIU-IND asks for (grounds of
    suspicion, accounts, transactions, linked entities, action taken). It is a
    working draft for a reviewer, not the official FINnet filing format.
    """
    case = get_case(sim_id, case_id)
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    try:
        narrative = get_narrative(sim_id, case_id)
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
        "> Generated automatically from synthetic simulation data. Sections follow the content "
        "an STR to FIU-IND requires; verify against the current FINnet reporting format before filing. "
        "Must be reviewed and approved by the Principal Officer.",
        "",
        "## 1. Report details",
        "",
        f"- Draft generated: {generated}",
        f"- Simulation: {sim_id}",
        f"- Case reference: {case['case_id']}",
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
