import asyncio
import json
import os
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import backend.live_api as live_api
from backend.app import app
from backend.services._live import parse_window
from live import db

needs_db = pytest.mark.skipif(not os.getenv("AML_TEST_POSTGRES_URI"), reason="AML_TEST_POSTGRES_URI not set")
T0 = datetime(2026, 3, 2, 12)


def test_parse_window_values():
    assert parse_window("1h") == timedelta(hours=1)
    assert parse_window("24h") == timedelta(hours=24)
    assert parse_window("7d") == timedelta(days=7)
    assert parse_window("all") is None
    for bad in ("", "2h", "24", "-1h", "1H"):
        with pytest.raises(ValueError):
            parse_window(bad)


@pytest.fixture
def client(engine, monkeypatch):
    db.migrate(engine)
    monkeypatch.setattr(live_api, "_engine", lambda: engine)
    return TestClient(app)


@needs_db
def test_put_control_validates_level_and_compression(client, engine):
    json_h = {"Content-Type": "application/json"}
    assert client.put("/api/live/control", content="{}", headers={"Content-Type": "text/plain"}).status_code == 415
    for bad in ({"level": "extreme"}, {"compression": 0}, {"compression": 61}, {"running": "maybe"},
                {"compression": True}, {"bogus": 1}):
        assert client.put("/api/live/control", json=bad, headers=json_h).status_code == 422, bad
    r = client.put("/api/live/control", json={"running": True, "level": "crime_wave", "compression": 30})
    assert r.status_code == 200 and (r.json()["running"], r.json()["level"], r.json()["compression"]) == (True, "crime_wave", 30)
    r = client.put("/api/live/control", json={"level": "off"})  # subset keeps the rest
    assert (r.json()["running"], r.json()["level"], r.json()["compression"]) == (True, "off", 30)
    assert client.get("/api/live/control").json()["level"] == "off"


@needs_db
def test_stream_emits_tick_event_then_stops_on_disconnect(engine):
    db.migrate(engine)
    db.ensure_partitions(engine, T0.date(), 1)
    with engine.begin() as c:
        c.execute(text("INSERT INTO live.transactions (transaction_id, timestamp, sender_account_id, "
                       "receiver_account_id, amount, currency, status) VALUES ('t1', :t, 'A', 'B', 10, 'INR', 'COMPLETED')"),
                  {"t": T0})

    class Req:
        calls = 0

        async def is_disconnected(self):
            Req.calls += 1
            return Req.calls > 1  # connected for the first event, then gone

    async def read():
        return [chunk async for chunk in live_api.stream_events(Req(), engine, interval=0.01)]

    chunks = asyncio.run(asyncio.wait_for(read(), 10))
    assert len(chunks) == 1 and chunks[0].startswith("event: tick\n")
    data = json.loads(chunks[0].split("data: ", 1)[1])
    assert {"bank_time", "tps", "volume_inr", "recent", "worker_lag_s", "bank_status", "planner"} <= set(data)
    assert [t["transaction_id"] for t in data["recent"]] == ["t1"]


@needs_db
def test_stream_alert_events_only_for_new_alerts(engine):
    db.migrate(engine)
    ins = ("INSERT INTO live.alerts (alert_id, account_id, risk_level, probability, agents, first_seen_bank, last_seen_bank) "
           "VALUES (:i, :a, 'HIGH', 0.9, '[]', :t, :t)")
    with engine.begin() as c:
        c.execute(text(ins), {"i": "ALT_old", "a": "X", "t": T0})
    cur: dict = {}
    assert live_api._tick_state(engine, cur)[1] == []  # pre-existing alert is history
    assert live_api._tick_state(engine, cur)[1] == []
    with engine.begin() as c:
        c.execute(text(ins), {"i": "ALT_new", "a": "Y", "t": T0})
    assert [a["alert_id"] for a in live_api._tick_state(engine, cur)[1]] == ["ALT_new"]
    assert live_api._tick_state(engine, cur)[1] == []


@needs_db
def test_schemes_hidden_without_reveal(client):
    for url in ("/api/live/schemes", "/api/live/schemes/S1", "/api/live/schemes/nope?reveal=false"):
        assert client.get(url).status_code == 403
    assert client.get("/api/live/schemes?reveal=true").json() == []
    assert client.get("/api/live/schemes/S1?reveal=true").status_code == 404
    assert client.get("/api/live/schemes/bad id!?reveal=true").status_code == 422


@needs_db
def test_alert_detail_and_validation(client, engine):
    with engine.begin() as c:
        c.execute(text("INSERT INTO live.alerts (alert_id, account_id, risk_level, probability, agents, first_seen_bank, "
                       "last_seen_bank) VALUES ('ALT_1', 'A', 'HIGH', 0.9, '[\"ml\"]', :t, :t)"), {"t": T0})
        c.execute(text("INSERT INTO live.agent_scores (entity_id, agent_name, score, result_data, bank_time) "
                       "VALUES ('A', 'decision', 90, '{}', :t)"), {"t": T0})
    d = client.get("/api/live/alerts/ALT_1").json()
    assert d["alert_id"] == "ALT_1" and d["scores"][0]["agent_name"] == "decision" and d["investigation"] is None
    assert client.get("/api/live/alerts/ALT_404").status_code == 404
    assert client.get("/api/live/alerts/bad id!").status_code == 422
    assert [a["alert_id"] for a in client.get("/api/live/alerts?status=open&limit=100000").json()] == ["ALT_1"]
    assert client.get("/api/live/alerts?status=closed").json() == []


@needs_db
def test_endpoints_on_empty_live_schema(client):
    migrated = [
        "/api/overview/summary", "/api/population/customer-types", "/api/population/income-distribution",
        "/api/population/age-distribution", "/api/population/geography", "/api/customers", "/api/transactions",
        "/api/transactions/list", "/api/transactions/summary", "/api/transactions/activity", "/api/transactions/types",
        "/api/transactions/channels", "/api/transactions/domestic-vs-international", "/api/transactions/filters",
        "/api/behavior/hourly", "/api/behavior/device-distribution", "/api/behavior/beneficiary-growth",
        "/api/behavior/customer-comparison", "/api/drift/periods", "/api/drift/amounts", "/api/drift/channels",
        "/api/drift/international", "/api/drift/device-sharing", "/api/scenarios?reveal=true",
        "/api/scenarios/prevalence?reveal=true", "/api/scenarios/multi-stage?id=S1&reveal=true",
        "/api/networks/graph", "/api/networks/metrics", "/api/networks/suspicious-structures",
        "/api/investigation-cases", "/api/agents/results", "/api/agents/runs", "/api/cases",
    ]
    for url in ("/api/live/control", "/api/live/alerts", "/api/live/scorecard?window=24h",
                "/api/live/scorecard?window=all", "/api/live/realism?window=24h", "/api/live/schemes?reveal=true",
                *migrated, *(u + ("&" if "?" in u else "?") + "window=all" for u in migrated)):
        r = client.get(url)
        assert r.status_code == 200, (url, r.text)
    assert client.get("/api/overview/summary").json()["transactions"] == 0
    assert client.get("/api/transactions/list").json()["rows"] == []
    assert client.get("/api/networks/graph").json() == {"center_account": None, "nodes": [], "edges": []}
    assert client.get("/api/investigation-cases").json()["cases"] == []
    assert client.get("/api/live/scorecard?window=3d").status_code == 422
    assert client.get("/api/live/realism?window=3d").status_code == 422
    assert client.get("/api/live/scorecard?window=24h").json()["accounts"] == 0


@needs_db
def test_realism_uses_the_configured_tx_per_account_day_target(client, monkeypatch):
    from live.config import load_live_config
    seen = {}

    def fake(conn, profiles, since, target_tx_per_account_day):
        seen["target"] = target_tx_per_account_day
        return {"overall": 1}

    monkeypatch.setattr(live_api, "realism_report", fake)
    assert client.get("/api/live/realism?window=24h").status_code == 200
    assert seen["target"] == load_live_config().tx_per_account_day == 3.0


@needs_db
def test_api_engine_caps_statement_time(monkeypatch):
    from sqlalchemy.exc import OperationalError

    from live.config import LiveConfig
    monkeypatch.setenv("AML_POSTGRES_URI", os.environ["AML_TEST_POSTGRES_URI"])
    live_api._engine.cache_clear()
    try:
        with live_api._engine().connect() as c:
            assert c.execute(text("SHOW statement_timeout")).scalar() == "15s"
    finally:
        live_api._engine().dispose()
        live_api._engine.cache_clear()
    eng = db.make_engine(LiveConfig(postgres_uri=os.environ["AML_TEST_POSTGRES_URI"]), statement_timeout_s=0.2)
    with eng.connect() as c, pytest.raises(OperationalError, match="statement timeout"):
        c.execute(text("SELECT pg_sleep(2)"))
    eng.dispose()


@needs_db
def test_closing_a_case_closes_its_alert(client, engine):
    with engine.begin() as c:
        c.execute(text("INSERT INTO live.alerts (alert_id, account_id, risk_level, probability, agents, "
                       "first_seen_bank, last_seen_bank) VALUES ('ALT_1', 'A', 'HIGH', 0.9, '[]', :t, :t)"), {"t": T0})
    case = client.post("/api/cases", json={"alert_id": "ALT_1"}).json()
    assert client.patch(f"/api/cases/{case['case_id']}", json={"status": "INVESTIGATING"}).status_code == 200
    with engine.connect() as c:
        assert c.execute(text("SELECT status FROM live.alerts")).scalar() == "open"
    assert client.patch(f"/api/cases/{case['case_id']}", json={"status": "CLOSED"}).status_code == 200
    with engine.connect() as c:
        assert c.execute(text("SELECT status FROM live.alerts")).scalar() == "closed"
