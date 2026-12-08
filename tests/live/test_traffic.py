from dataclasses import replace
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from aml_simulator.schema import DATASET_SCHEMA
from live.clock import BankClock
from live.config import LiveConfig
from live.population import bootstrap_population
from live.profiles import load_profiles
from live.traffic import TrafficModel, burst_count, calendar_factor, expected_per_second

PROFILES = load_profiles(Path("models/live_profiles.json"))
FLAT = replace(PROFILES, hourly_weights=[1 / 24] * 24, weekday_weights=[1 / 7] * 7)
CFG = LiveConfig(customers=1_000, accounts=1_300, seed=3)


def test_clock_compression_10x():
    t = [0.0]
    clock = BankClock(datetime(2026, 1, 5), 10, now_fn=lambda: t[0])
    t[0] = 6
    assert (clock.now() - datetime(2026, 1, 5)).total_seconds() == 60
    clock.set_compression(20)
    assert (clock.now() - datetime(2026, 1, 5)).total_seconds() == 60
    t[0] = 12
    assert (clock.now() - datetime(2026, 1, 5)).total_seconds() == 180


def test_calendar_factor():
    assert calendar_factor(datetime(2026, 2, 1, 10)) == 3.0
    assert calendar_factor(datetime(2026, 2, 1, 14)) == 1.0
    assert calendar_factor(datetime(2026, 2, 27)) == 2.0 and calendar_factor(datetime(2026, 2, 28)) == 2.0
    assert calendar_factor(datetime(2026, 2, 10)) == 1.0


def test_expected_rate_for_default_population():
    r = expected_per_second(FLAT, 200_000 * 3, datetime(2026, 2, 10, 12), 10)
    assert r == pytest.approx(69.44, abs=0.1)


def test_burst_count_never_exceeds_max_and_varies():
    rng = np.random.default_rng(0)
    draws = np.array([burst_count(70, rng, 1000) for _ in range(10_000)])
    assert draws.max() <= 1000 and draws.std() > 20 and draws.max() >= 300


def test_generated_rows_follow_payees_and_schema():
    rng = np.random.default_rng(1)
    pop = bootstrap_population(CFG, PROFILES, [], [], rng)
    model = TrafficModel(pop, PROFILES, rng)
    a, b = datetime(2026, 2, 10, 12), datetime(2026, 2, 10, 12, 5)
    txs, logins = model.generate(5_000, a, b)
    assert len(txs) == 5_000 and 1_400 < len(logins) < 1_900
    assert list(txs[0]) == DATASET_SCHEMA["transactions"]
    assert list(logins[0]) == DATASET_SCHEMA["login_events"]
    assert all(a <= t["timestamp"] < b and t["amount"] > 0 for t in txs)
    assert len({t["transaction_id"] for t in txs}) == 5_000
    payees = set(zip(pop["account_payees"]["account_id"], pop["account_payees"]["payee_account_id"]))
    hit = np.mean([(t["sender_account_id"], t["receiver_account_id"]) in payees for t in txs])
    assert hit >= 0.85
    silent = set(pop["accounts"].loc[pop["accounts"]["status"] != "ACTIVE", "account_id"])
    assert not silent & {t["sender_account_id"] for t in txs}


def test_ids_unique_across_model_instances():
    pop = bootstrap_population(CFG, PROFILES, [], [], np.random.default_rng(1))
    a, b = datetime(2026, 2, 10, 12), datetime(2026, 2, 10, 12, 5)
    out = [TrafficModel(pop, PROFILES, np.random.default_rng(i)).generate(300, a, b) for i in (1, 2)]
    for k, col in ((0, "transaction_id"), (1, "event_id")):
        ids = [{r[col] for r in o[k]} for o in out]
        assert not ids[0] & ids[1]
