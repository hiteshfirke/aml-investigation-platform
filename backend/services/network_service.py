from __future__ import annotations

from collections import defaultdict
from typing import Any

from backend.services._utils import read_csv_rows
from backend.services import investigation_service

MAX_COUNTERPARTIES = 20


def _transfers(sim_id: str) -> list[dict[str, str]]:
    return [r for r in read_csv_rows(sim_id, "transactions.csv") if r.get("sender_account_id") and r.get("receiver_account_id")]


def _default_center(sim_id: str) -> str | None:
    """Focus on the account holding the most money in the highest-priority investigation case."""
    cases = investigation_service.list_cases(sim_id)["cases"]
    if not cases:
        return None
    case = investigation_service.get_case(sim_id, cases[0]["case_id"])
    holders = sorted(case["accounts"], key=lambda a: a["amount_held"], reverse=True)
    return holders[0]["account_id"] if holders else None


def get_graph(sim_id: str, center_account: str | None = None) -> dict[str, Any]:
    """Ego network of one account: its transfer counterparties and the devices it used."""
    transfers = _transfers(sim_id)
    center = center_account or _default_center(sim_id)
    if not center:
        return {"center_account": None, "nodes": [], "edges": []}
    if not any(center in (t["sender_account_id"], t["receiver_account_id"]) for t in transfers):
        raise FileNotFoundError(f"account {center} has no transfers in this simulation")

    nodes = {center: {"id": center, "type": "account"}}
    edges: dict[tuple[str, str, str], dict[str, Any]] = {}
    for t in transfers:
        sender, receiver = t["sender_account_id"], t["receiver_account_id"]
        if center not in (sender, receiver):
            continue
        other = receiver if sender == center else sender
        if other not in nodes and len(nodes) > MAX_COUNTERPARTIES:
            continue
        nodes.setdefault(other, {"id": other, "type": "account"})
        edge = edges.setdefault((sender, receiver, "TRANSFER"), {"source": sender, "target": receiver, "type": "TRANSFER", "count": 0, "amount": 0.0})
        edge["count"] += 1
        edge["amount"] = round(edge["amount"] + float(t.get("amount") or 0), 2)
        if sender == center and t.get("device_id"):
            device = t["device_id"]
            nodes.setdefault(device, {"id": device, "type": "device"})
            edges.setdefault((center, device, "USES_DEVICE"), {"source": center, "target": device, "type": "USES_DEVICE"})
    return {"center_account": center, "nodes": list(nodes.values()), "edges": list(edges.values())}


def get_metrics(sim_id: str) -> dict[str, Any]:
    """Structure of the whole account-to-account transfer network."""
    neighbours: dict[str, set[str]] = defaultdict(set)
    links = set()
    for t in _transfers(sim_id):
        a, b = t["sender_account_id"], t["receiver_account_id"]
        links.add((a, b))
        neighbours[a].add(b)
        neighbours[b].add(a)
    accounts = len(neighbours)
    seen: set[str] = set()
    components = []
    for start in neighbours:
        if start in seen:
            continue
        stack, size = [start], 0
        seen.add(start)
        while stack:
            node = stack.pop()
            size += 1
            for nxt in neighbours[node] - seen:
                seen.add(nxt)
                stack.append(nxt)
        components.append(size)
    return {
        "accounts": accounts,
        "transfer_links": len(links),
        "average_counterparties": round(sum(len(n) for n in neighbours.values()) / accounts, 2) if accounts else 0.0,
        "density": round(len(links) / (accounts * (accounts - 1)), 5) if accounts > 1 else 0.0,
        "connected_components": len(components),
        "largest_component": max(components, default=0),
    }


def get_suspicious_structures(sim_id: str) -> dict[str, Any]:
    """Detected laundering structures, grouped by typology (from observable data only)."""
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in investigation_service.list_cases(sim_id)["cases"]:
        grouped[case["typology_label"]].append(case)
    return {"structures": [
        {
            "type": label,
            "count": len(cases),
            "amount_at_risk": round(sum(c["amount_at_risk"] for c in cases), 2),
            "examples": [{"case_id": c["case_id"], "amount_at_risk": c["amount_at_risk"], "accounts": c["account_count"]} for c in cases[:3]],
        }
        for label, cases in sorted(grouped.items(), key=lambda kv: -sum(c["amount_at_risk"] for c in kv[1]))
    ]}
