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
