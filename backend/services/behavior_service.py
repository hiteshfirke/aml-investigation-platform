from typing import Dict, Any

# Minimal stubs for behavior analytics

def hourly(sim_id: str) -> Dict[str, Any]:
    return {"hours": [{"hour": h, "count": (1000 - abs(12-h)*50)} for h in range(24)]}


def device_distribution(sim_id: str) -> Dict[str, Any]:
    return {"devices": [{"type":"mobile","count":70000},{"type":"desktop","count":20000}]}


def beneficiary_growth(sim_id: str) -> Dict[str, Any]:
    return {"growth": [{"period":"2025-01","beneficiaries":1200},{"period":"2025-02","beneficiaries":1500}]}


def customer_comparison(sim_id: str) -> Dict[str, Any]:
    return {"comparison": {"avg_tx_per_customer": 23, "median_tx_per_customer": 5}}
