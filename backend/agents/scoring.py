from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any
import json
import uuid

from backend.agents.typologies import BASE_SCORE, detect_typologies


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
        if str(row.get("transaction_type", "")).upper() in {"CASH_WITHDRAWAL", "WIRE", "INTERNAL_TRANSFER"}:
            score += 10
        score = min(score, 100)
        if score >= 30:
            results.append(_result(
                "transaction",
                "TRANSACTION",
                row.get("transaction_id", "unknown"),
                "risk_assessment",
                {"risk_score": score, "amount": amount, "reasons": [
                    reason for reason, enabled in (
                        ("high_value", amount >= 50000),
                        ("cross_border", row.get("sender_country") != row.get("receiver_country")),
                    ) if enabled
                ]},
            ))
    return results


def ml_transaction_agent(
    transactions: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
    bundle: dict[str, Any],
    score_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Transfers the trained XGBoost model scores at or above its alert threshold.

    `score_ids` limits scoring to those transfers; the rest are history for the features.

    Each finding lists the features that pushed the score up most, from the
    model's own per-transfer feature contributions.
    """
    from backend.agents import transaction_model

    results = []
    for scored in transaction_model.score(bundle, transactions, accounts, only=score_ids):
        if scored["probability"] < bundle["threshold"]:
            continue
        results.append(_result(
            "transaction",
            "TRANSACTION",
            scored["transaction_id"],
            "ml_risk_assessment",
            {
                "risk_score": round(100 * scored["probability"]),
                "probability": round(scored["probability"], 4),
                "model": bundle["kind"],
                "threshold": round(bundle["threshold"], 4),
                "reasons": [d["feature"] for d in scored["drivers"]],
                "drivers": scored["drivers"],
            },
        ))
    return results


def anomaly_agent(
    transactions: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
    state: Any = None,
    touched: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Accounts whose peak behaviour is furthest from the population (unsupervised, no labels).

    Flags the top ALERT_BUDGET share by the Isolation Forest + One-Class SVM ensemble and
    lists the features that deviate most (z-scores); the autoencoder score is reported too.
    With `state` (anomaly.RollingDetector) only the `touched` accounts are scored, against its last fit.
    """
    from backend.agents import anomaly

    items = (anomaly.flagged(anomaly.detect(transactions, accounts)) if state is None
             else state.flagged(transactions, accounts, touched or set()))
    results = []
    for item in items:
        results.append(_result(
            "anomaly",
            "ACCOUNT",
            item["account_id"],
            "behavioral_outlier",
            {
                "risk_score": round(100 * item["ensemble"]),
                "detector_percentiles": item["detectors"],
                "reasons": [d["feature"] for d in item["drivers"]],
                "drivers": item["drivers"],
            },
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


# Score added for a name match against a real-world list: sanctions are a reportable hit,
# an offshore-leaks match alone is only a lead.
NAME_MATCH_SCORE = {"opensanctions": 80, "icij": 40}


def _name_matches(name_index: Any, name: Any) -> tuple[int, list[dict[str, str]]]:
    hits = name_index.match(name) if name_index is not None and name else []
    score = max((NAME_MATCH_SCORE.get(h.source, 0) for h in hits), default=0)
    return score, [{"source": h.source, "entity_id": h.entity_id, "matched_name": h.matched_name} for h in hits]


def osint_agent(
    companies: list[dict[str, Any]],
    beneficiaries: list[dict[str, Any]],
    name_index: Any = None,
) -> list[dict[str, Any]]:
    """Score simulated external-risk indicators without using hidden ground truth.

    With a `name_index` (live.entities.NameIndex), company names (and a beneficiary's company's
    name) are also checked against OpenSanctions / ICIJ names.
    """
    results = []
    company_names = {row.get("company_id"): row.get("company_name") for row in companies}
    high_risk_profiles = {"high", "critical", "elevated"}
    high_risk_industries = {"cash_intensive", "money_services", "crypto", "import_export"}

    for row in companies:
        profile = str(row.get("risk_profile", "")).strip().lower()
        industry = str(row.get("industry", "")).strip().lower().replace(" ", "_")
        score = (55 if profile in high_risk_profiles else 0) + (25 if industry in high_risk_industries else 0)
        if str(row.get("status", "")).lower() in {"inactive", "dormant", "suspended"}:
            score += 15
        match_score, matches = _name_matches(name_index, row.get("company_name"))
        score += match_score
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
                ] + sorted({f"name_match_{m['source']}" for m in matches}),
                **({"name_matches": matches} if name_index is not None else {}),
            },
        ))

    for row in beneficiaries:
        profile = str(row.get("risk_profile", "")).strip().lower()
        beneficiary_type = str(row.get("beneficiary_type", "")).strip().lower()
        score = 60 if profile in high_risk_profiles else 0
        score += 20 if beneficiary_type in {"shell_company", "crypto", "money_service"} else 0
        match_score, matches = _name_matches(name_index, company_names.get(row.get("company_id")))
        score += match_score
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
                ] + sorted({f"name_match_{m['source']}" for m in matches}),
                **({"name_matches": matches} if name_index is not None else {}),
            },
        ))
    return results


def scenario_agent(
    transactions: list[dict[str, Any]],
    accounts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Detect laundering typologies from observable transfers and account status only."""
    results = []
    for pattern in detect_typologies(transactions, accounts):
        accounts_involved = sorted({t.sender for t in pattern.transfers} | {t.receiver for t in pattern.transfers})
        score = min(100, BASE_SCORE[pattern.typology] + min(25, 3 * len(pattern.transfers)))
        results.append(_result(
            "scenario",
            "ACCOUNT",
            pattern.primary_account,
            "typology_pattern",
            {
                "risk_score": score,
                "typology": pattern.typology,
                "signals": pattern.signals,
                "accounts": accounts_involved,
                "transaction_count": len(pattern.transfers),
                "total_amount": round(sum(t.amount for t in pattern.transfers), 2),
                "start_time": pattern.transfers[0].timestamp.isoformat(),
                "end_time": pattern.transfers[-1].timestamp.isoformat(),
                "transaction_ids": [t.transaction_id for t in pattern.transfers],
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
