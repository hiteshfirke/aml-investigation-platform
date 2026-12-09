"""Dashboard read routes served from rolling windows over the live schema (batch simulations are gone)."""
import pytest
from fastapi.testclient import TestClient

from backend.app import app
from conftest import needs_db, seed_live

SUMMARY_KEYS = {
    "customers", "accounts", "companies", "merchants", "devices", "ips", "beneficiaries", "transactions",
    "scenarios", "suspicious_transaction_pct", "international_transaction_pct", "night_transaction_pct",
    "average_amount", "median_amount", "amount_95th_percentile", "avg_transactions_per_account_per_day",
    "avg_devices_per_account", "avg_beneficiaries_per_account", "avg_accounts_per_customer",
    "valid_transaction_timestamps_pct", "valid_login_timestamps_pct",
}
PAGE_KEYS = {"count", "total", "offset", "limit", "has_more", "rows"}
CASE_DETAIL_KEYS = {
    "case_id", "typology", "signals", "risk_score", "amount_entered", "amount_at_risk", "roles", "origins",
    "holdings", "holders", "companies", "shared_devices", "start_time", "end_time", "trail",
    "simulation_id", "typology_label", "accounts",
}
# Kept route -> the top-level keys it returned when it served simulations (the frontend reads these).
KEYS = {
    "/api/overview/summary": SUMMARY_KEYS,
    "/api/population/customer-types": {"total", "breakdown"},
    "/api/population/income-distribution": {"bins"},
    "/api/population/age-distribution": {"buckets"},
    "/api/population/geography": {"countries"},
    "/api/customers": {"count", "rows"},
    "/api/transactions": PAGE_KEYS,
    "/api/transactions/list": PAGE_KEYS | {"simulation_id"},
    "/api/transactions/summary": {"total", "total_transactions", "average_amount", "average", "international",
                                  "international_ratio", "suspicious", "suspicious_ratio"},
    "/api/transactions/activity": {"daily"},
    "/api/transactions/types": {"types"},
    "/api/transactions/channels": {"channels"},
    "/api/transactions/domestic-vs-international": {"domestic", "international"},
    "/api/transactions/filters": {"countries", "transaction_types"},
    "/api/behavior/hourly": {"hours"},
    "/api/behavior/device-distribution": {"distribution"},
    "/api/behavior/beneficiary-growth": {"weeks"},
    "/api/behavior/customer-comparison": {"groupA", "groupB", "comparison"},
    "/api/drift/periods": {"periods"},
    "/api/drift/amounts": {"amounts"},
    "/api/drift/channels": {"channels"},
    "/api/drift/international": {"international", "international_ratio"},
    "/api/drift/device-sharing": {"device_sharing", "device_sharing_fraction"},
    "/api/scenarios?reveal=true": {"scenarios"},
    "/api/scenarios/prevalence?reveal=true": {"prevalence"},
    "/api/scenarios/multi-stage?id=S1&reveal=true": {"id", "stages"},
    "/api/networks/graph": {"center_account", "nodes", "edges"},
    "/api/networks/metrics": {"accounts", "transfer_links", "average_counterparties", "density",
                              "connected_components", "largest_component"},
    "/api/networks/suspicious-structures": {"structures"},
    "/api/investigation-cases": {"simulation_id", "total_amount_at_risk", "cases"},
    "/api/investigation-cases/ALT_1": CASE_DETAIL_KEYS,
    "/api/agents/results": {"count", "results"},
    "/api/agents/runs": {"runs"},
    "/api/agents/investigations/decision:HUB": {"finding", "evidence"},
    "/api/cases": {"cases"},
    "/api/health": {"status", "available_simulations"},
}

REMOVED = [
    ("post", "/api/simulations/generate"),
    ("post", "/api/simulations/SIM_x/agents/run"),
    ("get", "/api/simulations"),
    ("get", "/api/simulations/SIM_x/report"),
    ("get", "/api/simulations/SIM_x/files/transactions.csv"),
    ("get", "/api/simulations/SIM_x/transactions/stream"),
    ("get", "/api/simulations/SIM_x/transactions"),
    ("get", "/api/simulations/SIM_x/customers"),
    ("get", "/api/simulations/SIM_x/investigation-cases"),
    ("get", "/api/validation/summary"),
    ("get", "/api/validation/checklist"),
    ("get", "/api/validation/data-quality"),
    ("get", "/api/reports/simulation"),
    ("get", "/api/reports/behavior"),
    ("get", "/api/reports/drift"),
    ("get", "/api/reports/network"),
    ("get", "/api/reports/validation"),
    ("get", "/api/agents/cases"),
]


@pytest.mark.parametrize("method,path", REMOVED)
def test_batch_routes_are_gone(method, path):
    client = TestClient(app)
    response = client.post(path, json={}) if method == "post" else client.get(path)
    assert response.status_code == 404


@needs_db
def test_kept_routes_keep_their_top_level_keys(live_client, engine):
    seed_live(engine)
    for url, keys in KEYS.items():
        r = live_client.get(url + ("&" if "?" in url else "?") + "window=24h")
        assert r.status_code == 200, (url, r.text)
        assert set(r.json()) == keys, url


@needs_db
def test_bad_window_is_rejected(live_client):
    for url in ("/api/overview/summary?window=3d", "/api/transactions/list?window=", "/api/drift/periods?window=1H"):
        assert live_client.get(url).status_code == 422, url


@needs_db
def test_windows_bound_the_transactions(live_client, engine):
    seed_live(engine)
    count = lambda w: live_client.get(f"/api/transactions/summary?window={w}").json()["total"]  # noqa: E731
    assert (count("1h"), count("24h"), count("7d"), count("all")) == (0, 11, 12, 12)
    assert live_client.get("/api/overview/summary").json()["transactions"] == 11  # default window is 24h


@needs_db
def test_population_is_not_windowed(live_client, engine):
    seed_live(engine)
    assert live_client.get("/api/population/customer-types?window=1h").json()["total"] == 4
    types = {b["type"]: b["count"] for b in live_client.get("/api/population/customer-types").json()["breakdown"]}
    assert types == {"employee": 2, "student": 1, "retiree": 1}
    assert live_client.get("/api/customers?limit=2").json()["count"] == 2


@needs_db
def test_transaction_explorer_filters(live_client, engine):
    seed_live(engine)
    body = live_client.get("/api/transactions/list", params={"limit": 5}).json()
    assert body["count"] == 5 and body["total"] == 11 and body["has_more"] and body["simulation_id"] == "live"
    de = live_client.get("/api/transactions/list", params={"country": "DE"}).json()
    assert [r["transaction_id"] for r in de["rows"]] == ["BG0"]
    assert live_client.get("/api/transactions/list", params={"search": "src3"}).json()["total"] == 1
    options = live_client.get("/api/transactions/filters").json()
    assert options == {"countries": ["DE", "IN"], "transaction_types": ["IMPS", "UPI"]}


@needs_db
def test_behaviour_metrics(live_client, engine):
    seed_live(engine)
    devices = live_client.get("/api/behavior/device-distribution").json()["distribution"]
    assert {d["devices"]: d["count"] for d in devices} == {"1": 5, "2": 1, "3": 0, "4+": 0}
    hours = live_client.get("/api/behavior/hourly").json()["hours"]
    assert len(hours) == 24 and sum(h["count"] for h in hours) == 11
    comparison = live_client.get("/api/behavior/customer-comparison").json()
    assert comparison["groupA"]["name"] == "Student" and comparison["groupA"]["accounts"] == 1
    assert comparison["groupB"]["accounts"] == 7 and comparison["groupB"]["avg_tx_per_month"] > 0


@needs_db
def test_drift_periods_are_bank_days(live_client, engine):
    seed_live(engine)
    periods = {p["id"]: p for p in live_client.get("/api/drift/periods?window=7d").json()["periods"]}
    assert {day: p["transactions"] for day, p in periods.items() if p["transactions"]} == {
        "2026-02-27": 1, "2026-03-01": 6, "2026-03-02": 5}
    assert {"transactions_per_day", "mean_amount", "median_amount", "night_share", "top_channel",
            "top_channel_share", "cross_border_share", "device_sharing_fraction"} <= set(periods["2026-02-27"])
    assert periods["2026-03-02"]["top_channel"] == "MOBILE" and periods["2026-03-02"]["mean_amount"] == 90000
    amounts = live_client.get("/api/drift/amounts?window=7d&period=2026-03-02").json()["amounts"]
    assert [a["count"] for a in amounts] == [5]
    assert live_client.get("/api/drift/amounts?period=nope").status_code == 404


@needs_db
def test_scenarios_need_reveal(live_client, engine):
    seed_live(engine)
    for url in ("/api/scenarios", "/api/scenarios/prevalence", "/api/scenarios/multi-stage?id=S1"):
        assert live_client.get(url).status_code == 403, url
    scenarios = live_client.get("/api/scenarios?reveal=true").json()["scenarios"]
    assert [(s["id"], s["participants"], s["transactions"]) for s in scenarios] == [("S1", 6, 5)]
    stages = live_client.get("/api/scenarios/multi-stage?id=S1&reveal=true").json()["stages"]
    assert [s["stage"] for s in stages] == [1, 2, 3, 4, 5]


@needs_db
def test_network_centres_on_the_top_alert(live_client, engine):
    seed_live(engine)
    graph = live_client.get("/api/networks/graph").json()
    assert graph["center_account"] == "HUB" and len(graph["edges"]) == 5
    metrics = live_client.get("/api/networks/metrics").json()
    assert (metrics["accounts"], metrics["transfer_links"], metrics["connected_components"]) == (8, 6, 2)
    assert live_client.get("/api/networks/graph?center_account=NOPE").status_code == 404
    structures = live_client.get("/api/networks/suspicious-structures").json()["structures"]
    assert structures[0]["type"] == "Funnel account" and structures[0]["count"] == 1


@needs_db
def test_drift_emits_every_bank_day_including_quiet_ones(live_client, engine):
    seed_live(engine)
    periods = live_client.get("/api/drift/periods?window=7d").json()["periods"]  # 2026-02-23 12:00 .. 2026-03-02 12:00
    assert [(p["id"], p["transactions"]) for p in periods] == [
        ("2026-02-23", 0), ("2026-02-24", 0), ("2026-02-25", 0), ("2026-02-26", 0), ("2026-02-27", 1),
        ("2026-02-28", 0), ("2026-03-01", 6), ("2026-03-02", 5)]
    quiet = periods[5]
    assert (quiet["mean_amount"], quiet["night_share"], quiet["top_channel"], quiet["device_sharing_fraction"]) == (
        0.0, 0.0, None, 0.0)
    assert [p["start_day"] for p in periods] == list(range(1, 9))
    amounts = live_client.get("/api/drift/amounts?window=7d&period=2026-02-28").json()["amounts"]
    assert amounts == [{"period": "2026-02-28", "count": 0, "mean": 0.0, "median": 0.0, "p95": 0.0}]
    channels = live_client.get("/api/drift/channels?window=7d").json()["channels"]
    assert len(channels) == 8 and channels[5] == {"period": "2026-02-28"}
    assert len(live_client.get("/api/drift/device-sharing?window=7d").json()["device_sharing"]) == 8
