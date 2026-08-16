from typing import Dict, Any

# Scenario service stubs

def list_scenarios(sim_id: str) -> Dict[str, Any]:
    return {"scenarios": ["money_mule","structuring","circular_transfers"]}


def prevalence(sim_id: str) -> Dict[str, Any]:
    return {"prevalence": {"money_mule": 0.0012, "structuring": 0.0008}}


def multi_stage(sim_id: str) -> Dict[str, Any]:
    return {"multi_stage": []}
