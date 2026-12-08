import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import backend.live_api as live_api
from backend.app import app
from live.ingest import validate_rows
from live.writer import WriteResult

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from replay_csv import ibm_to_schema  # noqa: E402

NOW = datetime(2026, 12, 9, 12, 0, 0)


def row(**kw):
    base = {"transaction_id": "T1", "timestamp": "2026-12-09T11:00:00", "sender_account_id": "A",
            "receiver_account_id": "B", "amount": 100.5, "currency": "INR", "channel": "UPI"}
    return {**base, **kw}


@pytest.fixture
def client(monkeypatch):
    calls = []
    state = {"dups": 0}

    def fake(engine, batch, source="generator"):
        calls.append((batch, source))
        return WriteResult(len(batch.transactions) - state["dups"], state["dups"], 0.0)

    monkeypatch.setattr(live_api, "write_batch", fake)
    monkeypatch.setattr(live_api, "_engine", lambda: None)
    monkeypatch.setattr(live_api, "bank_now", lambda: NOW)
    c = TestClient(app)
    c.calls, c.state = calls, state
    return c


def test_ingest_accepts_valid_batch(client):
    r = client.post("/api/ingest/transactions", json={"transactions": [row(), row(transaction_id="T2", extra=1)]})
    assert r.status_code == 200 and r.json() == {"accepted": 2, "duplicates": 0}
    batch, source = client.calls[0]
    assert source == "ingest_api" and len(batch.transactions) == 2


def test_ingest_rejects_string_amount_missing_field_future_time(client):
    bad_missing = row(); del bad_missing["channel"]
    rows = [row(amount="100"), row(), bad_missing, row(timestamp="2026-12-12T00:00:00")]
    r = client.post("/api/ingest/transactions", json={"transactions": rows})
    assert r.status_code == 422 and r.json()["accepted"] == 0
    assert [(e["index"], e["field"]) for e in r.json()["errors"]] == [(0, "amount"), (2, "channel"), (3, "timestamp")]
    assert not client.calls


def test_ingest_oversize_413(client):
    r = client.post("/api/ingest/transactions", json={"transactions": [{}] * 5001})
    assert r.status_code == 413 and not client.calls


def test_ingest_duplicates_reported_not_errors(client):
    client.state["dups"] = 2
    r = client.post("/api/ingest/transactions", json={"transactions": [row(), row(transaction_id="T2"), row(transaction_id="T3")]})
    assert r.status_code == 200 and r.json() == {"accepted": 1, "duplicates": 2}


def test_ingest_requires_json(client):
    r = client.post("/api/ingest/transactions", data={"transactions": "x"})
    assert r.status_code == 415


def test_validate_edge_cases():
    bad = [True, float("nan"), float("inf"), -1, 0]
    rows = [row(amount=a) for a in bad] + ["nope", row(timestamp="garbage"), row(currency="USD"),
            row(timestamp="2026-12-09T11:00:00+05:30"), row(timestamp=12)]
    valid, errs = validate_rows(rows, NOW)
    assert len(valid) == 1
    assert [(e["index"], e["field"]) for e in errs] == [(i, "amount") for i in range(5)] + [
        (5, "row"), (6, "timestamp"), (7, "currency"), (9, "timestamp")]
    assert validate_rows([row(currency="USD")], NOW, ("USD",))[1] == []


def test_ibm_row_conversion():
    r = ibm_to_schema("2022/09/01 00:20,010,8000EBD30,012,8000EBD30,3697.34,US Dollar,3697.34,US Dollar,Wire,0".split(","), 7)
    assert r["transaction_id"] == "IBM_000000000007" and r["timestamp"] == "2022-09-01T00:20:00"
    assert r["channel"] == "RTGS" and r["currency"] == "INR" and r["amount"] > 3697
    assert r["sender_account_id"] == "010_8000EBD30"
