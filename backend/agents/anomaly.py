"""Anomaly Detection Agent (synopsis architecture: Isolation Forest, Autoencoder, One-Class SVM).

Unsupervised: each detector learns what "normal" accounts look like from the
simulation's own population and scores how far every account is from it. No
labels are used to fit or tune it; labels are only used by `evaluate`.

Features are per account, built from observable transfers and account status,
excluding the generator artifacts listed in docs/ML_TRANSACTION_AGENT.md.

    python -m backend.agents.anomaly evaluate outputs/SIM_x ...
"""
from __future__ import annotations

import argparse
import bisect
import csv
import math
import statistics
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

# Peak behaviour, not monthly totals: a laundering scheme is a short burst on top of
# an account's normal activity, and monthly totals bury it (measured: PR-AUC 0.25 -> see docs).
FEATURES = [
    "log_largest_transfer",
    "largest_vs_typical",       # largest transfer / the account's median transfer
    "log_peak_out_72h",         # most money sent in any 72 h window
    "log_peak_in_72h",          # most money received in any 72 h window
    "peak_forwarded_share",     # largest share of a big inflow sent on within 72 h
    "fastest_forward_hours",    # quickest a big inflow was followed by an outgoing transfer
    "max_fan_in_48h", "max_fan_out_48h", "max_pair_repeats_72h",
    "cross_border_share", "dormant",
]
DETECTORS = ("isolation_forest", "one_class_svm", "autoencoder")
# The autoencoder is computed and reported per account, but kept out of the ensemble:
# on development simulations every combination that included it scored lower.
ENSEMBLE = ("isolation_forest", "one_class_svm")
ALERT_BUDGET = 0.05   # share of accounts flagged, the analyst review capacity
MAX_HOLD_HOURS = 24 * 30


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


def _max_distinct_in_window(events: list[tuple[datetime, str]], window: timedelta) -> int:
    best, start = 0, 0
    for end in range(len(events)):
        while events[end][0] - events[start][0] > window:
            start += 1
        best = max(best, len({counterparty for _, counterparty in events[start:end + 1]}))
    return best


def _peak_sum(events: list[tuple[datetime, float]], window: timedelta) -> float:
    best = total = 0.0
    start = 0
    for end in range(len(events)):
        total += events[end][1]
        while events[end][0] - events[start][0] > window:
            total -= events[start][1]
            start += 1
        best = max(best, total)
    return best


def account_features(transactions: Iterable[dict[str, Any]], accounts: Iterable[dict[str, Any]]) -> tuple[list[str], list[list[float]]]:
    dormant = {str(a.get("account_id")) for a in accounts if str(a.get("status", "")).upper() == "DORMANT"}
    sent: dict[str, list[tuple[datetime, str, float, bool]]] = defaultdict(list)
    received: dict[str, list[tuple[datetime, str, float, bool]]] = defaultdict(list)
    for r in transactions:
        t = _time(r.get("timestamp"))
        sender, receiver = r.get("sender_account_id"), r.get("receiver_account_id")
        if t is None or not sender or not receiver:
            continue
        cross = bool(r.get("sender_country") and r.get("receiver_country") and r["sender_country"] != r["receiver_country"])
        amount = _float(r.get("amount"))
        sent[sender].append((t, receiver, amount, cross))
        received[receiver].append((t, sender, amount, cross))

    h72 = timedelta(hours=72)
    ids, matrix = [], []
    for account in sorted(set(sent) | set(received)):
        out = sorted(sent.get(account, []))
        inn = sorted(received.get(account, []))
        transfers = out + inn
        amounts = sorted(x[2] for x in transfers)
        typical = amounts[len(amounts) // 2] or 1.0
        big = amounts[int(0.75 * (len(amounts) - 1))]
        out_times = [x[0] for x in out]
        forwarded_share, fastest = 0.0, float(MAX_HOLD_HOURS)
        for t, _, amount, _ in inn:
            if amount < big or amount <= 0:
                continue
            lo, hi = bisect.bisect_left(out_times, t), bisect.bisect_right(out_times, t + h72)
            forwarded_share = max(forwarded_share, min(1.0, sum(x[2] for x in out[lo:hi]) / amount))
            if lo < len(out_times):
                fastest = min(fastest, (out_times[lo] - t).total_seconds() / 3600)
        pair_times = defaultdict(list)
        for t, receiver, *_ in out:
            pair_times[receiver].append(t)
        max_repeats = max((max(len(times) - bisect.bisect_left(times, times[i] - h72) - (len(times) - 1 - i)
                               for i in range(len(times)))
                           for times in pair_times.values()), default=0)
        ids.append(account)
        matrix.append([
            math.log1p(amounts[-1]),
            amounts[-1] / typical,
            math.log1p(_peak_sum([(x[0], x[2]) for x in out], h72)),
            math.log1p(_peak_sum([(x[0], x[2]) for x in inn], h72)),
            forwarded_share,
            fastest,
            float(_max_distinct_in_window([(x[0], x[1]) for x in inn], timedelta(hours=48))),
            float(_max_distinct_in_window([(x[0], x[1]) for x in out], timedelta(hours=48))),
            float(max_repeats),
            sum(x[3] for x in transfers) / len(transfers),
            float(account in dormant),
        ])
    return ids, matrix


def _percentile_ranks(values) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    for position, index in enumerate(order):
        ranks[index] = (position + 1) / len(values)
    return ranks


def detect(transactions: Iterable[dict[str, Any]], accounts: Iterable[dict[str, Any]], seed: int = 42) -> list[dict[str, Any]]:
    """Anomaly scores per account from all three detectors plus the ensemble (mean percentile rank of ENSEMBLE)."""
    import numpy as np
    from sklearn.ensemble import IsolationForest
    from sklearn.neural_network import MLPRegressor
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import OneClassSVM

    ids, matrix = account_features(transactions, accounts)
    if len(ids) < 20:
        return []
    X = StandardScaler().fit_transform(np.array(matrix))
    raw = {
        # Higher = more anomalous for every detector.
        "isolation_forest": -IsolationForest(n_estimators=300, random_state=seed).fit(X).score_samples(X),
        "one_class_svm": -OneClassSVM(nu=ALERT_BUDGET, gamma="scale").fit(X).score_samples(X),
    }
    autoencoder = MLPRegressor(hidden_layer_sizes=(8, 3, 8), max_iter=3000, random_state=seed).fit(X, X)
    raw["autoencoder"] = ((autoencoder.predict(X) - X) ** 2).mean(axis=1)
    ranks = {name: _percentile_ranks(list(scores)) for name, scores in raw.items()}
    ensemble = [sum(ranks[name][i] for name in ENSEMBLE) / len(ENSEMBLE) for i in range(len(ids))]

    results = []
    for i, account in enumerate(ids):
        z = X[i]
        drivers = sorted(range(len(FEATURES)), key=lambda j: -abs(z[j]))[:3]
        results.append({
            "account_id": account,
            "ensemble": ensemble[i],
            "detectors": {name: round(ranks[name][i], 4) for name in DETECTORS},
            "drivers": [{"feature": FEATURES[j], "value": round(matrix[i][j], 3), "z_score": round(float(z[j]), 2)} for j in drivers],
        })
    return results


def flagged(results: list[dict[str, Any]], budget: float = ALERT_BUDGET) -> list[dict[str, Any]]:
    """The top `budget` share of accounts by ensemble score."""
    k = max(1, math.ceil(len(results) * budget))
    return sorted(results, key=lambda r: -r["ensemble"])[:k]


class RollingDetector:
    """Incremental state for the live worker, where refitting every detector each cycle costs ~1 s.

    Keeps the latest feature vector per account (only accounts whose whole window was seen, i.e. touched
    ones) and refits the detectors on that population every `refit_every` calls; in between, touched
    accounts are scored against the last fit and ranked against the fit population's scores.
    """

    def __init__(self, refit_every: int = 100, max_fit: int = 5_000, budget: float = ALERT_BUDGET, seed: int = 42):
        self.refit_every, self.max_fit, self.budget, self.seed = refit_every, max_fit, budget, seed
        self.features: dict[str, list[float]] = {}  # ponytail: never pruned; ~100 B/account, fine at 200k
        self.fits = 0
        self._calls = 0
        self._model: dict[str, Any] | None = None

    def _refit(self) -> None:
        import numpy as np
        from sklearn.ensemble import IsolationForest
        from sklearn.neural_network import MLPRegressor
        from sklearn.preprocessing import StandardScaler
        from sklearn.svm import OneClassSVM

        rows = np.array(list(self.features.values()))
        if len(rows) > self.max_fit:  # one-class SVM is quadratic in the fit size
            rows = rows[np.random.default_rng(self.seed).choice(len(rows), self.max_fit, replace=False)]
        scaler = StandardScaler().fit(rows)
        X = scaler.transform(rows)
        detectors = {
            "isolation_forest": IsolationForest(n_estimators=300, random_state=self.seed).fit(X),
            "one_class_svm": OneClassSVM(nu=ALERT_BUDGET, gamma="scale").fit(X),
            "autoencoder": MLPRegressor(hidden_layer_sizes=(8, 3, 8), max_iter=3000, random_state=self.seed).fit(X, X),
        }
        self._model = {"scaler": scaler, "detectors": detectors}
        self._model["reference"] = {name: np.sort(raw) for name, raw in self._raw(X).items()}
        self.fits += 1

    def save_reference(self, path: Path) -> None:
        """A sample (<= max_fit) of the feature vectors seen, as JSON (nothing executable): the population a
        restarted worker fits on before its first cycle instead of on one cycle's touched accounts."""
        import json

        import numpy as np

        rows = list(self.features.values())
        if len(rows) > self.max_fit:
            rows = [rows[i] for i in np.random.default_rng(self.seed).choice(len(rows), self.max_fit, replace=False)]
        Path(path).write_text(json.dumps({"features": FEATURES, "rows": [[round(v, 6) for v in r] for r in rows]}))

    @classmethod
    def from_reference(cls, path: Path, **kwargs) -> "RollingDetector":
        """A detector fitted on a saved reference population (unfitted if the file is missing or stale).

        ponytail: reference rows stay in the population for good (keys never touched again); ~max_fit rows."""
        import json

        detector = cls(**kwargs)
        path = Path(path)
        data = json.loads(path.read_text()) if path.exists() else {}
        if data.get("features") == FEATURES and len(data.get("rows", [])) >= 20:
            detector.features = {f"_reference_{i}": row for i, row in enumerate(data["rows"])}
            detector._refit()
        return detector

    def _raw(self, X) -> dict[str, Any]:
        d = self._model["detectors"]
        return {  # higher = more anomalous, as in detect()
            "isolation_forest": -d["isolation_forest"].score_samples(X),
            "one_class_svm": -d["one_class_svm"].score_samples(X),
            "autoencoder": ((d["autoencoder"].predict(X) - X) ** 2).mean(axis=1),
        }

    def flagged(self, transactions: Iterable[dict[str, Any]], accounts: Iterable[dict[str, Any]],
                touched: set[str]) -> list[dict[str, Any]]:
        """Touched accounts in the top `budget` of the fit population, in detect()'s result shape."""
        import numpy as np

        ids, matrix = account_features(transactions, accounts)
        scored = [(a, row) for a, row in zip(ids, matrix) if a in touched]
        self.features.update(scored)
        if len(self.features) >= 20 and (self._model is None or self._calls >= self.refit_every):
            self._refit()
            self._calls = 0
        self._calls += 1
        if self._model is None or not scored:
            return []
        X = self._model["scaler"].transform(np.array([row for _, row in scored]))
        ref = self._model["reference"]
        ranks = {name: np.searchsorted(ref[name], raw, side="right") / len(ref[name])
                 for name, raw in self._raw(X).items()}
        results = []
        for i, (account, row) in enumerate(scored):
            ensemble = sum(float(ranks[name][i]) for name in ENSEMBLE) / len(ENSEMBLE)
            if ensemble < 1 - self.budget:
                continue
            drivers = sorted(range(len(FEATURES)), key=lambda j: -abs(X[i][j]))[:3]
            results.append({
                "account_id": account,
                "ensemble": ensemble,
                "detectors": {name: round(float(ranks[name][i]), 4) for name in DETECTORS},
                "drivers": [{"feature": FEATURES[j], "value": round(row[j], 3), "z_score": round(float(X[i][j]), 2)}
                            for j in drivers],
            })
        return results


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def evaluate(sim_dirs: list[Path], budget: float = ALERT_BUDGET) -> dict[str, Any]:
    """Account-level precision/recall at the alert budget and PR-AUC, per detector and ensemble."""
    from sklearn.metrics import average_precision_score

    names = list(DETECTORS) + ["ensemble"]
    per_sim = []
    for sim_dir in map(Path, sim_dirs):
        positives = {r["entity_id"] for r in _rows(sim_dir / "scenario_entities.csv") if r["entity_type"] == "ACCOUNT"}
        results = detect(_rows(sim_dir / "transactions.csv"), _rows(sim_dir / "accounts.csv"))
        labels = [int(r["account_id"] in positives) for r in results]
        k = max(1, math.ceil(len(results) * budget))
        row = {"simulation": sim_dir.name, "accounts": len(results), "fraud_accounts": sum(labels)}
        for name in names:
            scores = [r["ensemble"] if name == "ensemble" else r["detectors"][name] for r in results]
            top = sorted(range(len(results)), key=lambda i: -scores[i])[:k]
            hits = sum(labels[i] for i in top)
            row[name] = {
                "pr_auc": round(float(average_precision_score(labels, scores)), 3),
                "precision": round(hits / k, 3),
                "recall": round(hits / sum(labels), 3) if sum(labels) else 0.0,
            }
        per_sim.append(row)
    summary = {
        name: {m: round(statistics.mean(r[name][m] for r in per_sim), 3) for m in ("pr_auc", "precision", "recall")}
        for name in names
    }
    return {"budget": budget, "per_simulation": per_sim, "mean": summary}


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the Anomaly Detection Agent against simulator ground truth.")
    sub = parser.add_subparsers(dest="command", required=True)
    e = sub.add_parser("evaluate")
    e.add_argument("sim_dirs", nargs="+", type=Path)
    e.add_argument("--budget", type=float, default=ALERT_BUDGET, help="share of accounts flagged (default 0.05)")
    args = parser.parse_args()
    report = evaluate(args.sim_dirs, args.budget)
    print(f"alert budget: top {args.budget:.0%} of accounts")
    for name, m in report["mean"].items():
        print(f"  {name:18} PR-AUC {m['pr_auc']:.3f}  precision {m['precision']:.3f}  recall {m['recall']:.3f}")


if __name__ == "__main__":
    main()
