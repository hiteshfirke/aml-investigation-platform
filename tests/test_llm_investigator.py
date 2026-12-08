import csv
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.agents import llm_investigator as li
from backend.services import _utils, investigation_service

CASE = {
    "case_id": "CASE_0001", "typology": "funnel_account", "typology_label": "Funnel account", "risk_score": 92,
    "signals": ["fan_in_5_accounts_48h"], "amount_entered": 450000.0, "amount_at_risk": 450000.0,
    "origins": {f"ACC_{i}": 90000.0 for i in range(5)}, "holdings": {"ACC_hub": 450000.0}, "holders": ["ACC_hub"],
    "companies": [], "shared_devices": {}, "start_time": "2026-07-01T09:00:00", "end_time": "2026-07-01T13:00:00",
    "accounts": [{"account_id": "ACC_hub", "role": "COLLECTOR", "amount_in": 450000.0, "amount_out": 0.0, "amount_held": 450000.0}]
                + [{"account_id": f"ACC_{i}", "role": "ORIGIN", "amount_in": 0.0, "amount_out": 90000.0, "amount_held": 0.0} for i in range(5)],
    "trail": [{"transaction_id": f"TX_{i}", "timestamp": f"2026-07-01T{9 + i:02d}:00:00", "sender": f"ACC_{i}",
               "receiver": "ACC_hub", "amount": 90000.0, "sender_country": "IN", "receiver_country": "IN"} for i in range(5)],
}

GOOD = {
    "summary": "Five accounts each sent INR 90,000.00 to ACC_hub within four hours; INR 450,000.00 remains there.",
    "narrative": "Between 09:00 and 13:00, ACC_0 to ACC_4 each paid ACC_hub, consistent with a funnel account.",
    "key_findings": [{"statement": "ACC_hub received INR 450,000.00 from five accounts.", "evidence": ["TX_0", "TX_1", "ACC_hub"]}],
    "recommended_action": "Escalate and review ACC_hub's KYC records.",
    "confidence": "high",
    "gaps": ["KYC records for ACC_hub"],
}


class FakeClient:
    def __init__(self, output=None, stop_reason="end_turn", error=None):
        self.output, self.stop_reason, self.error, self.calls = output, stop_reason, error, []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(
            stop_reason=self.stop_reason, model=li.MODEL,
            content=[SimpleNamespace(type="text", text=json.dumps(self.output))],
            usage=SimpleNamespace(input_tokens=1200, output_tokens=300),
        )


def test_request_is_grounded_structured_and_has_refusal_fallback():
    client = FakeClient(GOOD)
    li.generate(CASE, client)
    call = client.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_config"]["format"]["schema"] == li.OUTPUT_SCHEMA
    assert call["fallbacks"] == "default" and li.FALLBACK_BETA in call["betas"]
    assert "ACC_hub" not in call["system"]          # case data only in the user message
    assert json.loads(call["messages"][0]["content"])["trail"] == CASE["trail"]


def test_grounded_narrative_is_accepted():
    result = li.generate(CASE, FakeClient(GOOD))
    assert result["source"] == "llm"
    assert result["verification"]["grounded"] and result["verification"]["unknown_ids"] == []
    assert result["verification"]["unmatched_amounts"] == []
    assert result["usage"]["output_tokens"] == 300


def test_invented_id_rejects_the_narrative():
    invented = {**GOOD, "narrative": GOOD["narrative"] + " Funds then moved to ACC_deadbeef."}
    result = li.generate(CASE, FakeClient(invented))
    assert result["source"] == "template" and "rejected" in result["reason"]
    assert result["verification"]["unknown_ids"] == ["ACC_deadbeef"]


def test_live_ids_are_checked_too():
    live_case = {**CASE, "trail": CASE["trail"] + [{**s, "transaction_id": f"LTX_a1b2c3_{i:012d}"}
                                                    for i, s in enumerate(CASE["trail"])]}
    known = {**GOOD, "narrative": GOOD["narrative"] + " See LTX_a1b2c3_000000000001 and ACC_0000042."}
    check = li.verify(known, {**live_case, "accounts": live_case["accounts"] + [{"account_id": "ACC_0000042"}]})
    assert check["grounded"] and check["unknown_ids"] == []
    invented = {**GOOD, "narrative": GOOD["narrative"] + " Then LTX_ffffff_000000000099 moved it on."}
    check = li.verify(invented, live_case)
    assert not check["grounded"] and check["unknown_ids"] == ["LTX_ffffff_000000000099"]
    assert li.ID_PATTERN.findall("TX_1f, ACC_hub, COM_000012, DEV_0000003") == ["TX_1f", "ACC_hub", "COM_000012",
                                                                                "DEV_0000003"]


def test_uncited_finding_rejects_the_narrative():
    uncited = {**GOOD, "key_findings": [{"statement": "Something happened.", "evidence": []}]}
    assert li.generate(CASE, FakeClient(uncited))["source"] == "template"


def test_unknown_amount_is_flagged_not_rejected():
    wrong_amount = {**GOOD, "summary": GOOD["summary"] + " A further INR 77,777.00 moved."}
    result = li.generate(CASE, FakeClient(wrong_amount))
    assert result["source"] == "llm" and result["verification"]["unmatched_amounts"] == ["77,777.00"]


def test_refusal_and_truncation_fall_back():
    assert li.generate(CASE, FakeClient(GOOD, stop_reason="refusal"))["reason"] == "model declined the request"
    assert li.generate(CASE, FakeClient(GOOD, stop_reason="max_tokens"))["source"] == "template"


def test_missing_credentials_fall_back(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    result = li.generate(CASE, provider="anthropic")
    assert result["source"] == "template" and "credentials" in result["reason"]


def test_unrelated_type_error_is_not_swallowed():
    with pytest.raises(TypeError, match="boom"):
        li.generate(CASE, FakeClient(GOOD, error=TypeError("boom")))


@pytest.fixture
def client(tmp_path, monkeypatch):
    sim = tmp_path / "SIM_test"
    sim.mkdir()
    start = datetime(2026, 7, 1, 9)
    rows = [["transaction_id", "timestamp", "sender_account_id", "receiver_account_id", "amount", "sender_country", "receiver_country"]]
    rows += [[f"BG{i}", (start + timedelta(hours=i * 10)).isoformat(), f"BG_S{i}", f"BG_R{i}", 1000 + i, "IN", "IN"] for i in range(400)]
    rows += [[f"F{i}", (start + timedelta(hours=i * 4)).isoformat(), f"SRC{i}", "HUB", 90000, "IN", "IN"] for i in range(5)]
    with (sim / "transactions.csv").open("w", newline="") as f:
        csv.writer(f).writerows(rows)
    (sim / "accounts.csv").write_text("account_id,status\nHUB,ACTIVE\n")
    monkeypatch.setattr(_utils, "OUTPUTS_DIR", tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    investigation_service._cases.cache_clear()
    from backend.app import app
    yield TestClient(app), sim
    investigation_service._cases.cache_clear()


def test_narrative_endpoints_and_str(client, monkeypatch):
    http, sim = client
    base = "/api/simulations/SIM_test/investigation-cases/CASE_0001"
    assert http.get(f"{base}/narrative").status_code == 404
    created = http.post(f"{base}/narrative", json={}).json()
    assert created["source"] == "template"                      # no credentials in tests
    assert http.get(f"{base}/narrative").json()["case_fingerprint"] == created["case_fingerprint"]
    assert "Drafted by the LLM Investigator" not in http.get(f"{base}/str").text

    good = {**GOOD, "key_findings": [{"statement": "HUB collected the funds.", "evidence": ["HUB"]}],
            "summary": "Five accounts paid HUB.", "narrative": "SRC0 to SRC4 paid HUB.",
            "recommended_action": "Escalate and review HUB's KYC records."}  # GOOD's ACC_hub is not in this case
    monkeypatch.setattr(li, "generate", lambda c: {**good, "source": "llm", "model": li.MODEL, "verification": li.verify(good, c), "generated_at": "x"})
    http.post(f"{base}/narrative", json={})
    str_text = http.get(f"{base}/str").text
    assert "Drafted by the LLM Investigator" in str_text and "Five accounts paid HUB." in str_text


def test_saved_narrative_is_ignored_when_the_case_changes(client):
    http, sim = client
    base = "/api/simulations/SIM_test/investigation-cases/CASE_0001"
    http.post(f"{base}/narrative", json={})
    path = sim / "investigations" / "CASE_0001.narrative.json"
    saved = json.loads(path.read_text())
    path.write_text(json.dumps({**saved, "case_fingerprint": "different-case"}))
    assert http.get(f"{base}/narrative").status_code == 404


# ---------- local provider (Ollama) ----------

def ollama_stub(reply=None, status=200):
    """A one-endpoint stand-in for Ollama's /api/chat; records what it was sent."""
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            body = json.dumps(reply or {}).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, received


def ollama_reply(output, done_reason="stop"):
    return {"model": "qwen2.5:14b", "message": {"role": "assistant", "content": json.dumps(output)},
            "done_reason": done_reason, "prompt_eval_count": 2000, "eval_count": 400}


def test_ollama_is_the_default_provider_and_is_grounded(monkeypatch):
    server, received = ollama_stub(ollama_reply(GOOD))
    monkeypatch.setenv("AML_OLLAMA_URL", f"http://127.0.0.1:{server.server_port}")
    try:
        result = li.generate(CASE)
    finally:
        server.shutdown()
    assert result["source"] == "llm" and result["provider"] == "ollama" and result["model"] == "qwen2.5:14b"
    assert result["verification"]["grounded"]
    sent = received[0]
    assert sent["format"] == li.OUTPUT_SCHEMA and sent["options"]["temperature"] == 0 and sent["stream"] is False
    assert sent["messages"][0]["content"] == li.SYSTEM_PROMPT
    assert json.loads(sent["messages"][1]["content"])["trail"] == CASE["trail"]


def test_ollama_invented_id_is_rejected(monkeypatch):
    server, _ = ollama_stub(ollama_reply({**GOOD, "summary": GOOD["summary"] + " See ACC_cafe."}))
    monkeypatch.setenv("AML_OLLAMA_URL", f"http://127.0.0.1:{server.server_port}")
    try:
        result = li.generate(CASE)
    finally:
        server.shutdown()
    assert result["source"] == "template" and result["verification"]["unknown_ids"] == ["ACC_cafe"]


def test_ollama_failures_explain_themselves(monkeypatch):
    assert "start the Ollama app" in li.generate(CASE)["reason"]          # nothing listening
    server, _ = ollama_stub({"error": "model not found"}, status=404)
    monkeypatch.setenv("AML_OLLAMA_URL", f"http://127.0.0.1:{server.server_port}")
    try:
        assert "ollama pull qwen2.5:14b" in li.generate(CASE)["reason"]
    finally:
        server.shutdown()
    server, _ = ollama_stub(ollama_reply(GOOD, done_reason="length"))
    monkeypatch.setenv("AML_OLLAMA_URL", f"http://127.0.0.1:{server.server_port}")
    try:
        assert li.generate(CASE)["reason"] == "model output was cut off"
    finally:
        server.shutdown()


def test_case_too_large_for_local_context_is_refused(monkeypatch):
    monkeypatch.setenv("AML_OLLAMA_NUM_CTX", "512")
    assert "too large" in li.generate(CASE)["reason"]


def test_unknown_provider_is_an_error():
    with pytest.raises(ValueError, match="unknown LLM provider"):
        li.generate(CASE, provider="gpt")


def test_state_changing_requests_must_be_json(client):
    """A cross-site HTML form posts as form-encoded or text/plain without a CORS preflight;
    those must be refused so another website cannot trigger model runs."""
    http, _ = client
    base = "/api/simulations/SIM_test/investigation-cases/CASE_0001"
    assert http.post(f"{base}/narrative").status_code == 415
    assert http.post(f"{base}/narrative", data={"x": "1"}).status_code == 415
    assert http.post(f"{base}/narrative", content=b"{}", headers={"Content-Type": "text/plain"}).status_code == 415
    for path in ["/api/simulations/generate", "/api/simulations/SIM_test/agents/run", "/api/agents/cases"]:
        assert http.post(path).status_code == 415, path
    assert http.patch("/api/agents/cases/C1").status_code == 415


def test_only_one_generation_per_case_at_a_time(client):
    http, _ = client
    lock = investigation_service._generation_locks[("SIM_test", "CASE_0001")]
    lock.acquire()
    try:
        response = http.post("/api/simulations/SIM_test/investigation-cases/CASE_0001/narrative", json={})
        assert response.status_code == 409
    finally:
        lock.release()
    assert http.post("/api/simulations/SIM_test/investigation-cases/CASE_0001/narrative", json={}).status_code == 200
