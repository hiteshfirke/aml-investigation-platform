"""Decision Agent: fuse every agent's evidence into one risk decision per account.

Synopsis objective 7 and the architecture's "Evidence Fusion Engine" + "Decision
Agent (final risk score & level Low/Medium/High)".

- Evidence: each agent's findings are mapped to accounts (a flagged transfer
  counts for its sender and receiver; a typology finding counts for every
  account in the scheme).
- Fusion: logistic regression over the agent signals. The weights are learned
  on simulations that were NOT used to train the ML Transaction Agent (so it is
  not over-trusted), stored as plain numbers in models/decision_weights.json,
  and applied without any ML library.
- Levels: High / Medium thresholds are set from measured precision on a
  validation simulation; each level carries a recommended action.

    python -m backend.agents.decision train outputs/SIM_a ... --transaction-model models/transaction_model.json
    python -m backend.agents.decision evaluate outputs/SIM_x ...
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SIGNALS = ["ml_transaction", "scenario", "anomaly", "behavior", "similarity", "corroborating_agents"]
LEARNED_AGENTS = {"transaction": "ml_transaction", "scenario": "scenario", "anomaly": "anomaly",
                  "behavior": "behavior", "similarity": "similarity"}
# Optional 7th input (live weights only): 1.0 when an OSINT finding on a counterparty the account paid
# carries an OpenSanctions name match (sanctions exposure is reportable; an ICIJ match alone is not).
# Weights files without it (the batch path) still load: their 6 weights ignore the extra feature.
OSINT_SIGNAL = "osint"
# Level targets, measured on a validation simulation. The fused probability is sharply
# bimodal: below the High band, the best band reaches ~20-25% precision (vs ~15% base
# rate), so Medium means "worth an analyst's look", not "probably fraud".
HIGH_PRECISION, MEDIUM_PRECISION = 0.9, 0.2
# Live fit (per-cycle inputs, account-level): an alert should be right at least half the time. 0.9 on ~30
# validation positives was unstable and left HIGH recall near 5%.
LIVE_HIGH_PRECISION = 0.5
# ...and at most this share of normal (unlabelled) accounts may reach HIGH: the precision target alone, set on the
# fit period, put 2.5% of held-out normal accounts at HIGH (warm-up 2026-12-10). The stricter cut wins.
LIVE_ALERT_BUDGET = 0.005
DEFAULT_WEIGHTS_PATH = Path(__file__).resolve().parents[2] / "models" / "decision_weights.json"

RECOMMENDATIONS = {
    "HIGH": "Escalate: open an investigation case now, review the money trail and STR draft, "
            "and consider holding outgoing transfers pending review.",
    "MEDIUM": "Investigate: assign to an analyst for review of the flagged transfers and counterparties.",
    "LOW": "Monitor: no action now; keep the account under enhanced monitoring.",
}


def _payload(result: dict[str, Any]) -> dict[str, Any]:
    data = result.get("result_data")
    return json.loads(data) if isinstance(data, str) else (data or {})


def account_evidence(results: list[dict[str, Any]], transactions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per account: the strongest signal from each agent (0..1), the agents involved and their findings."""
    parties = {
        str(t.get("transaction_id")): (t.get("sender_account_id"), t.get("receiver_account_id"))
        for t in transactions
    }
    payers: dict[str, set] = defaultdict(set)  # beneficiary / company id -> accounts that paid it
    for t in transactions:
        for key in ("beneficiary_id", "company_id"):
            if t.get(key) and t.get("sender_account_id"):
                payers[str(t[key])].add(t["sender_account_id"])
    evidence: dict[str, dict[str, Any]] = defaultdict(lambda: {"signals": defaultdict(float), "agents": set(),
                                                               "result_ids": [], "typologies": set()})

    def add(account, agent, value, result):
        if not account:
            return
        item = evidence[account]
        signal = LEARNED_AGENTS.get(agent, agent)
        item["signals"][signal] = max(item["signals"][signal], value)
        item["agents"].add(agent)
        item["result_ids"].append(result["result_id"])

    for result in results:
        agent, payload = result.get("agent_name"), _payload(result)
        if agent == "decision":
            continue
        value = payload.get("probability", (payload.get("risk_score") or 0) / 100)
        if agent == "transaction":
            for account in parties.get(str(result.get("entity_id")), ()):
                add(account, agent, value, result)
        elif agent == "scenario":
            for account in payload.get("accounts") or [result.get("entity_id")]:
                add(account, agent, value, result)
                evidence[account]["typologies"].add(payload.get("typology"))
        elif agent == "osint":
            if "name_match_opensanctions" in (payload.get("signals") or []):
                for account in payers.get(str(result.get("entity_id")), ()):
                    add(account, agent, 1.0, result)
        elif str(result.get("entity_type", "")).upper() == "ACCOUNT":
            add(result.get("entity_id"), agent, value, result)
    return evidence


def vector(item: dict[str, Any]) -> list[float]:
    signals = item["signals"]
    corroborating = len(item["agents"] & set(LEARNED_AGENTS))
    return [signals.get(s, 0.0) for s in SIGNALS[:-1]] + [float(corroborating)]


def live_vector(item: dict[str, Any]) -> list[float]:
    """`vector` plus the optional OSINT input (6-weight files ignore it: `probability` zips to the shorter)."""
    return vector(item) + [item["signals"].get(OSINT_SIGNAL, 0.0)]


def probability(weights: dict[str, Any], features: list[float]) -> float:
    z = weights["intercept"] + sum(w * x for w, x in zip(weights["weights"], features))
    return 1 / (1 + math.exp(-z))


def level(weights: dict[str, Any], p: float) -> str:
    if p >= weights["thresholds"]["high"]:
        return "HIGH"
    if p >= weights["thresholds"]["medium"]:
        return "MEDIUM"
    return "LOW"


def decision_agent(results: list[dict[str, Any]], transactions: list[dict[str, Any]], weights: dict[str, Any]) -> list[dict[str, Any]]:
    """One risk decision per account that any agent flagged."""
    decisions = []
    for account, item in account_evidence(results, transactions).items():
        features = live_vector(item)
        p = probability(weights, features)
        risk_level = level(weights, p)
        contributions = sorted(
            ({"signal": s, "value": round(x, 3), "contribution": round(w * x, 3)}
             for s, w, x in zip(weights.get("signals", SIGNALS), weights["weights"], features) if x),
            key=lambda c: -c["contribution"],
        )
        decisions.append({
            "result_id": f"AR_{uuid.uuid4().hex}",
            "entity_type": "ACCOUNT",
            "entity_id": account,
            "agent_name": "decision",
            "result_type": "risk_decision",
            "result_data": json.dumps({
                "risk_score": round(100 * p),
                "risk_probability": round(p, 4),
                "risk_level": risk_level,
                "recommendation": RECOMMENDATIONS[risk_level],
                "contributing_agents": sorted(item["agents"]),
                "typologies": sorted(t for t in item["typologies"] if t),
                "contributions": contributions,
                "source_result_ids": item["result_ids"],
            }, separators=(",", ":"), sort_keys=True),
            "created_at": datetime.now(timezone.utc).replace(tzinfo=None),
        })
    return decisions


def load(path: Path = DEFAULT_WEIGHTS_PATH) -> dict[str, Any] | None:
    path = Path(path)
    if not path.exists():
        return None
    weights = json.loads(path.read_text(encoding="utf-8"))
    return weights if weights.get("signals") in (SIGNALS, SIGNALS + [OSINT_SIGNAL]) else None


# ---------- training and evaluation (simulator labels; never used when scoring) ----------

def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def agent_results(sim_dir: Path, transaction_bundle: dict[str, Any]) -> tuple[list[dict], list[dict]]:
    """Run every agent that works from the simulation files (graph and OSINT need databases or
    non-account entities and are carried as evidence only)."""
    from backend.agents.scoring import anomaly_agent, behavior_agent, ml_transaction_agent, scenario_agent, similarity_agent

    tx, accounts = _rows(sim_dir / "transactions.csv"), _rows(sim_dir / "accounts.csv")
    results = ml_transaction_agent(tx, accounts, transaction_bundle)
    results += scenario_agent(tx, accounts)
    results += anomaly_agent(tx, accounts)
    results += behavior_agent(tx, _rows(sim_dir / "login_events.csv"))
    results += similarity_agent(tx)
    return results, tx


def dataset(sim_dir: Path, transaction_bundle: dict[str, Any]) -> tuple[list[str], list[list[float]], list[int], int]:
    """Evidence vectors for flagged accounts, their labels, and the number of fraud accounts never flagged."""
    fraud = {r["entity_id"] for r in _rows(sim_dir / "scenario_entities.csv") if r["entity_type"] == "ACCOUNT"}
    results, tx = agent_results(sim_dir, transaction_bundle)
    evidence = account_evidence(results, tx)
    accounts = sorted(evidence)
    return accounts, [vector(evidence[a]) for a in accounts], [int(a in fraud) for a in accounts], len(fraud - set(accounts))


def _threshold_for_precision(scores: list[float], labels: list[int], target: float, below: float = 1.01) -> float:
    """Lowest threshold t such that accounts scoring in [t, below) are at least `target` precise.

    Measured on the band itself, so Medium is not propped up by the High accounts above it.
    """
    ranked = sorted(((s, y) for s, y in zip(scores, labels) if s < below), key=lambda x: -x[0])
    best, hits = below, 0
    for i, (score, label) in enumerate(ranked, start=1):
        hits += label
        if hits / i >= target:
            best = score
    return best


def train(sim_dirs: list[Path], transaction_bundle: dict[str, Any]) -> dict[str, Any]:
    from sklearn.linear_model import LogisticRegression

    if len(sim_dirs) < 2:
        raise ValueError("need at least two simulations (the last one sets the level thresholds)")
    overlap = {Path(d).name for d in sim_dirs} & set(transaction_bundle.get("training_simulations", []))
    if overlap:
        raise ValueError(f"fusion must be trained on simulations the ML Transaction Agent never saw: {sorted(overlap)}")
    parts = [dataset(Path(d), transaction_bundle) for d in sim_dirs]
    X_fit = [x for p in parts[:-1] for x in p[1]]
    y_fit = [y for p in parts[:-1] for y in p[2]]
    model = LogisticRegression(max_iter=2000).fit(X_fit, y_fit)
    fitted = {"weights": model.coef_[0].tolist(), "intercept": float(model.intercept_[0])}
    val_scores = [probability(fitted, x) for x in parts[-1][1]]
    high = _threshold_for_precision(val_scores, parts[-1][2], HIGH_PRECISION)
    thresholds = {"high": high, "medium": _threshold_for_precision(val_scores, parts[-1][2], MEDIUM_PRECISION, below=high)}
    model = LogisticRegression(max_iter=2000).fit(X_fit + parts[-1][1], y_fit + parts[-1][2])
    return {
        "signals": SIGNALS,
        "weights": [round(w, 6) for w in model.coef_[0].tolist()],
        "intercept": round(float(model.intercept_[0]), 6),
        "thresholds": {k: round(v, 6) for k, v in thresholds.items()},
        "training_simulations": [Path(d).name for d in sim_dirs],
        "transaction_model_simulations": transaction_bundle.get("training_simulations", []),
    }


def _threshold_for_budget(scores: list[float], labels: list[int], budget: float) -> float:
    """Lowest cut at which at most `budget` of the negative accounts score at or above it."""
    negatives = sorted((s for s, y in zip(scores, labels) if not y), reverse=True)
    allowed = int(budget * len(negatives))
    return negatives[allowed] + 1e-9 if allowed < len(negatives) else 0.0


def fit_vectors(rows: list[tuple[str, list[float], int]], source: str = "live_warmup",
                high_precision: float = LIVE_HIGH_PRECISION, alert_budget: float = LIVE_ALERT_BUDGET) -> dict[str, Any]:
    """Live fusion weights from per-cycle decision inputs: (account, `live_vector`, label) rows, one per account
    per worker cycle, i.e. exactly what `decision_agent` scores at serve time.

    Accounts are split 70/30 by a stable hash; fit on the 70%. Thresholds are set per account on the 30%, because
    an account alerts when any of its cycles reaches HIGH: each validation account scores its highest cycle
    probability, HIGH is the stricter of the lowest cut with `high_precision` account-level precision and the
    lowest cut that puts at most `alert_budget` of the negative accounts at HIGH; MEDIUM is the lowest cut with
    MEDIUM_PRECISION in the band below it. Then refit on all rows."""
    import zlib

    from sklearn.linear_model import LogisticRegression

    val = [zlib.crc32(a.encode()) % 10 < 3 for a, _, _ in rows]
    fit = LogisticRegression(max_iter=2000).fit([x for (_, x, _), v in zip(rows, val) if not v],
                                                [y for (_, _, y), v in zip(rows, val) if not v])
    fitted = {"weights": fit.coef_[0].tolist(), "intercept": float(fit.intercept_[0])}
    best: dict[str, tuple[float, int]] = {}
    for (account, x, y), v in zip(rows, val):
        if v:
            p, label = best.get(account, (0.0, 0))
            best[account] = (max(p, probability(fitted, x)), max(label, y))
    scores, labels = [s for s, _ in best.values()], [y for _, y in best.values()]
    by_precision = _threshold_for_precision(scores, labels, high_precision)
    by_budget = _threshold_for_budget(scores, labels, alert_budget)
    high = max(by_precision, by_budget)
    thresholds = {"high": high, "medium": _threshold_for_precision(scores, labels, MEDIUM_PRECISION, below=high)}
    model = LogisticRegression(max_iter=2000).fit([x for _, x, _ in rows], [y for _, _, y in rows])
    return {
        "signals": SIGNALS + [OSINT_SIGNAL],
        "weights": [round(w, 6) for w in model.coef_[0].tolist()],
        "intercept": round(float(model.intercept_[0]), 6),
        "thresholds": {k: round(v, 6) for k, v in thresholds.items()},
        "high_precision_target": high_precision,
        "alert_budget": alert_budget,
        "high_set_by": "alert_budget" if by_budget > by_precision else "precision",
        "training_simulations": [source],
        "transaction_model_simulations": [],
    }


def evaluate(sim_dirs: list[Path], weights: dict[str, Any], transaction_bundle: dict[str, Any]) -> dict[str, Any]:
    """Account-level quality on unseen simulations, against the previous combiner and simple baselines."""
    from sklearn.metrics import average_precision_score

    from backend.agents.scoring import combined_risk_agent

    used = set(weights.get("training_simulations", [])) | set(transaction_bundle.get("training_simulations", []))
    overlap = {Path(d).name for d in sim_dirs} & used
    if overlap:
        raise ValueError(f"evaluation simulations were used for training: {sorted(overlap)}")
    rows = []
    for sim_dir in map(Path, sim_dirs):
        accounts, X, y, missed = dataset(sim_dir, transaction_bundle)
        results, tx = agent_results(sim_dir, transaction_bundle)
        old = {r["entity_id"]: _payload(r)["risk_score"] / 100 for r in combined_risk_agent(results)}
        p = [probability(weights, x) for x in X]
        # Fraud accounts no agent flagged count as missed (score 0) in every method.
        y_all, pad = y + [1] * missed, [0.0] * missed
        scores = {
            "decision_agent": p,
            "previous_combiner": [old.get(a, 0.0) for a in accounts],
            "max_agent_signal": [max(x[:-1]) for x in X],
            "agent_count": [x[-1] for x in X],
        }
        row = {"simulation": sim_dir.name, "fraud_accounts": sum(y) + missed}
        for name, s in scores.items():
            row[name] = round(float(average_precision_score(y_all, s + pad)), 3)
        for lvl in ("HIGH", "MEDIUM"):
            chosen = [label for label, prob in zip(y, p) if level(weights, prob) == lvl]
            row[f"{lvl.lower()}_count"] = len(chosen)
            row[f"{lvl.lower()}_precision"] = round(sum(chosen) / len(chosen), 3) if chosen else None
        escalated = [label for label, prob in zip(y, p) if level(weights, prob) != "LOW"]
        row["recall_high_or_medium"] = round(sum(escalated) / row["fraud_accounts"], 3)
        rows.append(row)
    keys = [k for k in rows[0] if k not in ("simulation",)]
    mean = {}
    for k in keys:
        values = [r[k] for r in rows if r[k] is not None]
        mean[k] = round(statistics.mean(values), 3) if values else None
    return {"per_simulation": rows, "mean": mean}


def main() -> None:
    from backend.agents import transaction_model

    parser = argparse.ArgumentParser(description="Train or evaluate the Decision Agent's fusion weights.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("train", "evaluate"):
        p = sub.add_parser(name)
        p.add_argument("sim_dirs", nargs="+", type=Path)
        p.add_argument("--transaction-model", type=Path, default=transaction_model.DEFAULT_MODEL_PATH)
        p.add_argument("--weights", type=Path, default=DEFAULT_WEIGHTS_PATH)
    args = parser.parse_args()
    bundle = transaction_model.load(args.transaction_model)
    if bundle is None:
        raise SystemExit("ML Transaction Agent model missing: train it first")
    if args.command == "train":
        weights = train(args.sim_dirs, bundle)
        args.weights.parent.mkdir(parents=True, exist_ok=True)
        args.weights.write_text(json.dumps(weights, indent=2), encoding="utf-8")
        print("weights:", dict(zip(SIGNALS, weights["weights"])), "intercept:", weights["intercept"])
        print("thresholds:", weights["thresholds"])
        return
    weights = load(args.weights)
    if weights is None:
        raise SystemExit(f"no usable weights at {args.weights}; run the train command first")
    report = evaluate(args.sim_dirs, weights, bundle)
    for key, value in report["mean"].items():
        print(f"  {key:24} {value}")


if __name__ == "__main__":
    main()
