"""Realism report: generated traffic against the profiles fitted from the real datasets (`Profiles`).

Per metric, score = 100 x (1 - distance): Kolmogorov-Smirnov for distributions (amounts in ln INR, out-degree),
total-variation distance for mixes (hour of day, channel), relative error for the tx/account/day rate.
Overall = mean of the metric scores. Reads `live.transactions` only (source='generator').
"""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp
from sqlalchemy import Connection, text

from live.profiles import Profiles

REF_POINTS = 10_000  # points drawn (evenly in probability) from a profile's quantiles for the KS reference


def _from_quantiles(quantiles: list[float], n: int) -> np.ndarray:
    return np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(quantiles)), quantiles)


def _tv(observed: pd.Series, expected: dict) -> float:
    p = observed / observed.sum()
    total = sum(expected.values())
    return 0.5 * sum(abs(p.get(k, 0.0) - expected.get(k, 0.0) / total) for k in set(p.index) | set(expected))


def _metric(name: str, distance: float, **extra) -> dict:
    return {name: round(float(distance), 4), "score": round(100 * (1 - min(1.0, float(distance))), 1), **extra}


def realism_scores(frame: pd.DataFrame, profiles: Profiles, days: float,
                   target_tx_per_account_day: float = 3.0) -> dict:
    """`frame`: timestamp, sender_account_id, receiver_account_id, channel, amount of the generated traffic."""
    mix = profiles.channel_mix
    total = sum(mix.values())
    ref_amounts = np.concatenate([_from_quantiles(profiles.amount_log_quantiles[c], max(1, round(REF_POINTS * w / total)))
                                  for c, w in mix.items()])
    amounts = np.log(frame["amount"].astype(float).clip(lower=0.01))
    degree = frame.groupby("sender_account_id")["receiver_account_id"].nunique()
    hours = pd.to_datetime(frame["timestamp"]).dt.hour.value_counts()
    rate = len(frame) / max(frame["sender_account_id"].nunique(), 1) / days
    metrics = {
        "amounts": _metric("ks", ks_2samp(amounts, ref_amounts).statistic),
        "hourly": _metric("tv", _tv(hours, dict(enumerate(profiles.hourly_weights)))),
        "channel_mix": _metric("tv", _tv(frame["channel"].value_counts(), mix)),
        "out_degree": _metric("ks", ks_2samp(degree, _from_quantiles(profiles.out_degree_quantiles, REF_POINTS)).statistic),
        "tx_per_account_day": _metric("distance", abs(rate - target_tx_per_account_day) / target_tx_per_account_day,
                                      value=round(rate, 3), target=target_tx_per_account_day),
    }
    note = ("hourly rhythm compared against the default stand-in curve (rhythm_source=default) until SAML-D is "
            "downloaded" if profiles.rhythm_source == "default" else f"hourly rhythm from {profiles.rhythm_source}")
    return {"overall": round(float(np.mean([m["score"] for m in metrics.values()])), 1), "metrics": metrics,
            "rhythm_source": profiles.rhythm_source, "note": note}


def realism_report(conn: Connection, profiles: Profiles, since_bank: datetime, until_bank: datetime | None = None,
                   target_tx_per_account_day: float = 3.0) -> dict:
    frame = pd.read_sql(text(
        "SELECT timestamp, sender_account_id, receiver_account_id, channel, amount FROM live.transactions "
        "WHERE source = 'generator' AND timestamp >= :s" + (" AND timestamp < :u" if until_bank else "")),
        conn, params={"s": since_bank, **({"u": until_bank} if until_bank else {})})
    if frame.empty:
        return {"overall": None, "metrics": {}, "rhythm_source": profiles.rhythm_source, "note": "no traffic"}
    end = until_bank or frame["timestamp"].max()
    days = max((end - since_bank) / timedelta(days=1), 1 / 24)
    return realism_scores(frame, profiles, days, target_tx_per_account_day)
