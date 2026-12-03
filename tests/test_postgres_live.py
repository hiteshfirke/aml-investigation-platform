"""Round trip through a real PostgreSQL: generate a simulation with export on, then run the agents.

Skipped unless AML_TEST_POSTGRES_URI points to a database the tests may write to.
"""
import os
from pathlib import Path

import pytest
import yaml

from aml_simulator.config import load_config
from aml_simulator.simulator import AMLSimulator
from backend.agents import runner
from backend.services import case_service

URI = os.getenv("AML_TEST_POSTGRES_URI")
pytestmark = pytest.mark.skipif(not URI, reason="AML_TEST_POSTGRES_URI not set")


def test_exported_simulation_can_be_analysed(tmp_path, monkeypatch):
    monkeypatch.undo()  # re-enable the real exporter that conftest disables
    cfg = load_config(Path("config") / "simulation.yaml")
    cfg["storage"]["postgres"].update(enabled=True, uri=URI)
    cfg["storage"]["neo4j"]["enabled"] = False
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.safe_dump(cfg))
    simulator = AMLSimulator(str(config_path))
    simulator.run(str(tmp_path))

    monkeypatch.setenv("AML_POSTGRES_URI", URI)
    monkeypatch.setattr(runner, "_neo4j_metrics", lambda sim_id: {"hotspots": []})
    result = runner.run_agents(simulator.simulation_id)
    assert result["count"] > 0 and "decision" in result["agents"]

    finding = runner.get_agent_results(agent_name="decision", limit=1, sim_id=simulator.simulation_id)["results"][0]
    case = case_service.create_case(simulator.simulation_id, finding["result_id"], run_id=result["run_id"])
    assert case["status"] == "OPEN"
    with pytest.raises(ValueError, match="does not exist"):
        case_service.create_case(simulator.simulation_id, "AR_invented")
    with pytest.raises(ValueError, match="does not exist"):
        case_service.create_case("SIM_other", finding["result_id"])


def test_simulation_missing_from_database_gets_a_clear_error(monkeypatch):
    monkeypatch.setenv("AML_POSTGRES_URI", URI)
    with pytest.raises(RuntimeError, match="not in PostgreSQL"):
        runner.run_agents("SIM_doesnotexist")
