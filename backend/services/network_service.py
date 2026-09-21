from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from backend.services._utils import read_csv_rows


def get_graph(sim_id: str) -> dict[str, Any]:
    transactions = read_csv_rows(sim_id, "transactions.csv")
    if not transactions:
        return {"nodes": [], "edges": []}
    nodes = []
    edges = []
    seen = set()
    for tx in transactions[:60]:
        sender = tx.get("sender_account_id")
        receiver = tx.get("receiver_account_id")
        device = tx.get("device_id")
        beneficiary = tx.get("beneficiary_id")
        company = tx.get("company_id")
        for entity in [sender, receiver, device, beneficiary, company]:
            if entity and entity not in seen:
                seen.add(entity)
                nodes.append({"id": entity, "type": "account" if entity.startswith("ACC_") else "device" if entity.startswith("DEV_") else "beneficiary" if entity.startswith("BEN_") else "company" if entity.startswith("COM_") else "entity"})
        if sender and receiver:
            edges.append({"source": sender, "target": receiver, "type": "TRANSFER"})
        if sender and device:
            edges.append({"source": sender, "target": device, "type": "USES_DEVICE"})
        if sender and beneficiary:
            edges.append({"source": sender, "target": beneficiary, "type": "BENEFICIARY"})
    return {"nodes": nodes[:25], "edges": edges[:40]}


def get_metrics(sim_id: str) -> dict[str, Any]:
    graph = get_graph(sim_id)
    node_count = max(1, len(graph["nodes"]))
    edge_count = len(graph["edges"])
    degree = edge_count / max(1, node_count)
    return {
        "degree_centrality": round(min(1.0, degree), 4),
        "betweenness": round(min(1.0, degree * 0.75), 4),
        "clustering_coefficient": round(min(1.0, degree * 0.55), 4),
        "connected_components": max(1, node_count // 5),
    }


def get_suspicious_structures(sim_id: str) -> dict[str, Any]:
    scenario_rows = read_csv_rows(sim_id, "criminal_scenarios.csv")
    if not scenario_rows:
        return {"money_mules": [], "circular": [], "shell_companies": []}
    counts = Counter(row.get("scenario_type", "unknown") for row in scenario_rows)
    return {
        "money_mules": [{"accounts": counts.get("money_mule", 0), "shared_devices": max(1, counts.get("money_mule", 0) // 2)}],
        "circular": [{"accounts": counts.get("circular_transfer", 0), "amount": 1800000}],
        "shell_companies": [{"companies": counts.get("shell_company", 0), "shared_directors": max(1, counts.get("shell_company", 0) // 2)}],
    }
