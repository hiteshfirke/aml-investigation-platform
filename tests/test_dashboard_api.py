from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

import backend.app as app_module
from aml_simulator.config import load_config
from aml_simulator.simulator import AMLSimulator
from backend.services import _utils, investigation_service


@pytest.fixture(scope="module")
def sim_dir(tmp_path_factory):
    out = tmp_path_factory.mktemp("outputs")
    cfg = load_config(Path("config") / "simulation.yaml")
    cfg["storage"]["postgres"]["enabled"] = False
    cfg["storage"]["neo4j"]["enabled"] = False
    config_path = out / "config.yaml"
    config_path.write_text(yaml.safe_dump(cfg))
    return AMLSimulator(str(config_path)).run(str(out))


@pytest.fixture
def client(sim_dir, monkeypatch):
    monkeypatch.setattr(_utils, "OUTPUTS_DIR", sim_dir.parent)
    monkeypatch.setattr(app_module, "OUTPUTS_DIR", sim_dir.parent)
    investigation_service._cases.cache_clear()
    return TestClient(app_module.app)


def test_routes_404_instead_of_demo_data_when_no_simulation(tmp_path, monkeypatch):
    monkeypatch.setattr(_utils, "OUTPUTS_DIR", tmp_path)
    client = TestClient(app_module.app)
    for path in ["/api/overview/summary", "/api/validation/summary", "/api/transactions/summary",
                 "/api/networks/metrics", "/api/scenarios", "/api/transactions/list"]:
        response = client.get(path)
        assert response.status_code == 404, path
        assert "No simulations" in response.json()["detail"]


def test_incomplete_simulation_is_hidden(client, sim_dir):
    (sim_dir.parent / "SIM_halfwritten").mkdir()
    try:
        assert client.get("/api/simulations").json()["simulations"] == [sim_dir.name]
    finally:
        (sim_dir.parent / "SIM_halfwritten").rmdir()


def test_generate_keeps_complete_output_when_database_export_fails(tmp_path, monkeypatch):
    def failing_export(self, datasets):
        raise ConnectionError("database unreachable")

    monkeypatch.setattr(AMLSimulator, "_export_storage", failing_export)
    monkeypatch.setattr(_utils, "OUTPUTS_DIR", tmp_path)
    monkeypatch.setattr(app_module, "OUTPUTS_DIR", tmp_path)
    client = TestClient(app_module.app)
    response = client.post("/api/simulations/generate", json={})
    assert response.status_code == 200
    body = response.json()
    assert "database unreachable" in body["warning"]
    assert (tmp_path / body["simulation_id"] / "simulation_summary.txt").exists()
    assert client.get("/api/simulations").json()["simulations"] == [body["simulation_id"]]


def test_transaction_explorer_works_from_csv_without_database(client, sim_dir, monkeypatch):
    monkeypatch.setenv("AML_POSTGRES_URI", "postgresql://nobody:nothing@127.0.0.1:1/none")
    body = client.get("/api/transactions/list", params={"sim_id": sim_dir.name, "limit": 5}).json()
    assert body["source"] == "csv" and body["count"] == 5 and body["total"] > 1000
    filtered = client.get("/api/transactions/list", params={"sim_id": sim_dir.name, "country": "DE", "limit": 50}).json()
    assert filtered["rows"] and all("DE" in (r["sender_country"], r["receiver_country"]) for r in filtered["rows"])


def test_filters_come_from_the_data(client, sim_dir):
    options = client.get("/api/transactions/filters", params={"sim_id": sim_dir.name}).json()
    assert "DE" in options["countries"]
    assert "WIRE" not in options["transaction_types"]


def test_behaviour_metrics_are_computed(client, sim_dir):
    devices = client.get("/api/behavior/device-distribution", params={"sim_id": sim_dir.name}).json()["distribution"]
    assert [d["devices"] for d in devices] == ["1", "2", "3", "4+"]
    assert sum(d["count"] for d in devices) > 1000
    comparison = client.get("/api/behavior/customer-comparison", params={"sim_id": sim_dir.name}).json()
    assert comparison["groupA"]["name"] == "Student" and comparison["groupA"]["avg_tx_per_month"] > 0
    assert comparison["groupB"]["accounts"] > 0


def test_drift_uses_the_simulations_own_periods(client, sim_dir):
    periods = client.get("/api/drift/periods", params={"sim_id": sim_dir.name}).json()["periods"]
    assert [(p["start_day"], p["end_day"]) for p in periods] == [(1, 7), (8, 14), (15, 22), (23, 30)]
    amounts = client.get("/api/drift/amounts", params={"sim_id": sim_dir.name}).json()["amounts"]
    assert len(amounts) == 4 and all(a["count"] > 0 for a in amounts)
    assert client.get("/api/drift/amounts", params={"sim_id": sim_dir.name, "period": "nope"}).status_code == 404


def test_validation_is_measured(client, sim_dir):
    summary = client.get("/api/validation/summary", params={"sim_id": sim_dir.name}).json()
    assert summary["total"] == 5 and summary["validation_score"] == round(100 * summary["passed"] / 5, 1)
    assert summary["data_quality"]["tables"] == 15


def test_scenario_inventory_has_real_sizes(client, sim_dir):
    scenarios = client.get("/api/scenarios", params={"sim_id": sim_dir.name}).json()["scenarios"]
    assert scenarios and all(s["participants"] > 0 and s["transactions"] > 0 for s in scenarios)


def test_report_files_are_downloadable_and_whitelisted(client, sim_dir):
    files = client.get("/api/reports/simulation", params={"sim_id": sim_dir.name}).json()["files"]
    assert {"simulation_report.json", "transactions.csv"} <= {f["name"] for f in files}
    response = client.get(f"/api/simulations/{sim_dir.name}/files/simulation_summary.txt")
    assert response.status_code == 200 and "Simulation ID" in response.text
    assert client.get(f"/api/simulations/{sim_dir.name}/files/config.yaml").status_code == 404
    assert client.get(f"/api/simulations/{sim_dir.name}/files/..%2Fconfig.yaml").status_code == 404
