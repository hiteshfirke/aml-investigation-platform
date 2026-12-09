"""Machine-learning Transaction Agent (synopsis objective 2).

A gradient-boosted tree model (XGBoost) or random forest scores every
account-to-account transfer. Features describe the transfer and the behaviour
around it *up to that moment* (no look-ahead), so the same features could be
computed on a live payment.

Deliberately excluded, because in this simulator they reveal how a transfer was
generated rather than how it behaves (see docs/ML_TRANSACTION_AGENT.md):
beneficiary / company reference present, transaction type, channel, IP address,
and time of day (injected scenarios start at fixed clock hours in this simulator).

Training uses simulator labels (ground_truth.csv) of *training* simulations only;
scoring a simulation never reads its labels.

    python -m backend.agents.transaction_model train outputs/SIM_a outputs/SIM_b ...
    python -m backend.agents.transaction_model evaluate outputs/SIM_x ...   # held-out simulations
"""
from __future__ import annotations

import argparse
import bisect
import csv
import json
import math
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

FEATURES = [
    "log_amount",            # size of the transfer
    "amount_percentile",     # size relative to this simulation's transfers (follows drift)
    "amount_vs_sender_median",  # size relative to what the sender usually sends
    "cross_border",
    "sender_out_72h",        # transfers sent by the sender in the last 72 h
    "sender_receivers_72h",  # distinct accounts the sender paid in the last 72 h
    "sender_in_72h",         # transfers the sender received in the last 72 h
    "pass_through_ratio",    # money received in the last 72 h / this amount
    "pair_repeats_72h",      # same sender -> receiver transfers in the last 72 h
    "receiver_senders_48h",  # distinct accounts that paid the receiver in the last 48 h
    "hours_since_sender_active",
    "sender_devices_7d",     # distinct devices the sender used in the last 7 days
    "sender_dormant",
    "receiver_dormant",
]

DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[2] / "models" / "transaction_model.json"


def _time(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except (TypeError, ValueError):
        return None


def _float(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _count_in(times: list[datetime], start: datetime, end: datetime) -> int:
    return bisect.bisect_right(times, end) - bisect.bisect_left(times, start)


def build_features(transactions: Iterable[dict[str, Any]], accounts: Iterable[dict[str, Any]]) -> tuple[list[str], list[list[float]]]:
    """Feature rows for every account-to-account transfer, in time order."""
    dormant = {str(a.get("account_id")) for a in accounts if str(a.get("status", "")).upper() == "DORMANT"}
    rows = []
    for r in transactions:
        t = _time(r.get("timestamp"))
        if t is not None:
            rows.append((t, r))
    rows.sort(key=lambda item: item[0])

    # Per-account time-ordered histories (all transaction kinds count as activity).
    activity: dict[str, list[datetime]] = defaultdict(list)
    sent: dict[str, list[tuple[datetime, str, float, str | None]]] = defaultdict(list)
    received: dict[str, list[tuple[datetime, str, float]]] = defaultdict(list)
    for t, r in rows:
        sender, receiver = r.get("sender_account_id"), r.get("receiver_account_id")
        if sender:
            activity[sender].append(t)
        if receiver:
            activity[receiver].append(t)
        if sender and receiver:
            amount = _float(r.get("amount"))
            sent[sender].append((t, receiver, amount, r.get("device_id") or None))
            received[receiver].append((t, sender, amount))
    sent_times = {a: [x[0] for x in v] for a, v in sent.items()}
    received_times = {a: [x[0] for x in v] for a, v in received.items()}

    transfers = [(t, r) for t, r in rows if r.get("sender_account_id") and r.get("receiver_account_id")]
    amounts = sorted(_float(r.get("amount")) for _, r in transfers)

    ids, matrix = [], []
    h72, h48, d7 = timedelta(hours=72), timedelta(hours=48), timedelta(days=7)
    for t, r in transfers:
        sender, receiver = r["sender_account_id"], r["receiver_account_id"]
        amount = _float(r.get("amount"))
        s_sent, s_times = sent[sender], sent_times[sender]
        upto = bisect.bisect_right(s_times, t)
        recent_sent = s_sent[bisect.bisect_left(s_times, t - h72):upto]
        prior_amounts = sorted(x[2] for x in s_sent[:upto] if x[0] < t)
        median_prior = prior_amounts[len(prior_amounts) // 2] if prior_amounts else amount

        r_in = received.get(sender, [])
        r_in_times = received_times.get(sender, [])
        in_window = r_in[bisect.bisect_left(r_in_times, t - h72):bisect.bisect_left(r_in_times, t)]

        rec_in = received.get(receiver, [])
        rec_times = received_times.get(receiver, [])
        rec_window = rec_in[bisect.bisect_left(rec_times, t - h48):bisect.bisect_right(rec_times, t)]

        act = activity[sender]
        previous = bisect.bisect_left(act, t) - 1
        gap = (t - act[previous]).total_seconds() / 3600 if previous >= 0 else 24 * 30

        device_window = s_sent[bisect.bisect_left(s_times, t - d7):upto]
        sender_country, receiver_country = r.get("sender_country"), r.get("receiver_country")

        ids.append(str(r.get("transaction_id")))
        matrix.append([
            math.log1p(amount),
            bisect.bisect_right(amounts, amount) / len(amounts),
            amount / median_prior if median_prior > 0 else 1.0,
            float(bool(sender_country and receiver_country and sender_country != receiver_country)),
            float(len(recent_sent)),
            float(len({x[1] for x in recent_sent})),
            float(len(in_window)),
            sum(x[2] for x in in_window) / amount if amount > 0 else 0.0,
            float(sum(1 for x in recent_sent if x[1] == receiver)),
            float(len({x[1] for x in rec_window})),
            min(gap, 24 * 30),
            float(len({x[3] for x in device_window if x[3]})),
            float(sender in dormant),
            float(receiver in dormant),
        ])
    return ids, matrix


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def labelled_dataset(sim_dirs: Iterable[Path]) -> tuple[list[list[float]], list[int], list[str]]:
    """Features plus labels for training/evaluation. Labels come from ground_truth.csv only."""
    X, y, ids = [], [], []
    for sim_dir in map(Path, sim_dirs):
        suspicious = {r["entity_id"] for r in _rows(sim_dir / "ground_truth.csv") if r["entity_type"] == "TRANSACTION"}
        tx_ids, features = build_features(_rows(sim_dir / "transactions.csv"), _rows(sim_dir / "accounts.csv"))
        X.extend(features)
        y.extend(int(t in suspicious) for t in tx_ids)
        ids.extend(f"{sim_dir.name}:{t}" for t in tx_ids)
    return X, y, ids


def make_model(kind: str = "xgboost", positives: int = 1, negatives: int = 1):
    if kind == "xgboost":
        from xgboost import XGBClassifier

        return XGBClassifier(
            n_estimators=300, max_depth=5, learning_rate=0.08, subsample=0.9, colsample_bytree=0.9,
            scale_pos_weight=max(1.0, negatives / max(1, positives)), eval_metric="aucpr", random_state=42, n_jobs=4,
        )
    from sklearn.ensemble import RandomForestClassifier

    return RandomForestClassifier(n_estimators=300, min_samples_leaf=2, class_weight="balanced_subsample", random_state=42, n_jobs=4)


def best_threshold(scores: list[float], labels: list[int]) -> float:
    """Threshold that maximises F1 on the given (validation) data."""
    from sklearn.metrics import precision_recall_curve

    precision, recall, thresholds = precision_recall_curve(labels, scores)
    f1 = [2 * p * r / (p + r) if p + r else 0.0 for p, r in zip(precision[:-1], recall[:-1])]
    return float(thresholds[max(range(len(f1)), key=f1.__getitem__)]) if len(f1) else 0.5


def train(sim_dirs: list[Path], kind: str = "xgboost") -> dict[str, Any]:
    """Fit on all but the last training simulation, pick the threshold on that one, then refit on all."""
    if len(sim_dirs) < 2:
        raise ValueError("need at least two training simulations (one is used to pick the alert threshold)")
    X_fit, y_fit, _ = labelled_dataset(sim_dirs[:-1])
    X_val, y_val, _ = labelled_dataset(sim_dirs[-1:])
    model = make_model(kind, sum(y_fit), len(y_fit) - sum(y_fit)).fit(X_fit, y_fit)
    threshold = best_threshold(list(model.predict_proba(X_val)[:, 1]), y_val)
    X_all, y_all = X_fit + X_val, y_fit + y_val
    model = make_model(kind, sum(y_all), len(y_all) - sum(y_all)).fit(X_all, y_all)
    return {
        "model": model,
        "kind": kind,
        "threshold": threshold,
        "features": FEATURES,
        "training_simulations": [Path(d).name for d in sim_dirs],
        "training_rows": len(y_all),
        "training_positives": sum(y_all),
    }


def train_rows(transactions: list[dict[str, Any]], accounts: list[dict[str, Any]], labels: set[str],
               kind: str = "xgboost", source: str = "live_warmup") -> dict[str, Any]:
    """`train` on in-memory rows (the live bank): fit on the earliest 75% of transfers, pick the threshold
    on the latest 25%, then refit on all. `labels` are the suspicious transaction ids (targets only)."""
    ids, X = build_features(transactions, accounts)  # time-ordered, so the split is a time split
    y = [int(t in labels) for t in ids]
    cut = int(0.75 * len(y))
    model = make_model(kind, sum(y[:cut]), cut - sum(y[:cut])).fit(X[:cut], y[:cut])
    threshold = best_threshold(list(model.predict_proba(X[cut:])[:, 1]), y[cut:])
    model = make_model(kind, sum(y), len(y) - sum(y)).fit(X, y)
    return {"model": model, "kind": kind, "threshold": threshold, "features": FEATURES,
            "training_simulations": [source], "training_rows": len(y), "training_positives": sum(y)}


def save(bundle: dict[str, Any], path: Path = DEFAULT_MODEL_PATH) -> None:
    """XGBoost's own JSON format plus a JSON metadata file: no pickle, nothing executable."""
    if bundle["kind"] != "xgboost":
        raise ValueError("only the XGBoost model is deployed; random forest is for comparison only")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    bundle["model"].save_model(path)
    meta = {k: v for k, v in bundle.items() if k != "model"}
    path.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


def load(path: Path = DEFAULT_MODEL_PATH) -> dict[str, Any] | None:
    """The deployed model, or None if absent or trained on a different feature set."""
    path = Path(path)
    meta_path = path.with_suffix(".meta.json")
    if not path.exists() or not meta_path.exists():
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("features") != FEATURES:
        return None
    from xgboost import XGBClassifier

    model = XGBClassifier()
    model.load_model(path)
    return {**meta, "model": model}


def score(bundle: dict[str, Any], transactions: list[dict[str, Any]], accounts: list[dict[str, Any]],
          only: set[str] | None = None) -> list[dict[str, Any]]:
    """Probability per transfer and the features that pushed it up (XGBoost feature contributions).

    `only`: score just these transaction ids; the other transactions still provide history for features.
    """
    from xgboost import DMatrix

    ids, features = build_features(transactions, accounts)
    if only is not None:
        keep = [i for i, tx in enumerate(ids) if tx in only]
        ids, features = [ids[i] for i in keep], [features[i] for i in keep]
    if not ids:
        return []
    probabilities = bundle["model"].predict_proba(features)[:, 1]
    contributions = bundle["model"].get_booster().predict(DMatrix(features, feature_names=FEATURES), pred_contribs=True)
    results = []
    for tx, probability, values, contrib in zip(ids, probabilities, features, contributions):
        drivers = sorted(
            ((name, float(c), value) for name, c, value in zip(FEATURES, contrib[:-1], values) if c > 0),
            key=lambda item: -item[1],
        )[:3]
        results.append({
            "transaction_id": tx,
            "probability": float(probability),
            "drivers": [{"feature": name, "value": round(value, 3), "contribution": round(c, 3)} for name, c, value in drivers],
        })
    return results


def evaluate(bundle: dict[str, Any], sim_dirs: list[Path]) -> dict[str, Any]:
    """Precision, recall, F1 and PR-AUC on simulations the model was not trained on."""
    from sklearn.metrics import average_precision_score

    overlap = {Path(d).name for d in sim_dirs} & set(bundle.get("training_simulations", []))
    if overlap:
        raise ValueError(f"evaluation simulations were used for training: {sorted(overlap)}")
    per_sim = []
    for sim_dir in map(Path, sim_dirs):
        X, y, _ = labelled_dataset([sim_dir])
        p = bundle["model"].predict_proba(X)[:, 1]
        flags = [v >= bundle["threshold"] for v in p]
        tp = sum(f and t for f, t in zip(flags, y))
        precision = tp / sum(flags) if sum(flags) else 0.0
        recall = tp / sum(y) if sum(y) else 0.0
        per_sim.append({
            "simulation": sim_dir.name,
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(2 * precision * recall / (precision + recall), 3) if precision + recall else 0.0,
            "pr_auc": round(float(average_precision_score(y, p)), 3),
        })
    return {"per_simulation": per_sim, **{
        k: round(sum(r[k] for r in per_sim) / len(per_sim), 3) for k in ("precision", "recall", "f1", "pr_auc")
    }}


def main() -> None:
    parser = argparse.ArgumentParser(description="Train or evaluate the ML Transaction Agent on simulator output.")
    sub = parser.add_subparsers(dest="command", required=True)
    t = sub.add_parser("train", help="train on simulations (their labels are used for training only)")
    t.add_argument("sim_dirs", nargs="+", type=Path)
    t.add_argument("--out", type=Path, default=DEFAULT_MODEL_PATH)
    e = sub.add_parser("evaluate", help="score the saved model on held-out simulations")
    e.add_argument("sim_dirs", nargs="+", type=Path)
    e.add_argument("--model", type=Path, default=DEFAULT_MODEL_PATH)
    args = parser.parse_args()

    if args.command == "train":
        bundle = train(args.sim_dirs)
        save(bundle, args.out)
        print(f"saved model to {args.out}: {bundle['training_rows']} transfers, "
              f"{bundle['training_positives']} suspicious, alert threshold {bundle['threshold']:.3f}")
        return
    bundle = load(args.model)
    if bundle is None:
        raise SystemExit(f"no usable model at {args.model}; run the train command first")
    report = evaluate(bundle, args.sim_dirs)
    for row in report["per_simulation"]:
        print(f"{row['simulation']}: precision={row['precision']} recall={row['recall']} f1={row['f1']} pr_auc={row['pr_auc']}")
    print(f"mean: precision={report['precision']} recall={report['recall']} f1={report['f1']} pr_auc={report['pr_auc']}")


if __name__ == "__main__":
    main()
