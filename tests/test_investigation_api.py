import csv
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from backend.services import _utils, investigation_service
from backend.app import app

START = datetime(2026, 7, 1, 9)
COLUMNS = ["transaction_id", "timestamp", "sender_account_id", "receiver_account_id", "amount",
           "sender_country", "receiver_country", "company_id", "device_id"]


def _tx(tx_id, sender, receiver, hours, amount):
    return [tx_id, (START + timedelta(hours=hours)).isoformat(), sender, receiver, amount, "IN", "IN", "", ""]


@pytest.fixture
def client(tmp_path, monkeypatch):
    sim = tmp_path / "SIM_test"
    sim.mkdir()
    rows = [_tx(f"BG{i}", f"BG_S{i}", f"BG_R{i}", i * 10, 1000 + i) for i in range(400)]
    rows += [_tx(f"F{i}", f"SRC{i}", "HUB", i * 4, 90000) for i in range(5)]
    rows += [_tx(f"S{i}", "A", "B", i * 3, 20000) for i in range(5)]
    with (sim / "transactions.csv").open("w", newline="") as f:
        csv.writer(f).writerows([COLUMNS] + rows)
    with (sim / "accounts.csv").open("w", newline="") as f:
        csv.writer(f).writerows([["account_id", "status"], ["HUB", "ACTIVE"]])
    monkeypatch.setattr(_utils, "OUTPUTS_DIR", tmp_path)
    investigation_service._cases.cache_clear()
    yield TestClient(app)
    investigation_service._cases.cache_clear()


def test_case_list_is_ordered_by_money_at_risk(client):
    body = client.get("/api/simulations/SIM_test/investigation-cases").json()
    assert [c["typology"] for c in body["cases"]] == ["funnel_account", "structuring"]
    assert body["cases"][0]["amount_at_risk"] == pytest.approx(450000)
    assert body["total_amount_at_risk"] == pytest.approx(550000)


def test_case_detail_has_trail_roles_and_amounts(client):
    case = client.get("/api/simulations/SIM_test/investigation-cases/CASE_0001").json()
    assert case["typology_label"] == "Funnel account"
    accounts = {a["account_id"]: a for a in case["accounts"]}
    assert accounts["HUB"]["role"] == "COLLECTOR"
    assert accounts["HUB"]["amount_in"] == pytest.approx(450000)
    assert accounts["HUB"]["amount_held"] == pytest.approx(450000)
    assert len(case["trail"]) == 5


def test_str_draft_download(client):
    response = client.get("/api/simulations/SIM_test/investigation-cases/CASE_0001/str")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert 'filename="STR_draft_SIM_test_CASE_0001.md"' in response.headers["content-disposition"]
    text = response.text
    for section in ["Grounds of suspicion", "Accounts involved", "Transactions", "Linked entities", "Action taken"]:
        assert section in text
    assert "INR 450,000.00" in text
    assert "| HUB | Collector" in text


def test_unknown_case_and_simulation_return_404(client):
    assert client.get("/api/simulations/SIM_test/investigation-cases/CASE_9999").status_code == 404
    assert client.get("/api/simulations/SIM_missing/investigation-cases").status_code == 404


def test_simulation_id_cannot_escape_outputs_dir(client):
    assert client.get("/api/simulations/../investigation-cases").status_code == 404
    assert client.get("/api/simulations/%2E%2E/investigation-cases").status_code == 404
    with pytest.raises(FileNotFoundError):
        _utils.get_simulation_dir("..")
