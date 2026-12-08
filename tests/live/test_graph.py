import os
from datetime import datetime

import pytest

from live.graph import LiveGraph

URI = os.getenv("AML_TEST_NEO4J_URI")
pytestmark = pytest.mark.skipif(not URI, reason="AML_TEST_NEO4J_URI not set")


@pytest.fixture
def graph():
    g = LiveGraph(URI, os.getenv("AML_TEST_NEO4J_USER", "neo4j"), os.environ["AML_TEST_NEO4J_PASSWORD"])
    with g._driver.session(database=g._database) as s:
        s.run("MATCH (n:LiveAccount) DETACH DELETE n").consume()
    yield g
    with g._driver.session(database=g._database) as s:
        s.run("MATCH (n:LiveAccount) DETACH DELETE n").consume()
    g.close()


def _row(a, b, amount, hour):
    return {"sender_account_id": a, "receiver_account_id": b, "amount": amount, "timestamp": datetime(2026, 2, 10, hour)}


def test_update_edges_aggregates_counts(graph):
    graph.update_edges([_row("A", "B", 10.0, 9), _row("A", "B", 5.5, 11)])
    graph.update_edges([_row("A", "B", 1.0, 10)])  # a later batch adds to the same edge
    with graph._driver.session(database=graph._database) as s:
        recs = s.run("MATCH (:LiveAccount {id:'A'})-[r:PAID]->(:LiveAccount {id:'B'}) "
                     "RETURN r.count AS c, r.total AS t, r.last_time AS lt").data()
    assert len(recs) == 1 and recs[0]["c"] == 3 and recs[0]["t"] == pytest.approx(16.5)


def test_metrics_reports_hotspots(graph):
    graph.update_edges([_row("A", x, 1.0, 9) for x in "BCD"])
    m = graph.metrics(["A", "B"])
    assert m["hotspots"] and m["hotspots"][0]["entity_id"] == "A" and m["hotspots"][0]["degree"] == 3
