import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

from aml_simulator.config import load_config
from aml_simulator.simulator import AMLSimulator
from backend.agents import transaction_model as tm
from backend.agents.scoring import ml_transaction_agent

START = datetime(2026, 7, 1, 9)


def tx(tx_id, sender, receiver, hours, amount, **extra):
    return {
        "transaction_id": tx_id, "sender_account_id": sender, "receiver_account_id": receiver,
        "timestamp": (START + timedelta(hours=hours)).isoformat(), "amount": amount,
        "sender_country": "IN", "receiver_country": "IN", "device_id": "DEV_1", **extra,
    }


def features_of(rows, tx_id):
    ids, matrix = tm.build_features(rows, [])
    return dict(zip(tm.FEATURES, matrix[ids.index(tx_id)]))


def test_features_never_look_ahead():
    base = [tx("T1", "A", "B", 0, 1000), tx("T2", "B", "C", 5, 900)]
    later = base + [tx("T3", "A", "B", 10, 5000), tx("T4", "D", "B", 12, 700)]
    before, after = features_of(base, "T1"), features_of(later, "T1")
    behaviour = [f for f in tm.FEATURES if f not in ("amount_percentile",)]  # percentile is batch-relative by design
    assert {f: before[f] for f in behaviour} == {f: after[f] for f in behaviour}


def test_generator_artifact_fields_are_ignored():
    rows = [tx("T1", "A", "B", 0, 1000), tx("T2", "A", "B", 3, 1200)]
    noisy = [{**r, "beneficiary_id": "BEN_1", "company_id": "COM_1", "transaction_type": "UPI",
              "channel": "web", "ip_id": "IP_9"} for r in rows]
    assert tm.build_features(rows, []) == tm.build_features(noisy, [])


def test_behaviour_features_capture_patterns():
    rows = [tx(f"S{i}", "A", "B", i * 3, 40000) for i in range(5)]
    rows += [tx("IN", "X", "M", 0, 90000), tx("OUT", "M", "Y", 2, 85000)]
    structuring = features_of(rows, "S4")
    assert structuring["pair_repeats_72h"] == 5
    passthrough = features_of(rows, "OUT")
    assert passthrough["sender_in_72h"] == 1 and passthrough["pass_through_ratio"] == pytest.approx(90000 / 85000)


@pytest.fixture(scope="module")
def simulations(tmp_path_factory):
    out = tmp_path_factory.mktemp("sims")
    dirs = []
    for seed in (11, 12, 13):
        cfg = load_config(Path("config") / "simulation.yaml")
        cfg["simulation"].update(seed=seed, customers=300, accounts=400, target_transactions=6000)
        cfg["storage"]["postgres"]["enabled"] = False
        cfg["storage"]["neo4j"]["enabled"] = False
        path = out / f"cfg_{seed}.yaml"
        path.write_text(yaml.safe_dump(cfg))
        dirs.append(AMLSimulator(str(path)).run(str(out)))
    return dirs


def test_train_save_load_and_explain(simulations, tmp_path):
    bundle = tm.train(simulations[:2])
    path = tmp_path / "model.json"
    tm.save(bundle, path)
    assert json.loads(path.with_suffix(".meta.json").read_text())["features"] == tm.FEATURES
    loaded = tm.load(path)
    rows = list(__import__("csv").DictReader(open(simulations[2] / "transactions.csv")))
    original = tm.score(bundle, rows, [])
    assert [round(s["probability"], 6) for s in tm.score(loaded, rows, [])] == [round(s["probability"], 6) for s in original]

    findings = ml_transaction_agent(rows, [], loaded)
    assert findings, "model should flag something in a simulation with injected scenarios"
    payload = json.loads(findings[0]["result_data"])
    assert payload["probability"] >= payload["threshold"]
    assert payload["drivers"] and all(d["feature"] in tm.FEATURES and d["contribution"] > 0 for d in payload["drivers"])


def test_evaluate_refuses_training_simulations(simulations):
    bundle = tm.train(simulations[:2])
    with pytest.raises(ValueError, match="used for training"):
        tm.evaluate(bundle, [simulations[0]])


def test_stale_or_missing_model_falls_back(tmp_path):
    assert tm.load(tmp_path / "missing.json") is None
    (tmp_path / "m.json").write_text("{}")
    (tmp_path / "m.meta.json").write_text(json.dumps({"features": ["old_feature"]}))
    assert tm.load(tmp_path / "m.json") is None


def test_committed_model_quality_on_unseen_simulation(tmp_path):
    """The shipped model on a simulation it never saw. Held-out runs during development:
    precision 0.93, recall 0.91, F1 0.92, PR-AUC 0.98; floors leave room for seed variance."""
    bundle = tm.load()
    assert bundle is not None, "models/transaction_model.json missing: run the train command"
    cfg = load_config(Path("config") / "simulation.yaml")
    cfg["simulation"]["seed"] = 2027
    cfg["storage"]["postgres"]["enabled"] = False
    cfg["storage"]["neo4j"]["enabled"] = False
    path = tmp_path / "cfg.yaml"
    path.write_text(yaml.safe_dump(cfg))
    report = tm.evaluate(bundle, [AMLSimulator(str(path)).run(str(tmp_path))])
    assert report["f1"] >= 0.8 and report["pr_auc"] >= 0.9, report


def _live_rows(seed=0):
    """Ordinary transfers plus fast pass-through chains (the labelled ones), in time order."""
    import random
    rng = random.Random(seed)
    rows, labels = [], set()
    for i in range(1500):
        a, b = rng.sample(range(200), 2)
        rows.append(tx(f"N{i}", f"A{a}", f"A{b}", i * 0.2, rng.uniform(200, 5000)))
    for k in range(60):
        h = k * 5
        for j, (s, r) in enumerate([("M_in", f"M{k}"), (f"M{k}", f"M{k}b"), (f"M{k}b", "M_out")]):
            rows.append(tx(f"S{k}_{j}", s, r, h + j * 0.5, 90000 - j * 1000))
            labels.add(f"S{k}_{j}")
    return rows, labels


def test_train_rows_matches_train_shape(simulations):
    rows, labels = _live_rows()
    bundle = tm.train_rows(rows, [], labels)
    assert set(bundle) == set(tm.train(simulations[:2]))
    assert bundle["training_rows"] == len(rows) and bundle["training_positives"] == len(labels)
    assert bundle["features"] == tm.FEATURES and 0 < bundle["threshold"] < 1
    flagged = {r["transaction_id"] for r in tm.score(bundle, rows, []) if r["probability"] >= bundle["threshold"]}
    assert len(flagged & labels) / len(labels) > 0.8
