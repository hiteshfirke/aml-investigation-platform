import copy
import random
import time

import pytest

from live.criminal import PlanError, TYPOLOGIES, build_prompt, ollama_json, plan_scheme, template_scheme, validate_plan
from live.profiles import PatternExample

POOL = [f"ACC{i}" for i in range(8)]
CHANNELS = {"CHEQUE", "INTERNAL", "CARD", "NEFT", "CASH", "RTGS", "CRYPTO"}
HORIZON = 240.0


def good_plan():
    return {
        "typology": "FAN-OUT", "plan_text": "split and spread",
        "steps": [
            {"offset_minutes": 0, "from": "ACC0", "to": "ACC1", "amount_inr": 900000, "channel": "NEFT"},
            {"offset_minutes": 10, "from": "ACC0", "to": "ACC2", "amount_inr": 800000, "channel": "RTGS"},
            {"offset_minutes": 30, "from": "ACC1", "to": "ACC3", "amount_inr": 850000, "channel": "CASH"},
        ],
    }


def example(n_accounts=4, n_steps=6):
    steps = [{"offset_minutes": i * 7, "from_idx": i % n_accounts, "to_idx": (i + 1) % n_accounts,
              "amount_inr": 10000.0 * (i + 1), "channel": "NEFT"} for i in range(n_steps)]
    return PatternExample("CYCLE", steps)


def _mut(f):
    p = copy.deepcopy(good_plan())
    f(p)
    return p


@pytest.mark.parametrize("raw", [
    _mut(lambda p: p["steps"][0].update({"to": "OUTSIDE"})),
    _mut(lambda p: p["steps"][0].update({"amount_inr": 0})),
    _mut(lambda p: p["steps"][0].update({"amount_inr": -5})),
    _mut(lambda p: p["steps"][0].update({"amount_inr": 6e7})),
    _mut(lambda p: p["steps"][0].update({"offset_minutes": HORIZON + 1})),
    _mut(lambda p: p["steps"][0].update({"offset_minutes": -1})),
    _mut(lambda p: p["steps"][0].update({"channel": "TELEPORT"})),
    _mut(lambda p: p.update({"steps": p["steps"][:2]})),
    _mut(lambda p: p.update({"steps": p["steps"] * 25})),
    _mut(lambda p: p.pop("plan_text")),
    _mut(lambda p: p["steps"][0].pop("from")),
    ["not", "a", "dict"],
])
def test_validate_plan_rejects_foreign_accounts_and_bad_amounts(raw):
    with pytest.raises(PlanError):
        validate_plan(raw, set(POOL), HORIZON, CHANNELS)


def test_valid_llm_plan_used():
    s = plan_scheme(lambda prompt: good_plan(), [example()], POOL, None, HORIZON, random.Random(1))
    assert s.source == "llm" and s.typology == "FAN-OUT" and s.scheme_id.startswith("SCH_") and len(s.scheme_id) == 16
    assert [(x.from_account, x.to_account, x.amount_inr) for x in s.steps][0] == ("ACC0", "ACC1", 900000)


def test_retry_once_then_template():
    calls = []

    def bad(prompt):
        calls.append(1)
        return {"nope": 1}

    s = plan_scheme(bad, [example()], POOL, None, HORIZON, random.Random(1))
    assert len(calls) == 2 and s.source == "template"


def test_plan_scheme_falls_back_when_llm_unreachable():
    t = time.time()
    s = plan_scheme(ollama_json, [example()], POOL, None, HORIZON, random.Random(1))
    assert s.source == "template" and time.time() - t < 5


def test_template_scheme_stays_in_horizon_and_pool():
    ex = example(n_accounts=12, n_steps=9)  # more accounts than the pool -> modulo reuse
    s = template_scheme(ex, POOL, HORIZON, random.Random(2))
    assert s.source == "template" and len(s.steps) == 9
    for st, orig in zip(s.steps, ex.steps):
        assert st.from_account in POOL and st.to_account in POOL
        assert 0 <= st.offset_minutes <= HORIZON
        assert 0.85 * orig["amount_inr"] <= st.amount_inr <= 1.15 * orig["amount_inr"]


def test_prompt_contains_examples_pool_and_horizon():
    p = build_prompt([example()], POOL, {"name": "Shellco Ltd"}, HORIZON)
    assert "ACC3" in p and "240" in p and "CYCLE" in p and "Shellco Ltd" in p
    assert all(t in p for t in TYPOLOGIES)


def test_unhashable_account_and_self_payment_are_plan_errors():
    for bad in (["x"], {"a": 1}):
        with pytest.raises(PlanError):
            validate_plan(_mut(lambda p: p["steps"][0].update({"from": bad})), set(POOL), HORIZON, CHANNELS)
    with pytest.raises(PlanError):
        validate_plan(_mut(lambda p: p["steps"][0].update({"to": "ACC0"})), set(POOL), HORIZON, CHANNELS)
    s = plan_scheme(lambda prompt: _mut(lambda p: p["steps"][0].update({"from": ["x"]})), [example()], POOL, None, HORIZON, random.Random(1))
    assert s.source == "template"


def test_empty_pool_or_examples_fail_loud():
    with pytest.raises(ValueError):
        plan_scheme(lambda p: {}, [], POOL, None, HORIZON, random.Random(1))
    with pytest.raises(ValueError):
        plan_scheme(lambda p: {}, [example()], [], None, HORIZON, random.Random(1))
    with pytest.raises(ValueError):
        template_scheme(example(), [], HORIZON, random.Random(1))


def test_template_no_self_loops_prefers_3_steps_and_clamps_amount():
    ex = PatternExample("X", [{"offset_minutes": 0, "from_idx": 0, "to_idx": 4, "amount_inr": 4.9e7, "channel": "NEFT"}] * 3)
    s = template_scheme(ex, POOL[:4], HORIZON, random.Random(1))  # 0 and 4 collide modulo 4
    assert all(x.from_account != x.to_account and x.amount_inr <= 5e7 for x in s.steps)
    two = PatternExample("TWO", example().steps[:2])
    for seed in range(10):
        assert plan_scheme(lambda p: {}, [two, example()], POOL, None, HORIZON, random.Random(seed)).typology == "CYCLE"
    assert plan_scheme(lambda p: {}, [two], POOL, None, HORIZON, random.Random(1)).typology == "TWO"


@pytest.fixture
def trickle_server(monkeypatch):
    import http.server
    import threading

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            try:
                while True:
                    self.wfile.write(b" ")
                    self.wfile.flush()
                    time.sleep(0.2)
            except OSError:
                pass

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("AML_OLLAMA_URL", f"http://127.0.0.1:{srv.server_address[1]}")
    yield
    srv.shutdown()


def test_ollama_json_total_deadline_on_trickling_server(trickle_server):
    from live.criminal import PlannerUnavailable
    t = time.monotonic()
    with pytest.raises(PlannerUnavailable):
        ollama_json("x", timeout_s=1)
    assert time.monotonic() - t < 1.5


def test_plan_scheme_budget_bounds_total_time(trickle_server):
    t = time.monotonic()
    s = plan_scheme(ollama_json, [example()], POOL, None, HORIZON, random.Random(1), budget_s=1)
    assert s.source == "template" and time.monotonic() - t < 2
