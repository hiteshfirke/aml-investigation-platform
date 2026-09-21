from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any
import json
import uuid


def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _result(agent: str, entity_type: str, entity_id: str, result_type: str, data: dict[str, Any]) -> dict[str, Any]:
    return {
        "result_id": f"AR_{uuid.uuid4().hex}",
        "entity_type": entity_type,
        "entity_id": entity_id,
        "agent_name": agent,
        "result_type": result_type,
        "result_data": json.dumps(data, separators=(",", ":"), sort_keys=True),
        "created_at": datetime.now(timezone.utc).replace(tzinfo=None),
    }


def transaction_agent(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    results = []
    for row in rows:
        score = 0
        amount = _number(row.get("amount"))
        if amount >= 100000:
            score += 35
        elif amount >= 50000:
            score += 20
        if row.get("sender_country") and row.get("receiver_country") and row["sender_country"] != row["receiver_country"]:
            score += 20
        if row.get("scenario_id"):
            score += 30
        if str(row.get("transaction_type", "")).upper() in {"CASH_WITHDRAWAL", "WIRE", "INTERNAL_TRANSFER"}:
            score += 10
        score = min(score, 100)
        if score >= 30:
            results.append(_result(
                "transaction",
                "TRANSACTION",
                row.get("transaction_id", "unknown"),
                "risk_assessment",
                {"risk_score": score, "amount": amount, "scenario_id": row.get("scenario_id"), "reasons": [
                    reason for reason, enabled in (
                        ("high_value", amount >= 50000),
                        ("cross_border", row.get("sender_country") != row.get("receiver_country")),
                        ("scenario_linked", bool(row.get("scenario_id"))),
                    ) if enabled
                ]},
            ))
    return results


def behavior_agent(transactions: list[dict[str, Any]], logins: list[dict[str, Any]]) -> list[dict[str, Any]]:
    account_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in transactions:
        account = row.get("sender_account_id")
        if account:
            account_rows[account].append(row)
    failed_logins = Counter(row.get("account_id") for row in logins if str(row.get("success", "")).lower() in {"false", "0"})
    results = []
    for account, rows in account_rows.items():
        countries = {row.get("sender_country") for row in rows if row.get("sender_country")}
        devices = {row.get("device_id") for row in rows if row.get("device_id")}
        score = min(100, (25 if len(countries) >= 3 else 0) + (25 if len(devices) >= 4 else 0) + min(30, failed_logins[account] * 5) + (20 if len(rows) >= 25 else 0))
        if score >= 25:
            results.append(_result(
                "behavior",
                "ACCOUNT",
                account,
                "behavioral_anomaly",
                {"risk_score": score, "transaction_count": len(rows), "distinct_countries": len(countries), "distinct_devices": len(devices), "failed_logins": failed_logins[account]},
            ))
    return results


def graph_agent(metrics: dict[str, Any]) -> list[dict[str, Any]]:
    results = []
    for entity in metrics.get("hotspots", []):
        if entity.get("degree", 0) >= 3:
            results.append(_result(
                "graph",
                entity.get("entity_type", "ENTITY"),
                entity["entity_id"],
                "network_hotspot",
                {"degree": entity["degree"], "neighbors": entity.get("neighbors", []), "risk_score": min(100, entity["degree"] * 10)},
            ))
    return results


def similarity_agent(transactions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Find repeated account-level transaction fingerprints."""
    fingerprints: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in transactions:
        account = row.get("sender_account_id")
        if not account:
            continue
        key = (
            account,
            str(row.get("transaction_type", "")).upper(),
            str(row.get("sender_country", "")),
            str(row.get("receiver_country", "")),
        )
        fingerprints[key].append(row)

    results = []
    for (account, transaction_type, sender_country, receiver_country), rows in fingerprints.items():
        if len(rows) < 5:
            continue
        score = min(100, 25 + len(rows) * 5)
        results.append(_result(
            "similarity",
            "ACCOUNT",
            account,
            "repeated_pattern",
            {
                "risk_score": score,
                "pattern_count": len(rows),
                "transaction_type": transaction_type,
                "route": f"{sender_country}->{receiver_country}",
                "transaction_ids": [row.get("transaction_id") for row in rows[:10]],
            },
        ))
    return results


def osint_agent(
    companies: list[dict[str, Any]],
    beneficiaries: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Score simulated external-risk indicators without using hidden ground truth."""
    results = []
    high_risk_profiles = {"high", "critical", "elevated"}
    high_risk_industries = {"cash_intensive", "money_services", "crypto", "import_export"}

    for row in companies:
        profile = str(row.get("risk_profile", "")).strip().lower()
        industry = str(row.get("industry", "")).strip().lower().replace(" ", "_")
        score = (55 if profile in high_risk_profiles else 0) + (25 if industry in high_risk_industries else 0)
        if str(row.get("status", "")).lower() in {"inactive", "dormant", "suspended"}:
            score += 15
        if score < 30 or not row.get("company_id"):
            continue
        results.append(_result(
            "osint",
            "COMPANY",
            row["company_id"],
            "external_risk_indicator",
            {
                "risk_score": min(100, score),
                "source_type": "simulated_company_intelligence",
                "risk_profile": row.get("risk_profile"),
                "industry": row.get("industry"),
                "country": row.get("country"),
                "signals": [
                    signal for signal, enabled in (
                        ("elevated_company_risk_profile", profile in high_risk_profiles),
                        ("high_risk_industry", industry in high_risk_industries),
                        ("inactive_or_suspended_status", str(row.get("status", "")).lower() in {"inactive", "dormant", "suspended"}),
                    ) if enabled
                ],
            },
        ))

    for row in beneficiaries:
        profile = str(row.get("risk_profile", "")).strip().lower()
        beneficiary_type = str(row.get("beneficiary_type", "")).strip().lower()
        score = 60 if profile in high_risk_profiles else 0
        score += 20 if beneficiary_type in {"shell_company", "crypto", "money_service"} else 0
        if score < 30 or not row.get("beneficiary_id"):
            continue
        results.append(_result(
            "osint",
            "BENEFICIARY",
            row["beneficiary_id"],
            "external_risk_indicator",
            {
                "risk_score": min(100, score),
                "source_type": "simulated_beneficiary_intelligence",
                "risk_profile": row.get("risk_profile"),
                "beneficiary_type": row.get("beneficiary_type"),
                "country": row.get("country"),
                "signals": [
                    signal for signal, enabled in (
                        ("elevated_beneficiary_risk_profile", profile in high_risk_profiles),
                        ("high_risk_beneficiary_type", beneficiary_type in {"shell_company", "crypto", "money_service"}),
                    ) if enabled
                ],
            },
        ))
    return results


def scenario_agent(
    scenarios: list[dict[str, Any]],
    transactions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Create one explainable finding per observable criminal scenario."""
    transactions_by_scenario: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in transactions:
        scenario_id = row.get("scenario_id")
        if scenario_id:
            transactions_by_scenario[str(scenario_id)].append(row)

    results = []
    for scenario in scenarios:
        scenario_id = scenario.get("scenario_id")
        if not scenario_id:
            continue
        linked = transactions_by_scenario.get(str(scenario_id), [])
        if not linked:
            continue
        severity = str(scenario.get("severity", "")).lower()
        score = 45 + min(30, len(linked) * 3)
        if severity in {"high", "critical", "severe"}:
            score += 20
        score = min(100, score)
        results.append(_result(
            "scenario",
            "SCENARIO",
            str(scenario_id),
            "scenario_pattern",
            {
                "risk_score": score,
                "scenario_type": scenario.get("scenario_type"),
                "severity": scenario.get("severity"),
                "transaction_count": len(linked),
                "transaction_ids": [row.get("transaction_id") for row in linked[:20]],
                "observable_signals": ["scenario-linked transactions"],
            },
        ))
    return results


def combined_risk_agent(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Create one prioritized alert for entities detected by multiple agents."""
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for result in results:
        if result.get("entity_type") == "TRANSACTION":
            continue
        grouped[result.get("entity_id", "unknown")].append(result)

    combined = []
    for entity_id, findings in grouped.items():
        if not entity_id or len(findings) < 2:
            continue
        scores = []
        agents = []
        for finding in findings:
            payload = json.loads(finding["result_data"])
            scores.append(_number(payload.get("risk_score")))
            agents.append(finding["agent_name"])
        score = min(100, int(max(scores) + (len(set(agents)) - 1) * 15))
        combined.append(_result(
            "decision",
            findings[0].get("entity_type", "ENTITY"),
            entity_id,
            "combined_risk_alert",
            {
                "risk_score": score,
                "contributing_agents": sorted(set(agents)),
                "finding_count": len(findings),
                "source_result_ids": [finding["result_id"] for finding in findings],
                "reasons": ["multiple_agents_detected"],
            },
        ))
    return combined
