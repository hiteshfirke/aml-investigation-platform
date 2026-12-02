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


def main() -> None:
    parser = argparse.ArgumentParser(description="Score the scenario agent against a simulation's ground truth.")
    parser.add_argument("sim_dirs", nargs="+", type=Path, help="outputs/SIM_<id> directories")
    for sim_dir in parser.parse_args().sim_dirs:
        report = evaluate_output_dir(sim_dir)
        print(f"{sim_dir.name}: findings={report['findings']} precision={report['precision']} "
              f"recall={report['recall']} typed_recall={report['typed_recall']}")
        for kind, stats in sorted(report["per_typology"].items()):
            print(f"  {kind:28} {stats['detected']}/{stats['scenarios']} detected, {stats['typed']} typed")


if __name__ == "__main__":
    main()
