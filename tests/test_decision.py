import json
from pathlib import Path

import pytest
import yaml

from aml_simulator.config import load_config
from aml_simulator.simulator import AMLSimulator
from backend.agents import decision as dc
from backend.agents import transaction_model as tm

WEIGHTS = {"signals": dc.SIGNALS, "weights": [4.0, 5.0, 1.0, -2.0, -2.0, 0.5], "intercept": -6.0,
           "thresholds": {"high": 0.5, "medium": 0.1}}


def finding(agent, entity_type, entity_id, **data):
    return {"result_id": f"AR_{agent}_{entity_id}", "agent_name": agent, "entity_type": entity_type,
            "entity_id": entity_id, "result_data": json.dumps(data)}


TRANSACTIONS = [{"transaction_id": "TX1", "sender_account_id": "A", "receiver_account_id": "B"}]


def test_evidence_maps_findings_to_accounts():
    results = [
        finding("transaction", "TRANSACTION", "TX1", probability=0.97),
        finding("scenario", "ACCOUNT", "A", risk_score=80, typology="layering", accounts=["A", "B", "C"]),
        finding("anomaly", "ACCOUNT", "C", risk_score=96),
        finding("osint", "COMPANY", "COM_1", risk_score=90),   # not an account: carried nowhere
    ]
    evidence = dc.account_evidence(results, TRANSACTIONS)
    assert set(evidence) == {"A", "B", "C"}
    assert evidence["B"]["signals"]["ml_transaction"] == 0.97
    assert evidence["C"]["signals"]["scenario"] == 0.8 and evidence["C"]["signals"]["anomaly"] == 0.96
    assert dc.vector(evidence["A"]) == [0.97, 0.8, 0.0, 0.0, 0.0, 2.0]
    assert evidence["A"]["typologies"] == {"layering"}


def test_levels_and_recommendations():
    results = [
        finding("transaction", "TRANSACTION", "TX1", probability=0.97),
        finding("scenario", "ACCOUNT", "A", risk_score=90, typology="structuring", accounts=["A", "B"]),
        finding("behavior", "ACCOUNT", "LOUD", risk_score=60),
    ]
    decisions = {d["entity_id"]: json.loads(d["result_data"]) for d in dc.decision_agent(results, TRANSACTIONS, WEIGHTS)}
    assert decisions["A"]["risk_level"] == "HIGH" and decisions["A"]["recommendation"].startswith("Escalate")
    assert decisions["LOUD"]["risk_level"] == "LOW" and decisions["LOUD"]["recommendation"].startswith("Monitor")
    assert decisions["A"]["contributions"][0]["signal"] == "scenario"
    assert sorted(decisions["A"]["contributing_agents"]) == ["scenario", "transaction"]


def test_band_threshold_ignores_accounts_above_it():
    scores = [0.9, 0.8, 0.3, 0.25, 0.2, 0.1]
    labels = [1, 1, 1, 0, 0, 0]
    high = dc._threshold_for_precision(scores, labels, 0.9)
    assert high == 0.3
    # Below 0.3 nothing is fraud, so no Medium band reaches 20% precision.
    assert dc._threshold_for_precision(scores, labels, 0.2, below=high) == high


def test_shipped_weights_are_sane():
    weights = dc.load()
    assert weights is not None, "models/decision_weights.json missing: run the train command"
    named = dict(zip(weights["signals"], weights["weights"]))
    assert named["ml_transaction"] > 0 and named["scenario"] > 0
    assert 0 < weights["thresholds"]["medium"] <= weights["thresholds"]["high"] < 1
    assert not set(weights["training_simulations"]) & set(weights["transaction_model_simulations"])


def test_training_refuses_ml_training_simulations():
    bundle = {"training_simulations": ["SIM_a"]}
    with pytest.raises(ValueError, match="never saw"):
        dc.train([Path("x/SIM_a"), Path("x/SIM_b")], bundle)


def test_decision_quality_on_unseen_simulation(tmp_path):
    """Held-out runs during development: PR-AUC 0.98 vs 0.33 for the previous combiner;
    High precision 0.87; High+Medium recall 0.97."""
    cfg = load_config(Path("config") / "simulation.yaml")
    cfg["simulation"]["seed"] = 2029
    cfg["storage"]["postgres"]["enabled"] = False
    cfg["storage"]["neo4j"]["enabled"] = False
    path = tmp_path / "cfg.yaml"
    path.write_text(yaml.safe_dump(cfg))
    sim = AMLSimulator(str(path)).run(str(tmp_path))
    report = dc.evaluate([sim], dc.load(), tm.load())["mean"]
    assert report["decision_agent"] >= 0.9 and report["decision_agent"] > report["previous_combiner"], report
    assert report["high_precision"] >= 0.7 and report["recall_high_or_medium"] >= 0.85, report


def _fit_inputs():
    """60 accounts: positives carry ML + scenario findings (some a sanctions hit), negatives only noise."""
    results, transactions, positives = [], [], set()
    for i in range(60):
        acc, bad = f"A{i}", i % 3 == 0
        transactions.append({"transaction_id": f"T{i}", "sender_account_id": acc, "receiver_account_id": f"R{i}",
                             "beneficiary_id": f"BEN{i}" if i % 6 == 0 or i % 7 == 1 else None})
        if bad:
            positives.add(acc)
            results.append(finding("transaction", "TRANSACTION", f"T{i}", probability=0.9))
            results.append(finding("scenario", "ACCOUNT", acc, risk_score=80, accounts=[acc]))
        else:
            results.append(finding("similarity", "ACCOUNT", acc, risk_score=40 + i % 20))
        if i % 6 == 0:  # sanctions match on the counterparty
            results.append(finding("osint", "BENEFICIARY", f"BEN{i}", risk_score=90,
                                   signals=["name_match_opensanctions"]))
        elif i % 7 == 1:  # offshore-leaks match alone: not a sanctions signal
            results.append(finding("osint", "BENEFICIARY", f"BEN{i}", risk_score=40, signals=["name_match_icij"]))
    return results, transactions, positives


def test_osint_sanctions_hit_feeds_the_account():
    results, transactions, _ = _fit_inputs()
    evidence = dc.account_evidence(results, transactions)
    assert evidence["A0"]["signals"]["osint"] == 1.0  # sanctions match on A0's beneficiary
    assert evidence["A1"]["signals"].get("osint", 0.0) == 0.0  # ICIJ alone
    assert dc.vector(evidence["A0"]) == [0.9, 0.8, 0.0, 0.0, 0.0, 2.0]  # batch vector unchanged


def _cycle_rows():
    """Each account's evidence as three worker cycles' decision inputs."""
    results, transactions, positives = _fit_inputs()
    evidence = dc.account_evidence(results, transactions)
    return [(a, dc.live_vector(e), int(a in positives)) for a, e in evidence.items() for _ in range(3)]


def test_fit_vectors_produces_loadable_weights(tmp_path):
    weights = dc.fit_vectors(_cycle_rows())
    assert set(weights) - {"high_precision_target", "alert_budget", "high_set_by"} == set(
        json.loads(dc.DEFAULT_WEIGHTS_PATH.read_text()))
    assert weights["high_precision_target"] == dc.LIVE_HIGH_PRECISION
    assert weights["signals"] == dc.SIGNALS + ["osint"] and len(weights["weights"]) == len(weights["signals"])
    path = tmp_path / "w.json"
    path.write_text(json.dumps(weights))
    loaded = dc.load(path)
    assert loaded is not None
    results, transactions, _ = _fit_inputs()
    decisions = {d["entity_id"]: json.loads(d["result_data"]) for d in dc.decision_agent(results, transactions, loaded)}
    assert {d["risk_level"] for d in decisions.values()} <= {"HIGH", "MEDIUM", "LOW"}
    assert decisions["A3"]["risk_level"] == "HIGH" and decisions["A2"]["risk_level"] == "LOW"
    assert dc.level(loaded, 0.0) in {"HIGH", "MEDIUM", "LOW"}


def test_old_six_signal_weights_still_load_and_ignore_osint(tmp_path):
    path = tmp_path / "w.json"
    path.write_text(json.dumps(WEIGHTS))
    old = dc.load(path)
    results, transactions, _ = _fit_inputs()
    decisions = {d["entity_id"]: json.loads(d["result_data"]) for d in dc.decision_agent(results, transactions, old)}
    expected = dc.probability(old, dc.vector(dc.account_evidence(results, transactions)["A0"]))
    assert decisions["A0"]["risk_probability"] == round(expected, 4)


def test_shipped_live_models_load():
    from live.worker import ANOMALY_REFERENCE_PATH, LIVE_MODEL_PATH, LIVE_WEIGHTS_PATH
    from backend.agents.anomaly import RollingDetector

    weights = dc.load(LIVE_WEIGHTS_PATH)
    assert weights is not None and weights["signals"] == dc.SIGNALS + ["osint"], "run python -m live.warmup"
    assert 0 < weights["thresholds"]["medium"] <= weights["thresholds"]["high"] < 1
    assert not set(weights["training_simulations"]) & set(weights["transaction_model_simulations"])
    assert tm.load(LIVE_MODEL_PATH) is not None
    assert RollingDetector.from_reference(ANOMALY_REFERENCE_PATH).fits == 1


def test_threshold_for_budget_caps_the_share_of_negatives_at_high():
    scores = [i / 100 for i in range(100)] + [0.995]
    labels = [0] * 100 + [1]
    cut = dc._threshold_for_budget(scores, labels, 0.05)
    assert sum(s >= cut for s, y in zip(scores, labels) if not y) == 5
    assert dc._threshold_for_budget(scores, labels, 0.0) > 0.99
