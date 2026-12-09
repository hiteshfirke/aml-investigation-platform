"""Neo4j side of the live bank: aggregated (:LiveAccount)-[:PAID]->(:LiveAccount) edges and hotspot metrics."""
from __future__ import annotations

import os
from collections import defaultdict

from neo4j import GraphDatabase
from neo4j.exceptions import Neo4jError

_UPSERT = (
    "UNWIND $rows AS x "
    "MERGE (a:LiveAccount {id: x.sender}) MERGE (b:LiveAccount {id: x.receiver}) "
    "MERGE (a)-[r:PAID]->(b) "
    "SET r.count = coalesce(r.count, 0) + x.count, r.total = coalesce(r.total, 0) + x.total, r.last_time = x.last_time")
_HOTSPOTS = (  # graph_agent input shape: {"hotspots": [{entity_type, entity_id, degree, neighbors}]}
    "MATCH (n:LiveAccount)-[r:PAID]->(m:LiveAccount) WHERE n.id IN $ids "
    "WITH n, count(r) AS degree, collect(DISTINCT m.id)[..10] AS neighbors WHERE degree >= 3 "
    "RETURN 'LiveAccount' AS entity_type, n.id AS entity_id, degree, neighbors ORDER BY degree DESC LIMIT 100")


class LiveGraph:
    def __init__(self, uri: str, user: str, password: str, database: str | None = None):
        self._database = database or os.getenv("AML_NEO4J_DATABASE") or "neo4j"
        self._driver = GraphDatabase.driver(uri, auth=(user, password))
        with self._driver.session(database=self._database) as s:
            s.run("CREATE INDEX live_account_id IF NOT EXISTS FOR (a:LiveAccount) ON (a.id)").consume()

    @classmethod
    def from_env(cls) -> "LiveGraph | None":
        uri, password = os.getenv("AML_NEO4J_URI"), os.getenv("AML_NEO4J_PASSWORD")
        if not uri or not password:
            return None
        return cls(uri, os.getenv("AML_NEO4J_USER", "neo4j"), password)

    def update_edges(self, rows: list[dict]) -> None:
        """rows: dicts with sender_account_id, receiver_account_id, amount, timestamp (transaction rows work)."""
        agg: dict[tuple[str, str], dict] = defaultdict(lambda: {"count": 0, "total": 0.0, "last_time": None})
        for r in rows:
            e = agg[(r["sender_account_id"], r["receiver_account_id"])]
            e["count"] += 1
            e["total"] += float(r["amount"])
            if e["last_time"] is None or r["timestamp"] > e["last_time"]:
                e["last_time"] = r["timestamp"]
        if not agg:
            return
        batch = [{"sender": a, "receiver": b, **e} for (a, b), e in agg.items()]
        with self._driver.session(database=self._database) as s:
            s.run(_UPSERT, rows=batch).consume()

    def metrics(self, account_ids: list[str]) -> dict:
        try:
            with self._driver.session(database=self._database) as s:
                return {"hotspots": [r.data() for r in s.run(_HOTSPOTS, ids=list(account_ids))]}
        except (Neo4jError, ExceptionGroup) as exc:
            return {"hotspots": [], "warning": f"Neo4j unavailable: {exc}"}

    def close(self) -> None:
        self._driver.close()
