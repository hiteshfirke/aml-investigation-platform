import os
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from live import db
from live.profiles import Profiles
from live.realism import realism_report, realism_scores
from live.writer import Batch, write_batch

T0 = datetime(2026, 3, 2)
DAYS = 2


def _profiles() -> Profiles:
    return Profiles(
        amount_log_quantiles={"NEFT": np.linspace(5, 10, 101).tolist(), "CARD": np.linspace(3, 7, 101).tolist()},
        hourly_weights=[1 / 24] * 24, weekday_weights=[1 / 7] * 7, ibm_hourly_weights=[1 / 24] * 24,
        ibm_weekday_weights=[1 / 7] * 7, rhythm_source="default", channel_mix={"NEFT": 0.7, "CARD": 0.3},
        out_degree_quantiles=[1.0] * 101, inr_log_shift=0.0, tx_per_account_day=3.0, cross_border_share=0.01,
        high_risk_countries=[], mobile_money_mix=None, sources=["ibm"])


def _traffic(amounts=None, seed=0) -> pd.DataFrame:
    """Traffic drawn from _profiles(): 600 senders x 3 tx/day, each paying one fixed payee."""
    rng = np.random.default_rng(seed)
    senders = np.repeat(np.arange(600), 3 * DAYS)
    n = len(senders)
    chan = rng.choice(["NEFT", "CARD"], n, p=[0.7, 0.3])
    lo, hi = np.where(chan == "NEFT", 5, 3), np.where(chan == "NEFT", 10, 7)
    ts = T0 + pd.to_timedelta(rng.uniform(0, DAYS * 86400, n), unit="s")
    return pd.DataFrame({"timestamp": ts, "sender_account_id": [f"S{s}" for s in senders],
                         "receiver_account_id": [f"R{s}" for s in senders], "channel": chan,
                         "amount": np.exp(rng.uniform(lo, hi)) if amounts is None else amounts(rng, n)})


@pytest.mark.skipif(not os.getenv("AML_TEST_POSTGRES_URI"), reason="AML_TEST_POSTGRES_URI not set")
def test_realism_identical_distribution_scores_near_100(engine):
    db.migrate(engine)
    db.ensure_partitions(engine, T0.date(), DAYS + 1)
    frame = _traffic()
    rows = frame.assign(transaction_id=[f"t{i}" for i in range(len(frame))], currency="INR",
                        timestamp=frame["timestamp"].dt.to_pydatetime()).to_dict("records")
    write_batch(engine, Batch(transactions=rows))
    write_batch(engine, Batch(transactions=[{**rows[0], "transaction_id": "ext", "amount": 1e9}]), source="ingest_api")
    with engine.connect() as c:
        report = realism_report(c, _profiles(), T0, until_bank=T0 + timedelta(days=DAYS))
    assert report["overall"] >= 90, report
    assert all(m["score"] >= 85 for m in report["metrics"].values()), report
    assert report["rhythm_source"] == "default" and "SAML-D" in report["note"]


def test_realism_uniform_amounts_scores_low():
    frame = _traffic(amounts=lambda rng, n: rng.uniform(1, 1e6, n))
    report = realism_scores(frame, _profiles(), days=DAYS)
    assert report["metrics"]["amounts"]["score"] < 60, report
    assert report["metrics"]["channel_mix"]["score"] > 90  # only amounts are off
