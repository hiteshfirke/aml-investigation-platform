import os
import time
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import text

from live import bank as bank_mod
from live.bank import Bank
from live.config import LiveConfig
from live.criminal import Scheme, Step
from live.db import migrate
from live.population import ensure_population
from live.profiles import load_profiles

pytestmark = pytest.mark.skipif(not os.getenv("AML_TEST_POSTGRES_URI"), reason="AML_TEST_POSTGRES_URI not set")
PROFILES = load_profiles(Path("models/live_profiles.json"))
CFG = LiveConfig(customers=1_000, accounts=1_300, seed=3, archive_dir=None)
BT = datetime(2026, 2, 10, 8)
SANCTIONS = [{"name": f"Sanctioned Person {i}", "countries": ["in"], "source": "opensanctions", "sanctioned": True}
             for i in range(5)]


def _planner(*a):
    raise AssertionError("planner not expected")


@pytest.fixture
def db(engine):
    migrate(engine)
    ensure_population(engine, CFG, PROFILES, SANCTIONS, [], np.random.default_rng(3))
    set_control(engine)
    return engine


def set_control(engine, running=True, bank_time=BT, level="normal"):
    with engine.begin() as c:
        c.execute(text("UPDATE live.bank_control SET running = :r, bank_time = :t, level = :l, compression = 10"),
                  {"r": running, "t": bank_time, "l": level})


def make_bank(engine, planner=_planner):
    return Bank(CFG, engine, None, planner, np.random.default_rng(5), PROFILES)


def scheme(engine, n=3, offsets=None, accounts=None):
    with engine.connect() as c:
        ids = accounts or [r[0] for r in c.execute(text("SELECT account_id FROM live.accounts ORDER BY 1 LIMIT 4"))]
    offsets = offsets or [i * 5 for i in range(n)]
    steps = [Step(o, ids[i % 4], ids[(i + 1) % 4], 1000.0 * (i + 1), "NEFT") for i, o in enumerate(offsets)]
    return Scheme("SCH_test0000001", "CYCLE", steps, "t", "template")


def q(engine, sql):
    with engine.connect() as c:
        return c.execute(text(sql)).all()


def test_tick_writes_batch_and_labels_scheme_steps(db):
    b = make_bank(db)
    b.scheduler.add(scheme(db), BT - timedelta(hours=1))
    stats = b.tick()
    assert stats.scheme_steps == 3 and stats.count >= 3
    assert q(db, "SELECT count(*) FROM live.transactions t JOIN labels.transaction_labels l USING (transaction_id)")[0][0] == 3
    assert q(db, "SELECT count(*) FROM labels.transaction_labels WHERE scheme_id = 'SCH_test0000001'")[0][0] == 3
    assert q(db, "SELECT count(*) FROM labels.account_labels WHERE reason = 'scheme_account'")[0][0] == 4
    assert q(db, "SELECT count(*) FROM labels.scheme_steps WHERE emitted")[0][0] == 3
    assert q(db, "SELECT status FROM labels.schemes")[0][0] == "complete"
    ctl = q(db, "SELECT bank_time, status->>'state' FROM live.bank_control")[0]
    assert ctl[0] > BT and ctl[1] == "running"


def test_paused_bank_writes_nothing(db):
    set_control(db, running=False)
    stats = make_bank(db).tick()
    assert stats.paused_reason == "stopped" and q(db, "SELECT count(*) FROM live.transactions")[0][0] == 0
    assert q(db, "SELECT status->>'state' FROM live.bank_control")[0][0] == "paused"


def test_low_disk_pauses_with_reason(db, monkeypatch):
    monkeypatch.setattr(bank_mod, "_free_disk_gb", lambda *_: 1.0)
    stats = make_bank(db).tick()
    assert stats.paused_reason == "low_disk" and q(db, "SELECT count(*) FROM live.transactions")[0][0] == 0
    assert q(db, "SELECT status->>'paused_reason' FROM live.bank_control")[0][0] == "low_disk"


def test_tick_never_waits_for_planner(db):
    def slow(*a):
        time.sleep(10)
    b = make_bank(db, slow)
    b.start_planner()
    time.sleep(0.2)  # the planner thread is now inside the 10 s call
    t0 = time.monotonic()
    b.tick()
    b.close()
    assert time.monotonic() - t0 < 1.5


def test_planner_scheme_is_scheduled_by_tick(db):
    s = scheme(db)
    b = make_bank(db, lambda pool, shell, horizon: s)
    b.start_planner()
    deadline = time.monotonic() + 5
    while b._ready.empty() and time.monotonic() < deadline:
        time.sleep(0.05)
    b.close()
    b.tick()
    assert q(db, "SELECT count(*) FROM labels.schemes")[0][0] == 1 and b.planner_status == "offline"


def test_restart_resumes_pending_scheme_steps_once(db):
    first = make_bank(db)
    first.scheduler.add(scheme(db, n=4, offsets=[-60, -30, 120, 180]), BT)
    assert first.tick().scheme_steps == 2
    set_control(db, bank_time=BT + timedelta(hours=5))  # time passes while the bank is down
    second = make_bank(db)
    assert len(second.scheduler.due(datetime(2030, 1, 1))) == 2
    assert second.tick().scheme_steps == 2
    assert second.tick().scheme_steps == 0
    rows = q(db, "SELECT t.transaction_id FROM live.transactions t JOIN labels.transaction_labels l USING (transaction_id)")
    assert len(rows) == 4 and len({r[0] for r in rows}) == 4
    assert q(db, "SELECT count(*) FROM labels.scheme_steps WHERE emitted")[0][0] == 4


def test_sanctioned_beneficiary_payment_labels_account(db, monkeypatch):
    monkeypatch.setattr(bank_mod, "BENEFICIARY_SHARE", 1.0)
    monkeypatch.setattr(bank_mod, "burst_count", lambda *a: 300)
    b = make_bank(db)
    assert len(b._sanctioned) >= 1
    b.tick()
    rows = q(db, "SELECT t.sender_account_id, l.account_id FROM live.transactions t "
                 "JOIN labels.real_entities r ON r.entity_id = t.beneficiary_id AND r.real_source = 'opensanctions' "
                 "JOIN labels.account_labels l ON l.account_id = t.sender_account_id "
                 "AND l.reason = 'sanctions_exposure'")
    assert rows


def test_back_pressure_caps_and_counts_dropped(db, monkeypatch):
    monkeypatch.setattr(bank_mod, "burst_count", lambda e, rng, cap: 5_000 if cap > 10**6 else cap)
    cfg = replace(CFG, max_tps=100)
    b = Bank(cfg, db, None, _planner, np.random.default_rng(5), PROFILES)
    b._slow, b._last_tick = True, time.monotonic() - 3
    stats = b.tick()
    assert stats.count == 100 and stats.dropped == 4_900


def test_scheme_ids_match_normal_traffic_shape_and_status_hides_schemes(db):
    import re
    b = make_bank(db)
    b.scheduler.add(scheme(db), BT - timedelta(hours=1))
    b.tick()
    ids = [r[0] for r in q(db, "SELECT transaction_id FROM live.transactions")]
    assert len(ids) >= 3 and all(re.fullmatch(r"LTX_[0-9a-f]{6}_\d{12}", i) for i in ids)
    assert q(db, "SELECT count(*) FROM labels.scheme_steps WHERE transaction_id IS NOT NULL")[0][0] == 3
    status = q(db, "SELECT status::text FROM live.bank_control")[0][0]
    assert "SCH_" not in status and "scheme" not in status


def test_write_failure_is_retried_and_steps_emitted_once(db, monkeypatch):
    real, calls = bank_mod.write_batch, []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        return real(*a, **k)
    monkeypatch.setattr(bank_mod, "write_batch", flaky)
    b = make_bank(db)
    b.scheduler.add(scheme(db), BT - timedelta(hours=1))
    assert b.tick().count == 0
    assert q(db, "SELECT status->>'last_error' FROM live.bank_control")[0][0] == "write failed"
    assert b.tick().scheme_steps == 3 and b.tick().scheme_steps == 0
    assert q(db, "SELECT count(*) FROM labels.scheme_steps WHERE emitted")[0][0] == 3
    assert q(db, "SELECT count(*) FROM live.transactions t JOIN labels.transaction_labels l USING (transaction_id)")[0][0] == 3


def test_step_before_ensured_partitions_does_not_wedge_and_unknown_sender_gets_real_device(db):
    b = make_bank(db)
    ids = [r[0] for r in q(db, "SELECT account_id FROM live.accounts ORDER BY 1 LIMIT 3")]
    s = scheme(db, accounts=["ACC_SHELL", ids[0], ids[1], ids[2]])
    b.scheduler.add(s, BT - timedelta(days=30))  # long before any partition exists
    assert b.tick().scheme_steps == 3
    rows = q(db, "SELECT t.device_id, t.ip_id FROM live.transactions t JOIN labels.transaction_labels l "
                 "USING (transaction_id) WHERE t.sender_account_id = 'ACC_SHELL'")
    assert rows and all(d in {r[0] for r in q(db, "SELECT device_id FROM live.devices")} for d, _ in rows)


def test_scheme_ids_share_prefix_and_interleave_with_normal_ids(db, monkeypatch):
    monkeypatch.setattr(bank_mod, "burst_count", lambda *a: 60)
    b = make_bank(db)
    b.scheduler.add(scheme(db, n=12, offsets=list(range(12))), BT - timedelta(hours=1))
    b.tick()
    ids = {r[0]: r[1] for r in q(db, "SELECT t.transaction_id, l.scheme_id FROM live.transactions t "
                                      "LEFT JOIN labels.transaction_labels l USING (transaction_id)")}
    assert len({i.split("_")[1] for i in ids}) == 1  # one prefix for everything
    seq = sorted((int(i.split("_")[2]), s is not None) for i, s in ids.items())
    assert sum(1 for _, s in seq if s) == 12
    flags = [s for _, s in seq]
    assert flags != sorted(flags) and flags != sorted(flags, reverse=True)  # scheme ids are not a trailing block
    assert len(seq) == 72 and [x for x, _ in seq] == sorted({x for x, _ in seq})


def test_scheme_rows_do_not_take_the_last_ingest_seq_of_each_tick(db, monkeypatch):
    """ingest_seq order is row order: scheme rows must sit at random ranks, not at the end of every tick."""
    monkeypatch.setattr(bank_mod, "burst_count", lambda *a: 40)
    b = make_bank(db)
    ranks = []
    for k in range(4):
        before = q(db, "SELECT coalesce(max(ingest_seq), 0) FROM live.transactions")[0][0]
        sch = scheme(db, n=4, offsets=[0] * 4)
        b.scheduler.add(replace(sch, scheme_id=f"SCH_test000000{k}"), b._bank_time - timedelta(hours=1))
        b.tick()
        rows = q(db, "SELECT l.scheme_id IS NOT NULL FROM live.transactions t LEFT JOIN labels.transaction_labels l "
                     f"USING (transaction_id) WHERE t.ingest_seq > {before} ORDER BY t.ingest_seq")
        assert len(rows) == 44
        ranks += [i for i, (is_scheme,) in enumerate(rows) if is_scheme]
    assert len(ranks) == 16
    assert sum(r >= 40 for r in ranks) < 8  # all-last would put all 16 in the top 4 ranks of their tick


def test_scheme_step_time_is_jittered_inside_tick_window_and_sender_logs_in(db):
    b = make_bank(db)
    b.rng = np.random.default_rng(1)
    b.scheduler.add(scheme(db, n=30, offsets=[0] * 30), BT - timedelta(hours=1))
    frm = b._bank_time
    b.tick()
    ts = [r[0] for r in q(db, "SELECT t.timestamp FROM live.transactions t JOIN labels.transaction_labels l "
                              "USING (transaction_id)")]
    assert len(ts) == 30 and all(frm <= t <= b._bank_time for t in ts)
    assert len({t.microsecond for t in ts}) > 10 and all(t != frm for t in ts)
    senders = {r[0] for r in q(db, "SELECT sender_account_id FROM live.transactions t JOIN labels.transaction_labels l "
                                   "USING (transaction_id)")}
    assert q(db, "SELECT count(*) FROM live.login_events WHERE account_id = ANY(:a)".replace(":a", "ARRAY['"
             + "','".join(senders) + "']"))[0][0] >= 1


def test_null_id_step_from_old_db_row_is_emitted(db):
    b = make_bank(db)
    b.scheduler.add(scheme(db), BT - timedelta(hours=1))
    with db.begin() as c:
        c.execute(text("UPDATE labels.scheme_steps SET transaction_id = NULL, emit_time = NULL"))
    resumed = make_bank(db)
    assert resumed.tick().scheme_steps == 3
    assert q(db, "SELECT count(*) FROM labels.scheme_steps WHERE emitted AND transaction_id IS NOT NULL "
                 "AND emit_time IS NOT NULL")[0][0] == 3


def test_scheme_login_ids_are_not_a_trailing_block(db, monkeypatch):
    monkeypatch.setattr(bank_mod, "burst_count", lambda *a: 90)
    b = make_bank(db)
    s = scheme(db, n=60, offsets=[0] * 60)
    b.scheduler.add(s, BT - timedelta(hours=1))
    b.tick()
    senders = {st.from_account for st in s.steps}
    rows = q(db, "SELECT event_id, account_id FROM live.login_events")
    ranked = sorted(rows, key=lambda r: int(r[0].split("_")[2]))
    mine = [i for i, r in enumerate(ranked) if r[1] in senders]
    assert len(mine) >= 8 and set(mine) != set(range(len(ranked) - len(mine), len(ranked)))


def _stale_step(db, stored_id, ts):
    b = make_bank(db)
    b.scheduler.add(scheme(db), BT - timedelta(hours=1))
    with db.begin() as c:
        c.execute(text("UPDATE labels.scheme_steps SET transaction_id = :t, emit_time = :ts WHERE step_no = 0"),
                  {"t": stored_id, "ts": ts})
    return make_bank(db)  # new session: new prefix, pending steps reloaded


def test_stale_prefix_step_without_row_gets_current_prefix(db):
    b = _stale_step(db, "LTX_aaaaaa_000000000001", BT)
    b.tick()
    assert q(db, "SELECT count(*) FROM live.transactions WHERE transaction_id LIKE 'LTX_aaaaaa_%'")[0][0] == 0
    ids = {r[0].split("_")[1] for r in q(db, "SELECT t.transaction_id FROM live.transactions t "
                                              "JOIN labels.transaction_labels l USING (transaction_id)")}
    assert ids == {b.traffic.prefix}


def test_stale_prefix_step_with_existing_row_keeps_id_exactly_once(db):
    from live.db import ensure_partitions
    ensure_partitions(db, BT.date(), 3)
    with db.begin() as c:
        c.execute(text("INSERT INTO live.transactions (transaction_id, timestamp, sender_account_id, "
                       "receiver_account_id, amount) VALUES ('LTX_aaaaaa_000000000001', :ts, 'x', 'y', 1)"), {"ts": BT})
    b = _stale_step(db, "LTX_aaaaaa_000000000001", BT)
    b.tick()
    assert q(db, "SELECT count(*) FROM live.transactions WHERE transaction_id = 'LTX_aaaaaa_000000000001'")[0][0] == 1
    assert q(db, "SELECT count(*) FROM labels.scheme_steps WHERE emitted")[0][0] == 3


def test_failing_retention_backs_off_and_never_stops_ticks(db, monkeypatch):
    calls = []

    def broken(*a, **k):
        calls.append(1)
        raise OSError("archive dir not writable")

    monkeypatch.setattr(bank_mod, "drop_old_partitions", broken)
    monkeypatch.setattr(bank_mod, "burst_count", lambda *a: 10)
    b = make_bank(db)
    waits = [b.maintain() for _ in range(3)]
    assert waits == [60.0, 120.0, 240.0] and b.maintained_day is None and len(calls) == 3
    assert [b.tick().count for _ in range(3)] == [10, 10, 10]  # the bank keeps emitting; ticks never run retention
    assert len(calls) == 3
    monkeypatch.setattr(bank_mod, "drop_old_partitions", lambda *a, **k: [])
    assert b.maintain() == 60.0 and b.maintained_day == b._bank_time.date() and b.maint_failures == 0


def test_retention_runs_once_per_bank_day(db, monkeypatch):
    calls = []
    monkeypatch.setattr(bank_mod, "drop_old_partitions", lambda engine, before, archive: calls.append(before) or [])
    b = make_bank(db)
    b.maintain()
    b.maintain()
    assert calls == [BT.date() - timedelta(days=CFG.retention_bank_days)]
    b._bank_time += timedelta(days=1)
    b.maintain()
    assert len(calls) == 2
