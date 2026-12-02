from backend.agents.scoring import (
    behavior_agent,
    combined_risk_agent,
    graph_agent,
    similarity_agent,
    transaction_agent,
)


def test_transaction_agent_scores_high_value_cross_border_transaction():
    results = transaction_agent([{
        "transaction_id": "TX_1",
        "amount": "120000",
        "sender_country": "IN",
        "receiver_country": "SG",
        "transaction_type": "WIRE",
    }])
    assert len(results) == 1
    assert results[0]["entity_id"] == "TX_1"
    assert '"risk_score":65' in results[0]["result_data"]


def test_transaction_agent_ignores_ground_truth_scenario_id():
    row = {"transaction_id": "TX_1", "amount": "1000", "sender_country": "IN", "receiver_country": "IN", "transaction_type": "UPI"}
    assert transaction_agent([row]) == transaction_agent([{**row, "scenario_id": "SCN_1"}]) == []


def test_behavior_agent_detects_multi_device_account():
    transactions = [
        {"sender_account_id": "ACC_1", "sender_country": country, "device_id": f"DEV_{index}"}
        for index, country in enumerate(["IN", "SG", "AE", "GB"])
    ]
    results = behavior_agent(transactions, [{"account_id": "ACC_1", "success": "false"}] * 2)
    assert results[0]["entity_id"] == "ACC_1"
    assert results[0]["result_type"] == "behavioral_anomaly"


def test_graph_agent_returns_network_hotspots():
    results = graph_agent({"hotspots": [{"entity_type": "Account", "entity_id": "ACC_1", "degree": 5, "neighbors": ["ACC_2"]}]})
    assert results[0]["entity_id"] == "ACC_1"
    assert results[0]["result_type"] == "network_hotspot"


def test_similarity_agent_detects_repeated_route():
    rows = [
        {
            "transaction_id": f"TX_{index}",
            "sender_account_id": "ACC_1",
            "transaction_type": "UPI",
            "sender_country": "IN",
            "receiver_country": "SG",
        }
        for index in range(5)
    ]
    results = similarity_agent(rows)
    assert results[0]["entity_id"] == "ACC_1"
    assert results[0]["result_type"] == "repeated_pattern"


def test_combined_risk_agent_requires_multiple_agents():
    source = [
        {
            "result_id": "AR_1",
            "entity_type": "ACCOUNT",
            "entity_id": "ACC_1",
            "agent_name": "behavior",
            "result_data": '{"risk_score":50}',
        },
        {
            "result_id": "AR_2",
            "entity_type": "Account",
            "entity_id": "ACC_1",
            "agent_name": "graph",
            "result_data": '{"risk_score":80}',
        },
    ]
    results = combined_risk_agent(source)
    assert results[0]["agent_name"] == "decision"
    assert '"risk_score":95' in results[0]["result_data"]
