import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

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

    monkeypatch.setenv("AML_INGEST_KEY", "test-key")
    monkeypatch.setattr(live_api, "write_batch", fake)
    monkeypatch.setattr(live_api, "_engine", lambda: None)
    monkeypatch.setattr(live_api, "ensure_partition_days", lambda *a, **k: [])
    monkeypatch.setattr(live_api, "bank_now", lambda: NOW)
    c = TestClient(app, headers={"X-Ingest-Key": "test-key"})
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


def test_validate_trust_boundary_cases():
    rows = [row(currency=["INR"]), row(transaction_id=5), row(channel={"a": 1}),
            row(timestamp="9999-12-31T23:59:59-23:59"), row(amount=1e13), row(amount=10**400), row(amount=-10**400), row(sender_account_id="a\x00b"),
            row(receiver_account_id="x" * 129), row(timestamp="2026-12-09T11:00:00\x00"), row(beneficiary_id=[1])]
    valid, errs = validate_rows(rows, NOW)
    assert valid == []
    assert [(e["index"], e["field"]) for e in errs] == [
        (0, "currency"), (1, "transaction_id"), (2, "channel"), (3, "timestamp"), (4, "amount"), (5, "amount"), (6, "amount"),
        (7, "sender_account_id"), (8, "receiver_account_id"), (9, "timestamp"), (10, "beneficiary_id")]


def test_ingest_key_auth(client, monkeypatch):
    body = {"transactions": [row()]}
    assert client.post("/api/ingest/transactions", json=body, headers={"X-Ingest-Key": ""}).status_code == 401
    assert client.post("/api/ingest/transactions", json=body, headers={"X-Ingest-Key": "nope"}).status_code == 401
    assert client.post("/api/ingest/transactions", json=body).status_code == 200
    monkeypatch.delenv("AML_INGEST_KEY")
    r = client.post("/api/ingest/transactions", json=body)
    assert r.status_code == 503 and "AML_INGEST_KEY" in r.json()["detail"]
    monkeypatch.setenv("AML_INGEST_KEY", "")
    assert client.post("/api/ingest/transactions", json=body).status_code == 503


def test_ingest_no_header_is_401(client):
    c = TestClient(app)
    assert c.post("/api/ingest/transactions", json={"transactions": [row()]}).status_code == 401


# ---------- against the real test DB (write_batch, partitions and all) ----------
needs_db = pytest.mark.skipif(not os.getenv("AML_TEST_POSTGRES_URI"), reason="AML_TEST_POSTGRES_URI not set")


@pytest.fixture
def dbclient(engine, monkeypatch):
    from live import db
    db.migrate(engine)  # no partitions at all: ingest must create the ones it needs
    with engine.begin() as c:
        c.execute(text("UPDATE live.bank_control SET bank_time = :t"), {"t": NOW})
    monkeypatch.setenv("AML_INGEST_KEY", "test-key")
    monkeypatch.setattr(live_api, "_engine", lambda: engine)
    return TestClient(app, headers={"X-Ingest-Key": "test-key"})


def _count(engine):
    with engine.connect() as c:
        return c.execute(text("SELECT count(*) FROM live.transactions WHERE source = 'ingest_api'")).scalar()


@needs_db
def test_ingest_creates_partitions_for_in_range_days(dbclient, engine):
    rows = [row(), row(transaction_id="T2", timestamp="2026-11-30T09:00:00"),  # 9 bank days back, no partition yet
            row(transaction_id="T3", timestamp="2026-12-10T08:00:00")]  # within the 1-day look-ahead
    r = dbclient.post("/api/ingest/transactions", json={"transactions": rows})
    assert r.status_code == 200 and r.json() == {"accepted": 3, "duplicates": 0}
    assert _count(engine) == 3


@needs_db
def test_ingest_rejects_rows_older_than_retention_with_422_not_500(dbclient, engine):
    r = dbclient.post("/api/ingest/transactions", json={"transactions": [
        row(), row(transaction_id="OLD", timestamp="2022-09-01T00:20:00")]})
    assert r.status_code == 422
    err = r.json()["errors"]
    assert [(e["index"], e["field"]) for e in err] == [(1, "timestamp")] and "retention" in err[0]["message"]
    assert _count(engine) == 0


@needs_db
def test_ingest_db_failure_is_503_without_internals(dbclient, monkeypatch):
    from sqlalchemy.exc import OperationalError

    def down(*a, **k):
        raise OperationalError("SELECT secret_dsn", {}, Exception("password=hunter2 host=db.internal"))

    monkeypatch.setattr(live_api, "write_batch", down)
    r = dbclient.post("/api/ingest/transactions", json={"transactions": [row()]})
    assert r.status_code == 503 and r.json() == {"detail": "database unavailable; retry later"}
    assert "Retry-After" in r.headers


@needs_db
def test_ingest_refuses_while_disk_is_low(dbclient, engine, monkeypatch):
    monkeypatch.setattr(live_api, "free_disk_gb", lambda *a: 1.0)
    r = dbclient.post("/api/ingest/transactions", json={"transactions": [row()]})
    assert r.status_code == 503 and "low disk" in r.json()["detail"] and _count(engine) == 0


@needs_db
def test_ibm_replay_with_shift_to_now_lands_in_the_bank(dbclient, engine, monkeypatch, tmp_path):
    import replay_csv

    csv_path = tmp_path / "ibm.csv"
    csv_path.write_text(
        "Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,Amount Paid,"
        "Payment Currency,Payment Format,Is Laundering\n"
        "2022/08/20 10:00,010,8000EBD30,012,8000EBD31,9.00,US Dollar,9.00,US Dollar,Wire,0\n"  # too old after shift
        "2022/09/01 00:20,010,8000EBD30,012,8000EBD31,3697.34,US Dollar,3697.34,US Dollar,Wire,0\n"
        "2022/09/01 00:25,011,8000F4580,013,8000F5340,100.00,US Dollar,100.00,US Dollar,Cheque,0\n"
        "2022/09/02 12:00,012,8000EBD31,010,8000EBD30,50.00,Euro,50.00,Euro,ACH,0\n"
        "2022/09/10 23:59,013,8000F5340,011,8000F4580,20.00,US Dollar,20.00,US Dollar,Credit Card,0\n")
    monkeypatch.setenv("AML_INGEST_KEY", "test-key")
    monkeypatch.setattr(replay_csv.httpx, "get", lambda url, **kw: dbclient.get(url.split("8000", 1)[1]))
    monkeypatch.setattr(replay_csv.httpx, "post", lambda url, **kw: dbclient.post(
        url.split("8000", 1)[1], json=kw["json"], headers=kw["headers"]))
    monkeypatch.setattr(sys, "argv", ["replay_csv", str(csv_path), "--shift-to-now", "--rate", "1e9"])
    replay_csv.main()
    with engine.connect() as c:
        ts = [r[0] for r in c.execute(text("SELECT timestamp FROM live.transactions ORDER BY timestamp"))]
    assert len(ts) == 4 and ts[-1] == NOW  # newest row lands at bank now, offsets kept, the oldest skipped
    assert ts[-1] - ts[0] == datetime(2022, 9, 10, 23, 59) - datetime(2022, 9, 1, 0, 20)


@needs_db
def test_replay_without_shift_reports_the_retention_error(dbclient, monkeypatch, tmp_path, capsys):
    import replay_csv

    csv_path = tmp_path / "ibm.csv"
    csv_path.write_text("h1,h2,h3,h4,h5,h6,h7,h8,h9,h10,h11\n"
                        "2022/09/01 00:20,010,8000EBD30,012,8000EBD31,1.0,US Dollar,1.0,US Dollar,Wire,0\n")
    monkeypatch.setenv("AML_INGEST_KEY", "test-key")
    monkeypatch.setattr(replay_csv.httpx, "post", lambda url, **kw: dbclient.post(
        url.split("8000", 1)[1], json=kw["json"], headers=kw["headers"]))
    monkeypatch.setattr(sys, "argv", ["replay_csv", str(csv_path), "--rate", "1e9"])
    with pytest.raises(SystemExit, match="--shift-to-now"):
        replay_csv.main()
