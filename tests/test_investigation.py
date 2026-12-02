from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

from aml_simulator.config import load_config
from aml_simulator.evaluation import evaluate_investigation
from aml_simulator.simulator import AMLSimulator
from backend.agents.investigation import (
    COLLECTOR, EXIT, INTERMEDIARY, ORIGIN, assign_roles, build_cases, trace_funds,
)
from backend.agents.typologies import Transfer

START = datetime(2026, 7, 1, 9)


def t(tx_id, sender, receiver, hours, amount, company_id=None, device_id=None):
    return Transfer(tx_id, sender, receiver, START + timedelta(hours=hours), amount, False, company_id, "IN", "IN", device_id)


def test_roles_money_mule_ring():
    trail = [t(f"O{i}", "BOSS", m, i, 50000) for i, m in enumerate(["M1", "M2", "M3", "M4"])]
    trail += [t("H1", "M1", "M2", 6, 48000), t("H2", "M2", "M3", 8, 47000), t("H3", "M3", "M4", 10, 46000)]
    trail += [t("RET", "M4", "BOSS", 14, 45000)]
    roles = assign_roles(trail)
    assert roles["BOSS"] == ORIGIN
    assert {roles[m] for m in ["M1", "M2", "M3", "M4"]} == {INTERMEDIARY}


def test_roles_funnel_structuring_and_shell():
    funnel = assign_roles([t(f"F{i}", f"S{i}", "HUB", i, 60000) for i in range(5)])
    assert funnel["HUB"] == COLLECTOR and {funnel[f"S{i}"] for i in range(5)} == {ORIGIN}

    structuring = assign_roles([t(f"S{i}", "A", "B", i, 40000) for i in range(6)])
    assert structuring == {"A": ORIGIN, "B": EXIT}

    shell = assign_roles([
        t("1", "IN1", "SHELL", 0, 200000), t("2", "IN2", "SHELL", 6, 180000),
        t("3", "SHELL", "OUT1", 20, 150000), t("4", "SHELL", "OUT2", 30, 140000),
    ])
    assert shell == {"IN1": ORIGIN, "IN2": ORIGIN, "SHELL": INTERMEDIARY, "OUT1": EXIT, "OUT2": EXIT}


def test_trace_follows_split_payments():
    trace = trace_funds([t("1", "A", "B", 0, 100.0), t("2", "B", "C", 1, 60.0), t("3", "B", "D", 2, 40.0)])
    assert trace.entered == {"A": 100.0}
    assert trace.holdings == {"C": {"A": 60.0}, "D": {"A": 40.0}}


def test_trace_mixes_origins_pro_rata():
    trace = trace_funds([t("1", "A", "X", 0, 100.0), t("2", "B", "X", 1, 300.0), t("3", "X", "Y", 2, 200.0)])
    assert trace.holdings["Y"] == {"A": 50.0, "B": 150.0}
    assert trace.holdings["X"] == {"A": 50.0, "B": 150.0}


def test_trace_counts_new_money_added_mid_trail():
    trace = trace_funds([t("1", "A", "X", 0, 100.0), t("2", "X", "Y", 1, 150.0)])
    assert trace.entered == {"A": 100.0, "X": 50.0}
    assert trace.holdings["Y"] == {"A": 100.0, "X": 50.0}


def test_amount_at_risk_ignores_money_returned_to_origin():
    trail = [t("1", "A", "B", 0, 100.0), t("2", "B", "C", 1, 100.0), t("3", "C", "A", 2, 100.0)]
    from backend.agents.investigation import Case
    case = Case("C1", "circular_transfer", [], trail, assign_roles(trail), trace_funds(trail), [])
    assert case.amount_at_risk == 0.0
    assert case.holders == ["A"]


def _rows(transfers):
    return [{
        "transaction_id": x.transaction_id, "sender_account_id": x.sender, "receiver_account_id": x.receiver,
        "timestamp": x.timestamp.isoformat(), "amount": x.amount, "sender_country": "IN",
        "receiver_country": "IN", "company_id": x.company_id, "device_id": x.device_id,
    } for x in transfers]


def test_build_cases_orders_by_money_at_risk_and_reports_shared_devices():
    background = [t(f"BG{i}", f"BG_S{i}", f"BG_R{i}", i * 10, 1000 + i) for i in range(400)]
    small = [t(f"S{i}", "A", "B", i * 3, 20000, device_id="DEV_X") for i in range(5)]
    big = [t(f"F{i}", f"SRC{i}", "HUB", i * 4, 90000, device_id="DEV_SHARED") for i in range(5)]
    cases = build_cases(_rows(background + small + big), [])
    assert [c.typology for c in cases] == ["funnel_account", "structuring"]
    funnel = cases[0].to_dict()
    assert funnel["amount_at_risk"] == pytest.approx(450000)
    assert funnel["roles"]["HUB"] == COLLECTOR
    assert funnel["holders"] == ["HUB"]
    assert funnel["shared_devices"] == {"DEV_SHARED": [f"SRC{i}" for i in range(5)]}
    assert [step["transaction_id"] for step in funnel["trail"]] == [f"F{i}" for i in range(5)]


def test_investigation_quality_on_simulation(tmp_path):
    """Floors well below the held-out means (completeness 0.93, role accuracy 0.91,
    holder recall 0.91) so seed variance passes but a real regression fails."""
    cfg = load_config(Path("config") / "simulation.yaml")
    cfg["simulation"]["seed"] = 2025
    cfg["storage"]["postgres"]["enabled"] = False
    cfg["storage"]["neo4j"]["enabled"] = False
    config_path = tmp_path / "simulation.yaml"
    config_path.write_text(yaml.safe_dump(cfg))
    output = AMLSimulator(str(config_path)).run(str(tmp_path))

    report = evaluate_investigation(output)
    assert report["completeness"] >= 0.85, report
    assert report["role_accuracy"] >= 0.8, report
    assert report["holder_recall"] >= 0.8, report
    assert report["amount_at_risk_error"] <= 0.35, report
