"""Investigation cases, narratives, STR drafts, analyst cases and agent findings over the live schema."""
from datetime import timedelta

import pytest

from backend.agents import llm_investigator as li
from backend.services import investigation_service
from conftest import BANK_NOW, needs_db, seed_live

pytestmark = needs_db


@pytest.fixture
def client(live_client, engine):
    seed_live(engine)
    return live_client


def test_cases_come_from_alerts(client):
    body = client.get("/api/investigation-cases").json()
    assert [c["case_id"] for c in body["cases"]] == ["ALT_1"]
    case = body["cases"][0]
    assert case["typology"] == "funnel_account" and case["typology_label"] == "Funnel account"
    assert case["amount_entered"] == pytest.approx(450000) and case["transfer_count"] == 5
    assert body["total_amount_at_risk"] == pytest.approx(450000)


def test_case_detail_has_trail_roles_and_amounts(client):
    case = client.get("/api/investigation-cases/ALT_1").json()
    accounts = {a["account_id"]: a for a in case["accounts"]}
    assert accounts["HUB"]["role"] == "COLLECTOR"
    assert accounts["HUB"]["amount_in"] == pytest.approx(450000)
    assert len(case["trail"]) == 5 and case["risk_score"] == 95
    assert client.get("/api/investigation-cases/ALT_404").status_code == 404
    assert client.get("/api/investigation-cases/bad id!").status_code == 422


def test_str_draft_download(client):
    response = client.get("/api/investigation-cases/ALT_1/str")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert 'filename="STR_draft_ALT_1.md"' in response.headers["content-disposition"]
    for section in ["Grounds of suspicion", "Accounts involved", "Transactions", "Linked entities", "Action taken"]:
        assert section in response.text
    assert "INR 450,000.00" in response.text and "| HUB | Collector" in response.text


def test_narrative_lives_in_live_investigations(client, engine, monkeypatch):
    base = "/api/investigation-cases/ALT_1"
    assert client.get(f"{base}/narrative").status_code == 404
    created = client.post(f"{base}/narrative", json={}).json()
    assert created["source"] == "template"  # no model reachable in tests
    assert client.get(f"{base}/narrative").json()["case_id"] == "ALT_1"
    assert "Drafted by the LLM Investigator" not in client.get(f"{base}/str").text

    good = {"summary": "Five accounts paid HUB.", "narrative": "SRC0 to SRC4 paid HUB.",
            "key_findings": [{"statement": "HUB collected the funds.", "evidence": ["HUB"]}],
            "recommended_action": "Escalate.", "confidence": "high", "gaps": []}
    monkeypatch.setattr(li, "generate", lambda c: {**good, "source": "llm", "model": li.MODEL,
                                                   "verification": li.verify(good, c), "generated_at": "x"})
    client.post(f"{base}/narrative", json={})
    text = client.get(f"{base}/str").text
    assert "Drafted by the LLM Investigator" in text and "Five accounts paid HUB." in text
    from sqlalchemy import text as sql
    with engine.connect() as c:
        assert c.execute(sql("SELECT count(*) FROM live.investigations WHERE alert_id = 'ALT_1'")).scalar() == 1


def test_analyst_cases_are_keyed_by_alert(client):
    assert client.post("/api/cases", content="{}", headers={"Content-Type": "text/plain"}).status_code == 415
    for bad in ({}, {"alert_id": None}, {"alert_id": 7}, {"alert_id": ["ALT_1"]}):
        assert client.post("/api/cases", json=bad).status_code == 422, bad
    assert client.post("/api/cases", json={"alert_id": "ALT_404"}).status_code == 404
    assert client.post("/api/cases", json={"alert_id": "ALT_1", "notes": {"x": 1}}).status_code == 422
    assert client.post("/api/cases", json={"alert_id": "ALT_1", "priority": "URGENT"}).status_code == 400
    created = client.post("/api/cases", json={"alert_id": "ALT_1", "priority": "HIGH"})
    assert created.status_code == 201 and created.json()["status"] == "OPEN"
    again = client.post("/api/cases", json={"alert_id": "ALT_1"}).json()
    assert again["case_id"] == created.json()["case_id"]  # one case per alert
    case_id = again["case_id"]
    updated = client.patch(f"/api/cases/{case_id}", json={"status": "ESCALATED", "notes": "check KYC"}).json()
    assert (updated["status"], updated["notes"]) == ("ESCALATED", "check KYC")
    assert client.patch(f"/api/cases/{case_id}", json={"status": "NOPE"}).status_code == 400
    for bad in ({"notes": {"x": 1}}, {"assignee": 5}, {"notes": ["a"]}, {"status": ["OPEN"]}):
        assert client.patch(f"/api/cases/{case_id}", json=bad).status_code == 422, bad
    assert client.patch("/api/cases/CASE_missing", json={"status": "OPEN"}).status_code == 404
    assert [c["case_id"] for c in client.get("/api/cases?status=ESCALATED").json()["cases"]] == [case_id]
    assert client.get("/api/cases?status=BOGUS").status_code == 400
    assert client.get("/api/live/alerts/ALT_1").json()["case_id"] == case_id


def test_agent_findings_read_live_scores(client):
    results = client.get("/api/agents/results").json()
    assert results["count"] == 2
    assert {r["result_id"] for r in results["results"]} == {"decision:HUB", "transaction:F0"}
    assert client.get("/api/agents/results?agent=transaction").json()["count"] == 1
    assert client.get("/api/agents/results?window=1h").json()["count"] == 2  # scored 1h before bank now
    by_score = client.get("/api/agents/results?sort=score").json()["results"]
    assert by_score[0]["score"] >= by_score[-1]["score"]
    assert client.get("/api/agents/results?sort=bogus").status_code == 422
    runs = client.get("/api/agents/runs").json()["runs"]
    assert len(runs) == 1 and runs[0]["finding_count"] == 2
    inv = client.get("/api/agents/investigations/decision:HUB").json()
    assert inv["finding"]["entity_id"] == "HUB" and len(inv["evidence"]["transactions"]) == 5
    assert inv["evidence"]["logins"][0]["event_id"] == "L1"
    tx = client.get("/api/agents/investigations/transaction:F0").json()
    assert [t["transaction_id"] for t in tx["evidence"]["transactions"]] == ["F0"]
    assert client.get("/api/agents/investigations/decision:NOPE").status_code == 404
    assert client.get("/api/agents/investigations/garbage").status_code == 404


def test_only_one_generation_per_case_at_a_time(client):
    lock = investigation_service._generation_locks["ALT_1"]
    lock.acquire()
    try:
        assert client.post("/api/investigation-cases/ALT_1/narrative", json={}).status_code == 409
    finally:
        lock.release()
    assert client.post("/api/investigation-cases/ALT_1/narrative", json={}).status_code == 200


def test_case_list_and_detail_agree_and_group_one_schemes_alerts(client, engine):
    from sqlalchemy import text as sql
    with engine.begin() as c:  # a second alerted account in the same funnel: one case, not two
        c.execute(sql("INSERT INTO live.alerts (alert_id, account_id, risk_level, probability, agents, first_seen_bank, "
                      "last_seen_bank) VALUES ('ALT_2', 'SRC0', 'HIGH', 0.6, '[\"transaction\"]', :t, :t)"),
                  {"t": BANK_NOW - timedelta(hours=2)})
    body = client.get("/api/investigation-cases").json()
    assert [(c["case_id"], c["alert_ids"]) for c in body["cases"]] == [("ALT_1", ["ALT_1", "ALT_2"])]
    listed = body["cases"][0]
    detail = client.get("/api/investigation-cases/ALT_1").json()
    for key in ("typology", "typology_label", "risk_score", "amount_entered", "amount_at_risk", "start_time", "end_time"):
        assert listed[key] == detail[key], key
    assert listed["account_count"] == len(detail["accounts"]) == 6
    assert listed["transfer_count"] == len(detail["trail"]) == 5
    assert body["total_amount_at_risk"] == detail["amount_at_risk"]
    structures = client.get("/api/networks/suspicious-structures").json()["structures"]
    assert [(s["count"], s["amount_at_risk"]) for s in structures] == [(1, detail["amount_at_risk"])]


def test_stale_narrative_is_flagged_and_kept_out_of_the_str(client, engine, monkeypatch):
    base = "/api/investigation-cases/ALT_1"
    good = {"summary": "SRC0 paid INR 90,000.00 into HUB.", "narrative": "F0 moved INR 90,000.00 from SRC0 to HUB.",
            "key_findings": [{"statement": "HUB collected the funds.", "evidence": ["F0", "HUB"]}],
            "recommended_action": "Escalate.", "confidence": "high", "gaps": []}
    monkeypatch.setattr(li, "generate", lambda c: {**good, "source": "llm", "model": li.MODEL,
                                                   "verification": li.verify(good, c), "generated_at": "x"})
    client.post(f"{base}/narrative", json={})
    assert client.get(f"{base}/narrative").json()["stale"] is False
    assert "Drafted by the LLM Investigator" in client.get(f"{base}/str").text
    from sqlalchemy import text as sql
    with engine.begin() as c:  # the trail moves on: F0 is no longer part of the case
        c.execute(sql("DELETE FROM live.transactions WHERE transaction_id = 'F0'"))
    saved = client.get(f"{base}/narrative").json()
    assert saved["stale"] is True and saved["verification"]["unknown_ids"] == ["F0"]
    draft = client.get(f"{base}/str").text
    assert "Drafted by the LLM Investigator" not in draft and "SRC0 paid" not in draft
    assert "no longer matches the current case data (stale)" in draft
