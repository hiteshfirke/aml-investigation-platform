from typing import Dict, Any

# Network service stubs

def get_graph(sim_id: str) -> Dict[str, Any]:
    return {"nodes": [{"id":"account_1","type":"account"},{"id":"device_1","type":"device"}], "edges": [{"source":"account_1","target":"device_1"}]}


def get_metrics(sim_id: str) -> Dict[str, Any]:
    return {"degree_centrality": 0.82, "betweenness": 0.74, "clustering_coefficient": 0.63}


def get_suspicious_structures(sim_id: str) -> Dict[str, Any]:
    return {"money_mules": [{"accounts":18,"shared_devices":4}], "circular": [{"accounts":7,"amount":1800000}]}
