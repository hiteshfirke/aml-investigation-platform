import json
import os
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import text

from live.config import LiveConfig
from live.db import migrate
from live.population import bootstrap_population, ensure_population
from live.profiles import load_profiles

needs_db = pytest.mark.skipif(not os.getenv("AML_TEST_POSTGRES_URI"), reason="AML_TEST_POSTGRES_URI not set")
PROFILES = load_profiles(Path("models/live_profiles.json"))
SANCTIONS = [{"entity_id": f"NK-{i}", "name": f"Sanctioned Person {i}", "kind": "person", "countries": ["ru"],
              "source": "opensanctions", "sanctioned": True} for i in range(500)]
OFFSHORE = [{"entity_id": str(i), "name": f"Offshore Holdings {i} Ltd", "jurisdiction": "Panama",
             "source": "icij", "officers": [], "intermediary": None} for i in range(1500)]
SMALL = LiveConfig(customers=2_000, accounts=2_600, seed=7)


def _pop(cfg=SMALL):
    return bootstrap_population(cfg, PROFILES, SANCTIONS, OFFSHORE, np.random.default_rng(cfg.seed))


def test_counts_and_mean_activity():
    pop = _pop()
    assert len(pop["customers"]) == 2_000 and len(pop["accounts"]) == 2_600
    assert set(pop["accounts"]["customer_id"]) == set(pop["customers"]["customer_id"])
    prof = pd.DataFrame([json.loads(p) for p in pop["accounts"]["profile"]])
    assert abs(prof["activity_per_day"].mean() - SMALL.tx_per_account_day) / SMALL.tx_per_account_day < 0.10
    assert prof["activity_per_day"].between(0.2, 20).all() and not prof["controlled"].any()


def test_payee_weights_sum_to_one_per_account():
    pop = _pop()
    p = pop["account_payees"]
    assert set(p["kind"]) <= {"family", "rent", "utility", "merchant", "employer"}
    assert np.allclose(p.groupby("account_id")["weight"].sum(), 1.0)
    assert p.groupby("account_id").size().max() <= 25
    assert set(p["payee_account_id"]) <= set(pop["accounts"]["account_id"])
    assert (p["account_id"] != p["payee_account_id"]).all()
    assert p["account_id"].nunique() == 2_600 and not p.duplicated(["account_id", "payee_account_id"]).any()


def test_real_entities_share():
    pop = _pop()
    src = pop["companies"]["real_source"].value_counts()
    assert abs(src["opensanctions"] - round(0.002 * 2_600)) <= 1
    assert abs(src["icij"] - round(0.005 * 2_600)) <= 1
    assert set(pop["beneficiaries"]["real_source"].dropna()) == {"opensanctions", "icij"}
    assert not any("sanction" in c.lower() for t in ("beneficiaries", "companies") for c in pop[t].columns)


@needs_db
def test_ensure_population_runs_once(engine):
    migrate(engine)
    cfg = replace(SMALL, customers=300, accounts=400)
    rng = np.random.default_rng(1)
    assert ensure_population(engine, cfg, PROFILES, SANCTIONS, OFFSHORE, rng) == 300
    assert ensure_population(engine, cfg, PROFILES, SANCTIONS, OFFSHORE, rng) == 300
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM live.accounts")).scalar() == 400
        assert c.execute(text("SELECT count(*) FROM live.companies WHERE real_source IS NOT NULL")).scalar() > 0
        assert c.execute(text("SELECT (profile->>'activity_per_day')::float FROM live.accounts LIMIT 1")).scalar() > 0


@pytest.mark.slow
def test_bootstrap_150k_under_60s():
    t = time.perf_counter()
    pop = _pop(LiveConfig(seed=3))
    elapsed = time.perf_counter() - t
    print(f"bootstrap 150k: {elapsed:.1f}s")
    assert len(pop["accounts"]) == 200_000 and elapsed < 60
