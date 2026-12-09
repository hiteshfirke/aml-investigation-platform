"""The account-to-account transfer network in a rolling window."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Any

from sqlalchemy import Engine, text

from backend.services._live import rows, window_start
from backend.services.investigation_service import list_cases

MAX_COUNTERPARTIES = 20
MAX_DEVICES = 20


def get_graph(engine: Engine, window: timedelta | None, center_account: str | None = None) -> dict[str, Any]:
    """Ego network of one account (default: the top alerted account): its biggest counterparties and its devices."""
    with engine.connect() as c:
        since = window_start(c, window)
        center = center_account or c.execute(text(
            "SELECT account_id FROM live.alerts WHERE last_seen_bank >= :since "
            "ORDER BY probability DESC, last_seen_bank DESC, alert_id LIMIT 1"), {"since": since}).scalar()
        if not center:
            return {"center_account": None, "nodes": [], "edges": []}
        edges = rows(c, """
            WITH pairs AS (SELECT sender_account_id AS source, receiver_account_id AS target, count(*) AS count,
                                  round(sum(amount)::numeric, 2)::float AS amount
                           FROM live.transactions WHERE timestamp >= :since
                             AND (sender_account_id = :a OR receiver_account_id = :a)
                             AND sender_account_id IS NOT NULL AND receiver_account_id IS NOT NULL GROUP BY 1, 2),
                 top AS (SELECT CASE WHEN source = :a THEN target ELSE source END AS other FROM pairs
                         GROUP BY 1 ORDER BY sum(amount) DESC, 1 LIMIT :k)
            SELECT source, target, 'TRANSFER' AS type, count, amount FROM pairs
            WHERE (CASE WHEN source = :a THEN target ELSE source END) IN (SELECT other FROM top)
            ORDER BY amount DESC, source, target""", since=since, a=center, k=MAX_COUNTERPARTIES)
        if not edges:
            raise FileNotFoundError(f"account {center} has no transfers in this window")
        devices = rows(c, "SELECT DISTINCT device_id FROM live.transactions WHERE timestamp >= :since "
                          "AND sender_account_id = :a AND device_id IS NOT NULL ORDER BY 1 LIMIT :k",
                       since=since, a=center, k=MAX_DEVICES)
    nodes = {center: {"id": center, "type": "account"}}
    for e in edges:
        for account in (e["source"], e["target"]):
            nodes.setdefault(account, {"id": account, "type": "account"})
    for d in devices:
        nodes.setdefault(d["device_id"], {"id": d["device_id"], "type": "device"})
        edges.append({"source": center, "target": d["device_id"], "type": "USES_DEVICE"})
    return {"center_account": center, "nodes": list(nodes.values()), "edges": edges}


def get_metrics(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    """Structure of the whole transfer network: counts and density in SQL, components by union-find."""
    with engine.connect() as c:
        since = window_start(c, window)
        links = c.execute(text(
            "SELECT count(*) FROM (SELECT DISTINCT sender_account_id, receiver_account_id FROM live.transactions "
            "WHERE timestamp >= :since AND sender_account_id IS NOT NULL AND receiver_account_id IS NOT NULL) x"),
            {"since": since}).scalar()
        # ponytail: streams every undirected account pair through Python (memory ~ accounts); move to
        # Neo4j/graph-data-science if the window ever holds tens of millions of distinct pairs.
        parent: dict[str, str] = {}

        def find(x: str) -> str:
            root = x
            while parent.setdefault(root, root) != root:
                root = parent[root]
            while parent[x] != root:
                parent[x], x = root, parent[x]
            return root

        neighbours: defaultdict[str, int] = defaultdict(int)
        result = c.execution_options(yield_per=50_000).execute(text(
            "SELECT DISTINCT least(sender_account_id, receiver_account_id) AS a, "
            "greatest(sender_account_id, receiver_account_id) AS b FROM live.transactions "
            "WHERE timestamp >= :since AND sender_account_id IS NOT NULL AND receiver_account_id IS NOT NULL "
            "AND sender_account_id <> receiver_account_id"), {"since": since})
        for a, b in result:
            neighbours[a] += 1
            neighbours[b] += 1
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[ra] = rb
    sizes: defaultdict[str, int] = defaultdict(int)
    for account in parent:
        sizes[find(account)] += 1
    accounts = len(parent)
    return {
        "accounts": accounts,
        "transfer_links": links,
        "average_counterparties": round(sum(neighbours.values()) / accounts, 2) if accounts else 0.0,
        "density": round(links / (accounts * (accounts - 1)), 5) if accounts > 1 else 0.0,
        "connected_components": len(sizes),
        "largest_component": max(sizes.values(), default=0),
    }


def get_suspicious_structures(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    """Alerted cases grouped by the typology the decision agent saw (observable data only)."""
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in list_cases(engine, window)["cases"]:
        grouped[case["typology_label"]].append(case)
    return {"structures": [
        {
            "type": label,
            "count": len(cases),
            "amount_at_risk": round(sum(c["amount_at_risk"] for c in cases), 2),
            "examples": [{"case_id": c["case_id"], "amount_at_risk": c["amount_at_risk"], "accounts": c["account_count"]}
                         for c in cases[:3]],
        }
        for label, cases in sorted(grouped.items(), key=lambda kv: -sum(c["amount_at_risk"] for c in kv[1]))
    ]}
