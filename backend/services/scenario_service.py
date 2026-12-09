"""Planted schemes: the live bank's answer key (labels.*). Served only behind reveal=true; agents never read it."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import Engine

from backend.services._live import MAX_ROWS, rows, window_start


def list_scenarios(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    with engine.connect() as c:
        schemes = rows(c, """
            SELECT s.scheme_id AS id, s.typology, s.source, s.start_bank AS start_time,
                   (SELECT count(DISTINCT x) FROM labels.scheme_steps st,
                           LATERAL (VALUES (st.from_account), (st.to_account)) v(x)
                    WHERE st.scheme_id = s.scheme_id AND x IS NOT NULL) AS participants,
                   (SELECT count(*) FROM labels.scheme_steps st WHERE st.scheme_id = s.scheme_id AND st.emitted) AS transactions
            FROM labels.schemes s WHERE coalesce(s.start_bank, s.end_bank) >= :since OR s.start_bank IS NULL
            ORDER BY s.start_bank DESC NULLS LAST, s.scheme_id LIMIT :n""", since=window_start(c, window), n=MAX_ROWS)
    return {"scenarios": [
        {"id": s["id"], "type": (s["typology"] or "unknown").replace("_", " ").title(), "participants": s["participants"],
         "transactions": s["transactions"], "difficulty": None, "source": s["source"], "start_time": s["start_time"]}
        for s in schemes
    ]}


def prevalence(engine: Engine, window: timedelta | None) -> dict[str, Any]:
    with engine.connect() as c:
        counts = rows(c, "SELECT coalesce(typology, 'unknown') AS scenario, count(*) AS count FROM labels.schemes "
                         "WHERE coalesce(start_bank, end_bank) >= :since OR start_bank IS NULL GROUP BY 1 ORDER BY 2 DESC, 1",
                      since=window_start(c, window))
    return {"prevalence": counts}


def multi_stage(engine: Engine, window: timedelta | None, scenario_id: str) -> dict[str, Any]:
    """The scheme's steps in order: who paid whom, how much, and the transaction it produced."""
    with engine.connect() as c:
        steps = rows(c, "SELECT step_no AS stage, scheme_id AS id, due_bank, from_account, to_account, amount, channel, "
                        "emitted, transaction_id FROM labels.scheme_steps WHERE scheme_id = :s ORDER BY step_no LIMIT :n",
                     s=scenario_id, n=MAX_ROWS)
    return {"stages": steps}
