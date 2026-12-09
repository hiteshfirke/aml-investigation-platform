"""Live read services: bounded responses, and only the answer-key routes touch labels.*."""
from sqlalchemy import text

from conftest import needs_db, seed_live
from test_dashboard_api import KEYS

pytestmark = needs_db


def _longest_list(value) -> int:
    if isinstance(value, list):
        return max([len(value), *(_longest_list(v) for v in value)])
    if isinstance(value, dict):
        return max([0, *(_longest_list(v) for v in value.values())])
    return 0


def test_no_response_exceeds_5000_rows(live_client, engine):
    seed_live(engine, extra_transactions=6000)
    for url in [*KEYS, "/api/transactions/list?limit=5000", "/api/agents/results?limit=1000"]:
        r = live_client.get(url)
        assert r.status_code == 200, (url, r.text)
        assert _longest_list(r.json()) <= 5000, url
    assert live_client.get("/api/transactions/list?limit=5000").json()["total"] == 6011
    assert live_client.get("/api/transactions/list?limit=5001").status_code == 422


def test_read_routes_work_without_the_answer_key(live_client, engine):
    seed_live(engine)
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA labels CASCADE"))
    for url in KEYS:
        if not url.startswith("/api/scenarios"):
            assert live_client.get(url).status_code == 200, url
