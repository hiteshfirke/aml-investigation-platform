import pytest

from aml_simulator.simulator import AMLSimulator


@pytest.fixture(autouse=True)
def no_database_export(monkeypatch):
    """Tests never write to the developer's PostgreSQL or Neo4j.

    config/simulation.yaml enables both exporters; without this, simulation tests
    fail when no database is running and pollute it with test data when one is.
    Exporter logic is covered by its own tests (test_postgres_schema, test_neo4j_exporter).
    """
    monkeypatch.setattr(AMLSimulator, "_export_storage", lambda self, datasets: None)
    # backend.app loads the developer's .env; keep its Neo4j password out of tests.
    monkeypatch.delenv("AML_NEO4J_PASSWORD", raising=False)


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch):
    """Tests never call a real model: a local Ollama on the developer's machine would make
    them slow and non-deterministic. Ollama tests start their own stub server."""
    monkeypatch.setenv("AML_OLLAMA_URL", "http://127.0.0.1:9")
    monkeypatch.delenv("AML_LLM_PROVIDER", raising=False)


# ---------- live bank (PostgreSQL) ----------
import os  # noqa: E402
from datetime import datetime, timedelta  # noqa: E402

from sqlalchemy import create_engine, text  # noqa: E402

LIVE_URI = os.getenv("AML_TEST_POSTGRES_URI")
needs_db = pytest.mark.skipif(not LIVE_URI, reason="AML_TEST_POSTGRES_URI not set")
BANK_NOW = datetime(2026, 3, 2, 12)


def _reset_live(engine):
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS live CASCADE"))
        c.execute(text("DROP SCHEMA IF EXISTS labels CASCADE"))


@pytest.fixture
def engine():
    eng = create_engine(LIVE_URI)
    _reset_live(eng)
    yield eng
    _reset_live(eng)
    eng.dispose()


def seed_live(engine, extra_transactions: int = 0) -> None:
    """A small live bank at bank time BANK_NOW: a funnel into HUB (alerted), background traffic, one
    transfer 3 days old, scores, an alert and its answer-key scheme."""
    from live import db

    db.migrate(engine)
    db.ensure_partitions(engine, (BANK_NOW - timedelta(days=3)).date(), 4)
    t = lambda hours: BANK_NOW - timedelta(hours=hours)  # noqa: E731
    customers = [("C1", "student", 21, 8000, "IN"), ("C2", "employee", 40, 60000, "IN"),
                 ("C3", "employee", 33, 45000, "DE"), ("C4", "retiree", 70, 30000, "IN")]
    accounts = [("HUB", "C1"), ("A1", "C2"), ("A2", "C3"), ("OLD", "C4")] + [(f"SRC{i}", "C2" if i % 2 else "C3") for i in range(5)]
    tx = [(f"F{i}", t(10 - i), f"SRC{i}", "HUB", 90000.0, "IMPS", "MOBILE", "IN", "IN", "D1", None) for i in range(5)]
    tx += [(f"BG{i}", t(20 - i), "A1", "A2", 1000.0 + i, "UPI", "WEB", "IN", "DE" if i == 0 else "IN",
            "D2" if i % 2 else "D1", "B1") for i in range(6)]
    tx += [("OLD1", t(72), "OLD", "A1", 500.0, "UPI", "WEB", "IN", "IN", "D2", None)]
    tx += [(f"X{i}", t(1 + (i % 600) / 100), "A1", "A2", 10.0, "UPI", "WEB", "IN", "IN", "D2", None)
           for i in range(extra_transactions)]
    with engine.begin() as c:
        c.execute(text("UPDATE live.bank_control SET bank_time = :t"), {"t": BANK_NOW})
        c.execute(text("INSERT INTO live.customers (customer_id, customer_type, age, income_monthly, country) "
                       "VALUES (:i, :ty, :a, :inc, :co)"),
                  [{"i": i, "ty": ty, "a": a, "inc": inc, "co": co} for i, ty, a, inc, co in customers])
        c.execute(text("INSERT INTO live.accounts (account_id, customer_id, status) VALUES (:a, :c, 'ACTIVE')"),
                  [{"a": a, "c": cu} for a, cu in accounts])
        c.execute(text("INSERT INTO live.devices (device_id) VALUES ('D1'), ('D2')"))
        c.execute(text("INSERT INTO live.companies (company_id, company_name) VALUES ('CO1', 'Acme')"))
        c.execute(text("INSERT INTO live.beneficiaries (beneficiary_id, account_id) VALUES ('B1', 'A2')"))
        c.execute(text(
            "INSERT INTO live.transactions (transaction_id, timestamp, sender_account_id, receiver_account_id, amount, "
            "currency, transaction_type, channel, sender_country, receiver_country, device_id, beneficiary_id, status) "
            "VALUES (:id, :ts, :s, :r, :amt, 'INR', :ty, :ch, :sc, :rc, :d, :b, 'COMPLETED')"),
            [dict(zip(("id", "ts", "s", "r", "amt", "ty", "ch", "sc", "rc", "d", "b"), row)) for row in tx])
        c.execute(text("INSERT INTO live.login_events (event_id, account_id, timestamp, device_id, success) "
                       "VALUES ('L1', 'HUB', :t, 'D1', true)"), {"t": t(2)})
        c.execute(text(
            "INSERT INTO live.agent_scores (entity_id, agent_name, score, result_data, bank_time) VALUES "
            "('HUB', 'decision', 95, '{\"risk_level\": \"HIGH\", \"typologies\": [\"funnel_account\"]}', :t), "
            "('F0', 'transaction', 80, '{\"probability\": 0.8}', :t)"), {"t": t(1)})
        c.execute(text(
            "INSERT INTO live.alerts (alert_id, account_id, risk_level, probability, agents, first_seen_bank, "
            "last_seen_bank) VALUES ('ALT_1', 'HUB', 'HIGH', 0.95, '[\"scenario\", \"transaction\"]', :f, :l)"),
            {"f": t(5), "l": t(1)})
        c.execute(text("INSERT INTO labels.schemes (scheme_id, typology, source, status, start_bank, end_bank) "
                       "VALUES ('S1', 'funnel_account', 'planner', 'done', :s, :e)"), {"s": t(10), "e": t(6)})
        c.execute(text("INSERT INTO labels.scheme_steps (scheme_id, step_no, due_bank, from_account, to_account, "
                       "amount, emitted, transaction_id) VALUES ('S1', :n, :d, :f, 'HUB', 90000, true, :tx)"),
                  [{"n": i + 1, "d": t(10 - i), "f": f"SRC{i}", "tx": f"F{i}"} for i in range(5)])
        c.execute(text("INSERT INTO labels.account_labels (account_id, reason, scheme_id) VALUES ('HUB', 'scheme', 'S1')"))


@pytest.fixture
def live_client(engine, monkeypatch):
    """The API against the test database (schema migrated, nothing loaded)."""
    import backend.live_api as live_api
    from fastapi.testclient import TestClient
    from live import db
    from backend.app import app

    db.migrate(engine)
    monkeypatch.setattr(live_api, "_engine", lambda: engine)
    return TestClient(app)
