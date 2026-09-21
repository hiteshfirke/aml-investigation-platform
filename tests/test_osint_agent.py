from backend.agents.scoring import osint_agent


def test_osint_agent_scores_company_indicators():
    results = osint_agent(
        [{
            "company_id": "COMP_1",
            "risk_profile": "high",
            "industry": "cash_intensive",
            "country": "IN",
            "status": "active",
        }],
        [],
    )
    assert len(results) == 1
    assert results[0]["agent_name"] == "osint"
    assert '"risk_score":80' in results[0]["result_data"]


def test_osint_agent_scores_beneficiary_indicators():
    results = osint_agent(
        [],
        [{
            "beneficiary_id": "BEN_1",
            "risk_profile": "elevated",
            "beneficiary_type": "shell_company",
            "country": "AE",
        }],
    )
    assert len(results) == 1
    assert results[0]["entity_type"] == "BENEFICIARY"
