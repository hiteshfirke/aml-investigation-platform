import json

from backend.agents.scoring import scenario_agent


def test_scenario_agent_aggregates_linked_transactions():
    results = scenario_agent(
        [{
            "scenario_id": "SC_1",
            "scenario_type": "structuring",
            "severity": "high",
        }],
        [
            {"scenario_id": "SC_1", "transaction_id": "TX_1"},
            {"scenario_id": "SC_1", "transaction_id": "TX_2"},
        ],
    )
    assert len(results) == 1
    assert results[0]["agent_name"] == "scenario"
    payload = json.loads(results[0]["result_data"])
    assert payload["scenario_type"] == "structuring"
    assert payload["transaction_count"] == 2


def test_scenario_agent_skips_unlinked_scenarios():
    assert scenario_agent([{"scenario_id": "SC_1"}], []) == []
