"""Score scenario-detection findings against simulator ground truth.

This is the only consumer of the label datasets besides the simulator itself.
Detection code must never import it.

A scenario counts as detected when one finding covers at least half of the
scenario's labelled transactions; it is detected *with the right typology* when
that finding's typology also matches. A finding is a true positive when at
least half of its transactions are labelled suspicious.
"""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

COVERAGE = 0.5


def evaluate(
    findings: Iterable[dict[str, Any]],
    ground_truth: Iterable[dict[str, Any]],
    criminal_scenarios: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """`findings` need `typology` and `transaction_ids`."""
    scenario_type = {str(s["scenario_id"]): str(s["scenario_type"]).lower() for s in criminal_scenarios}
    scenario_tx: dict[str, set[str]] = defaultdict(set)
    for row in ground_truth:
        if str(row.get("entity_type")) == "TRANSACTION":
            scenario_tx[str(row["scenario_id"])].add(str(row["entity_id"]))
    suspicious = set().union(*scenario_tx.values()) if scenario_tx else set()

    findings = [{"typology": f["typology"], "tx": set(map(str, f["transaction_ids"]))} for f in findings]
    true_positives = sum(1 for f in findings if f["tx"] and len(f["tx"] & suspicious) / len(f["tx"]) >= COVERAGE)

    per_type: dict[str, dict[str, int]] = defaultdict(lambda: {"scenarios": 0, "detected": 0, "typed": 0})
    for sid, tx in scenario_tx.items():
        kind = scenario_type.get(sid, "unknown")
        stats = per_type[kind]
        stats["scenarios"] += 1
        covering = [f for f in findings if len(f["tx"] & tx) / len(tx) >= COVERAGE]
        if covering:
            stats["detected"] += 1
            if any(f["typology"] == kind for f in covering):
                stats["typed"] += 1

    totals = {key: sum(s[key] for s in per_type.values()) for key in ("scenarios", "detected", "typed")}
    return {
        "findings": len(findings),
        "true_positive_findings": true_positives,
        "precision": round(true_positives / len(findings), 3) if findings else None,
        "recall": round(totals["detected"] / totals["scenarios"], 3) if totals["scenarios"] else None,
        "typed_recall": round(totals["typed"] / totals["scenarios"], 3) if totals["scenarios"] else None,
        "per_typology": dict(per_type),
    }


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def evaluate_output_dir(sim_dir: Path) -> dict[str, Any]:
    """Run the scenario agent on a simulation's observable CSVs and score it."""
    import json

    from backend.agents.scoring import scenario_agent

    results = scenario_agent(_rows(sim_dir / "transactions.csv"), _rows(sim_dir / "accounts.csv"))
    findings = [json.loads(r["result_data"]) for r in results]
    return evaluate(findings, _rows(sim_dir / "ground_truth.csv"), _rows(sim_dir / "criminal_scenarios.csv"))


# Simulator role names (suffix after the scenario prefix) with an unambiguous
# money-flow meaning. Positional roles (LAYER, CYCLE_MEMBER, CROSS_BORDER_MEMBER)
# are covered by the structural role accuracy instead.
SEMANTIC_ROLES = {
    "MONEY_MULE_SOURCE": "ORIGIN",
    "MONEY_MULE_MULE": "INTERMEDIARY",
    "STRUCTURING_SOURCE": "ORIGIN",
    "STRUCTURING_BENEFICIARY": "EXIT",
    "FUNNEL_ACCOUNT_FUNNEL_MEMBER": "ORIGIN",
    "FUNNEL_ACCOUNT_FUNNEL_CENTER": "COLLECTOR",
    "SHELL_COMPANY_SOURCE_ACCOUNT": "ORIGIN",
    "SHELL_COMPANY_SHELL_ACCOUNT": "INTERMEDIARY",
    "SHELL_COMPANY_DISTRIBUTOR_ACCOUNT": "EXIT",
    "DORMANT_ACCOUNT_ACTIVATION_CORRESPONDENT": "ORIGIN",
    "DORMANT_ACCOUNT_ACTIVATION_DORMANT_TARGET": "INTERMEDIARY",
}


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 3) if values else None


def evaluate_investigation(sim_dir: Path) -> dict[str, Any]:
    """Score reconstructed cases against each injected scenario.

    Reference roles, holders and amounts come from applying the same
    definitions to the true scenario transactions, so each metric measures how
    closely the reconstructed case matches what actually happened.
    """
    from backend.agents.investigation import assign_roles, build_cases, trace_funds, Case
    from backend.agents.typologies import to_transfers

    transactions = _rows(sim_dir / "transactions.csv")
    cases = build_cases(transactions, _rows(sim_dir / "accounts.csv"))
    by_id = {t.transaction_id: t for t in to_transfers(transactions)}
    scenario_type = {s["scenario_id"]: s["scenario_type"].lower() for s in _rows(sim_dir / "criminal_scenarios.csv")}
    truth_tx: dict[str, set[str]] = defaultdict(set)
    for row in _rows(sim_dir / "ground_truth.csv"):
        if row["entity_type"] == "TRANSACTION":
            truth_tx[row["scenario_id"]].add(row["entity_id"])
    members: dict[str, dict[str, str]] = defaultdict(dict)
    companies: dict[str, set[str]] = defaultdict(set)
    for row in _rows(sim_dir / "scenario_entities.csv"):
        if row["entity_type"] == "ACCOUNT":
            members[row["scenario_id"]][row["entity_id"]] = row["role"]
        elif row["entity_type"] == "COMPANY":
            companies[row["scenario_id"]].add(row["entity_id"])

    per_scenario = []
    for sid, tx_ids in truth_tx.items():
        true_transfers = sorted((by_id[t] for t in tx_ids if t in by_id), key=lambda t: t.timestamp)
        if not true_transfers:
            continue
        case_tx = lambda c: {t.transaction_id for t in c.transfers}
        case = max(cases, key=lambda c: len(case_tx(c) & tx_ids), default=None)
        overlap = len(case_tx(case) & tx_ids) if case else 0
        if not overlap:
            case = None
        reference = Case("REF", "", [], true_transfers, assign_roles(true_transfers), trace_funds(true_transfers), [])
        result = {
            "typology": scenario_type.get(sid, "unknown"),
            "completeness": overlap / len(tx_ids),
            "purity": overlap / len(case_tx(case)) if case else 0.0,
        }
        roles = case.roles if case else {}
        result["role_accuracy"] = sum(roles.get(a) == r for a, r in reference.roles.items()) / len(reference.roles)
        semantic = [(a, SEMANTIC_ROLES[r]) for a, r in members[sid].items() if r in SEMANTIC_ROLES]
        if semantic:
            result["semantic_role_agreement"] = sum(roles.get(a) == r for a, r in semantic) / len(semantic)
        if reference.holders:
            found = set(case.holders) if case else set()
            result["holder_recall"] = len(found & set(reference.holders)) / len(reference.holders)
        if reference.amount_at_risk > 0:
            got = case.amount_at_risk if case else 0.0
            result["amount_at_risk_error"] = abs(got - reference.amount_at_risk) / reference.amount_at_risk
        if companies[sid]:
            result["company_identified"] = float(bool(case and companies[sid] & set(case.companies)))
        per_scenario.append(result)

    metric = lambda key, rows=per_scenario: _mean([r[key] for r in rows if key in r])
    keys = ["completeness", "purity", "role_accuracy", "semantic_role_agreement",
            "holder_recall", "amount_at_risk_error", "company_identified"]
    by_type: dict[str, list[dict]] = defaultdict(list)
    for r in per_scenario:
        by_type[r["typology"]].append(r)
    return {
        "cases": len(cases),
        "scenarios": len(per_scenario),
        **{k: metric(k) for k in keys},
        "per_typology": {t: {k: metric(k, rows) for k in keys} for t, rows in sorted(by_type.items())},
    }


def _summarise(reports: list[dict[str, Any]], keys: list[str]) -> None:
    import statistics

    for key in keys:
        values = [r[key] for r in reports if r.get(key) is not None]
        if values:
            spread = statistics.pstdev(values) if len(values) > 1 else 0.0
            print(f"  {key:26} {statistics.mean(values):.3f} ± {spread:.3f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Score the scenario agent against a simulation's ground truth.")
    parser.add_argument("sim_dirs", nargs="+", type=Path, help="outputs/SIM_<id> directories")
    parser.add_argument("--cases", action="store_true", help="score investigation cases instead of detection")
    args = parser.parse_args()
    if args.cases:
        reports = [evaluate_investigation(d) for d in args.sim_dirs]
        for d, report in zip(args.sim_dirs, reports):
            print(f"{d.name}: cases={report['cases']} completeness={report['completeness']} "
                  f"role_accuracy={report['role_accuracy']} holder_recall={report['holder_recall']}")
        print(f"mean ± std over {len(reports)} simulation(s):")
        _summarise(reports, ["completeness", "purity", "role_accuracy", "semantic_role_agreement", "holder_recall",
                             "amount_at_risk_error", "company_identified"])
        print("per typology (last simulation):")
        for kind, stats in reports[-1]["per_typology"].items():
            print(f"  {kind:28} " + "  ".join(f"{k}={v}" for k, v in stats.items() if v is not None))
        return
    for sim_dir in args.sim_dirs:
        report = evaluate_output_dir(sim_dir)
        print(f"{sim_dir.name}: findings={report['findings']} precision={report['precision']} "
              f"recall={report['recall']} typed_recall={report['typed_recall']}")
        for kind, stats in sorted(report["per_typology"].items()):
            print(f"  {kind:28} {stats['detected']}/{stats['scenarios']} detected, {stats['typed']} typed")


if __name__ == "__main__":
    main()
