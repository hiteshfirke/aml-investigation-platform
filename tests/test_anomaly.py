import json
import random
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

from aml_simulator.config import load_config
from aml_simulator.simulator import AMLSimulator
from backend.agents import anomaly as an
from backend.agents.scoring import anomaly_agent

START = datetime(2026, 7, 1)


def tx(tx_id, sender, receiver, hours, amount, sc="IN", rc="IN"):
    return {"transaction_id": tx_id, "sender_account_id": sender, "receiver_account_id": receiver,
            "timestamp": (START + timedelta(hours=hours)).isoformat(), "amount": amount,
            "sender_country": sc, "receiver_country": rc}


def population(n=200, seed=1):
    """Ordinary accounts making small, spread-out transfers to random peers."""
    rng = random.Random(seed)
    rows = []
    for i in range(n * 6):
        a, b = rng.sample(range(n), 2)
        rows.append(tx(f"N{i}", f"ACC_{a}", f"ACC_{b}", rng.uniform(0, 24 * 30), rng.uniform(500, 5000)))
    return rows


def features_of(rows, account):
    ids, matrix = an.account_features(rows, [])
    return dict(zip(an.FEATURES, matrix[ids.index(account)]))


def test_peak_features():
    rows = [tx(f"F{i}", f"S{i}", "HUB", i, 90000) for i in range(5)] + [tx("OUT", "HUB", "EXIT", 6, 400000)]
    hub = features_of(rows, "HUB")
    assert hub["max_fan_in_48h"] == 5
    assert hub["log_peak_in_72h"] == pytest.approx(__import__("math").log1p(450000))
    assert hub["peak_forwarded_share"] == 1.0
    assert hub["fastest_forward_hours"] == pytest.approx(2.0)


def test_planted_outlier_ranks_first_and_is_flagged():
    rows = population()
    rows += [tx(f"M{i}", f"MULE_SRC{i}", "MULE_HUB", i, 95000) for i in range(6)]
    rows += [tx(f"X{i}", "MULE_HUB", f"CASHOUT{i}", 8 + i, 90000, rc="AE") for i in range(6)]
    results = an.detect(rows, [])
    top = max(results, key=lambda r: r["ensemble"])
    assert top["account_id"] == "MULE_HUB"
    assert "MULE_HUB" in {r["account_id"] for r in an.flagged(results)}
    assert set(top["detectors"]) == set(an.DETECTORS)


def test_agent_flags_budget_share_with_explanations():
    rows = population()
    findings = anomaly_agent(rows, [])
    assert len(findings) == -(-200 * an.ALERT_BUDGET // 1)  # ceil(5% of 200 accounts)
    payload = json.loads(findings[0]["result_data"])
    assert findings[0]["agent_name"] == "anomaly" and findings[0]["entity_type"] == "ACCOUNT"
    assert len(payload["drivers"]) == 3 and all(d["feature"] in an.FEATURES for d in payload["drivers"])


def test_too_few_accounts_returns_nothing():
    assert an.detect(population(n=10)[:15], []) == []


def test_quality_on_simulation(tmp_path):
    """Held-out runs during development: ensemble precision 0.46 at the 5% budget against a
    ~15% base rate, PR-AUC 0.29. The floor only guards against a regression to chance."""
    cfg = load_config(Path("config") / "simulation.yaml")
    cfg["simulation"]["seed"] = 2028
    cfg["storage"]["postgres"]["enabled"] = False
    cfg["storage"]["neo4j"]["enabled"] = False
    path = tmp_path / "cfg.yaml"
    path.write_text(yaml.safe_dump(cfg))
    report = an.evaluate([AMLSimulator(str(path)).run(str(tmp_path))])
    sim = report["per_simulation"][0]
    base_rate = sim["fraud_accounts"] / sim["accounts"]
    assert report["mean"]["ensemble"]["precision"] >= 2 * base_rate, report


def test_reference_state_round_trip_skips_cold_start(tmp_path):
    rows = population()
    warm = an.RollingDetector()
    accounts = {r["sender_account_id"] for r in rows} | {r["receiver_account_id"] for r in rows}
    warm.flagged(rows, [], accounts)
    path = tmp_path / "anomaly_reference.json"
    warm.save_reference(path)
    loaded = an.RollingDetector.from_reference(path)
    assert loaded.fits == 1 and len(loaded.features) == len(accounts)
    # one cycle touching only the mule hub: scored against the loaded population straight away
    mule = [tx(f"M{i}", f"MULE_SRC{i}", "MULE_HUB", i, 95000) for i in range(6)]
    mule += [tx(f"X{i}", "MULE_HUB", f"CASHOUT{i}", 8 + i, 90000, rc="AE") for i in range(6)]
    assert [r["account_id"] for r in loaded.flagged(mule, [], {"MULE_HUB"})] == ["MULE_HUB"]
    assert an.RollingDetector.from_reference(tmp_path / "missing.json").fits == 0
