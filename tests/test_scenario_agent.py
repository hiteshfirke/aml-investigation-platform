import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

from aml_simulator.config import load_config
from aml_simulator.evaluation import evaluate_output_dir
from aml_simulator.simulator import AMLSimulator
from backend.agents.scoring import scenario_agent

START = datetime(2026, 7, 1, 9)


def tx(tx_id, sender, receiver, hours, amount, sender_country="IN", receiver_country="IN", company_id=None):
    return {
        "transaction_id": tx_id,
        "sender_account_id": sender,
        "receiver_account_id": receiver,
        "timestamp": (START + timedelta(hours=hours)).isoformat(),
        "amount": amount,
        "sender_country": sender_country,
        "receiver_country": receiver_country,
        "company_id": company_id,
    }


def background(n=400):
    """Small, slow, unrelated transfers that set the amount percentiles."""
    return [tx(f"BG{i}", f"BG_S{i}", f"BG_R{i}", i * 10, 1000 + i) for i in range(n)]


def findings(rows, accounts=()):
    return [json.loads(r["result_data"]) for r in scenario_agent(background() + rows, list(accounts))]


def typologies(rows, accounts=()):
    return {f["typology"] for f in findings(rows, accounts)}


def test_structuring_repeated_transfers_same_pair():
    rows = [tx(f"S{i}", "A", "B", i * 3, 40000) for i in range(6)]
    result = findings(rows)
    assert [f["typology"] for f in result] == ["structuring"]
    assert set(result[0]["transaction_ids"]) == {r["transaction_id"] for r in rows}


def test_circular_transfer_returns_to_origin():
    rows = [tx("C1", "A", "B", 0, 90000), tx("C2", "B", "C", 10, 85000), tx("C3", "C", "A", 20, 80000)]
    assert typologies(rows) == {"circular_transfer"}


def test_cycle_out_of_time_order_is_ignored():
    rows = [tx("C1", "A", "B", 40, 90000), tx("C2", "B", "C", 20, 85000), tx("C3", "C", "A", 0, 80000)]
    assert typologies(rows) == set()


def test_cross_border_chain_needs_continuous_route():
    route = [("IN", "AE"), ("AE", "SG"), ("SG", "GB")]
    rows = [tx(f"X{i}", f"N{i}", f"N{i + 1}", i * 12, 150000, s, r) for i, (s, r) in enumerate(route)]
    assert typologies(rows) == {"cross_border_chain"}
    # Funds that land in AE but leave from US are separate payments, not a route.
    broken = [tx(f"X{i}", f"N{i}", f"N{i + 1}", i * 12, 150000, s, r)
              for i, (s, r) in enumerate([("IN", "AE"), ("US", "SG"), ("DE", "GB")])]
    assert "cross_border_chain" not in typologies(broken)


def test_layering_needs_four_fast_hops():
    fast = [tx(f"L{i}", f"N{i}", f"N{i + 1}", i * 6, 100000) for i in range(4)]
    assert typologies(fast) == {"layering"}
    slow = [tx(f"L{i}", f"N{i}", f"N{i + 1}", i * 48, 100000) for i in range(4)]
    assert typologies(slow) == set()
    short = [tx(f"L{i}", f"N{i}", f"N{i + 1}", i * 6, 100000) for i in range(3)]
    assert typologies(short) == set()


def test_funnel_fan_in():
    rows = [tx(f"F{i}", f"SRC{i}", "HUB", i * 4, 60000) for i in range(5)]
    result = findings(rows)
    assert [f["typology"] for f in result] == ["funnel_account"]
    assert result[0]["accounts"] == sorted({"HUB"} | {f"SRC{i}" for i in range(5)})


def test_money_mule_fan_out_then_onward_movement():
    mules = ["M1", "M2", "M3", "M4"]
    rows = [tx(f"O{i}", "BOSS", m, i, 50000) for i, m in enumerate(mules)]
    rows += [tx(f"H{i}", a, b, 6 + i * 2, 48000) for i, (a, b) in enumerate(zip(mules, mules[1:]))]
    rows += [tx("RET", "M4", "BOSS", 14, 45000)]
    result = findings(rows)
    assert [f["typology"] for f in result] == ["money_mule"]
    assert result[0]["transaction_count"] == len(rows)


def test_lone_fan_out_is_weaker_finding():
    rows = [tx(f"O{i}", "PAYER", f"P{i}", i, 50000) for i in range(4)]
    result = findings(rows)
    assert [f["typology"] for f in result] == ["rapid_fan_out"]
    assert result[0]["risk_score"] < 70


def test_shell_company_pass_through():
    rows = [
        tx("SH1", "IN1", "SHELL", 0, 200000, company_id="CMP_1"),
        tx("SH2", "IN2", "SHELL", 6, 180000, company_id="CMP_1"),
        tx("SH3", "SHELL", "OUT1", 20, 150000, company_id="CMP_1"),
        tx("SH4", "SHELL", "OUT2", 30, 140000, company_id="CMP_1"),
    ]
    assert typologies(rows) == {"shell_company"}


def test_dormant_activation_requires_most_funds_to_leave():
    accounts = [{"account_id": "SLEEPER", "status": "DORMANT"}]
    moved = [tx("D1", "X", "SLEEPER", 0, 500000), tx("D2", "SLEEPER", "X", 30, 400000)]
    assert typologies(moved, accounts) == {"dormant_account_activation"}
    kept = [tx("D1", "X", "SLEEPER", 0, 500000), tx("D2", "SLEEPER", "Y", 30, 100000)]
    assert "dormant_account_activation" not in typologies(kept, accounts)
    active = [{"account_id": "SLEEPER", "status": "ACTIVE"}]
    assert "dormant_account_activation" not in typologies(moved, active)


def test_normal_background_produces_no_findings():
    assert findings([]) == []


def test_label_fields_do_not_change_findings():
    rows = [tx(f"S{i}", "A", "B", i * 3, 40000) for i in range(6)]
    labelled = [{**r, "scenario_id": "SCN_1", "ground_truth_label": "STRUCTURING"} for r in rows]
    assert findings(rows) == findings(labelled)


@pytest.mark.parametrize("seed", [2024])
def test_scenario_agent_quality_on_simulation(tmp_path, seed):
    """End-to-end floor on a full-size simulation, scored against hidden ground truth.

    Held-out runs during development scored precision 0.80-0.85 and recall 0.91-0.95;
    the floors leave room for seed variance without hiding a regression.
    """
    cfg = load_config(Path("config") / "simulation.yaml")
    cfg["simulation"]["seed"] = seed
    cfg["storage"]["postgres"]["enabled"] = False
    cfg["storage"]["neo4j"]["enabled"] = False
    config_path = tmp_path / "simulation.yaml"
    config_path.write_text(yaml.safe_dump(cfg))
    output = AMLSimulator(str(config_path)).run(str(tmp_path))

    report = evaluate_output_dir(output)
    assert report["precision"] >= 0.7, report
    assert report["recall"] >= 0.85, report
    assert report["typed_recall"] >= 0.7, report
