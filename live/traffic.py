"""Bursty normal-traffic model: rate curve, burst sampling and vectorised transaction generation."""
from __future__ import annotations

import calendar
import json
import secrets
from datetime import datetime

import numpy as np
import pandas as pd

from aml_simulator.schema import DATASET_SCHEMA
from live.profiles import Profiles

_TX_TYPE = {"CARD": "PAYMENT", "CASH": "CASH_WITHDRAWAL", "CHEQUE": "CHEQUE", "CRYPTO": "CRYPTO_TRANSFER"}
_RENT_SHARE = 0.3  # rent as a share of the owner's monthly income


def calendar_factor(t: datetime) -> float:
    if t.day == 1 and 9 <= t.hour < 13:
        return 3.0  # salary credit/spend window
    if t.day >= calendar.monthrange(t.year, t.month)[1] - 1:
        return 2.0  # month-end
    return 1.0


def expected_per_second(profiles: Profiles, total_activity_per_day: float, bank_time: datetime,
                        compression: float) -> float:
    return (total_activity_per_day / 86400 * compression
            * 24 * profiles.hourly_weights[bank_time.hour] * 7 * profiles.weekday_weights[bank_time.weekday()]
            * calendar_factor(bank_time))


def burst_count(expected: float, rng: np.random.Generator, max_tps: int) -> int:
    b = rng.lognormal(0.0, 0.6)
    if rng.random() < 0.01:
        b *= rng.uniform(5, 15)
    return int(min(rng.poisson(expected * b), max_tps))


class TrafficModel:
    def __init__(self, population: dict[str, pd.DataFrame], profiles: Profiles, rng: np.random.Generator,
                 id_prefix: str | None = None):
        self.rng, self.profiles = rng, profiles
        self._prefix = id_prefix or secrets.token_hex(3)  # restart-unique ids without a DB read
        acc = population["accounts"].reset_index(drop=True)
        prof = pd.json_normalize([json.loads(p) for p in acc["profile"]])  # parsed once
        self._ids = acc["account_id"].to_numpy()
        self._country = acc["country"].to_numpy()
        self._act = prof["activity_per_day"].to_numpy(float)
        self._shift = prof["home_hours_shift"].to_numpy(int)
        self._sal_day = prof["salary_day"].fillna(0).to_numpy(int)
        self._rent_day = prof["rent_day"].fillna(0).to_numpy(int)
        self._active = np.flatnonzero(self._act > 0)
        cust = population["customers"].reset_index(drop=True)
        cidx = pd.Series(np.arange(len(cust)), index=cust["customer_id"])
        self._cust_of = cidx.reindex(acc["customer_id"]).to_numpy()
        self._income = cust["income_monthly"].to_numpy(float)[self._cust_of]
        self._city = cust["city"].to_numpy()[self._cust_of]
        self._device = population["devices"]["device_id"].to_numpy()[self._cust_of]  # DEV_i belongs to customer i
        # payees: rows sorted by sender index; each sender's weights sum to 1, so sender k owns cum in [k, k+1)
        pe = population["account_payees"]
        pos = pd.Series(np.arange(len(acc)), index=acc["account_id"])
        pe = pe.assign(s=pos.reindex(pe["account_id"]).to_numpy(), r=pos.reindex(pe["payee_account_id"]).to_numpy())
        pe = pe.sort_values("s", kind="stable", ignore_index=True)
        self._pe_recv, self._pe_kind = pe["r"].to_numpy(), pe["kind"].to_numpy()
        self._pe_start = np.searchsorted(pe["s"].to_numpy(), np.arange(len(acc) + 1))
        self._has_payee = self._pe_start[1:] > self._pe_start[:-1]
        self._pe_cum = np.cumsum(pe["weight"].to_numpy())
        self._pe_base = np.concatenate([[0.0], self._pe_cum])[self._pe_start[:-1]]  # cum before each sender's block
        mix = profiles.channel_mix
        self._channels = np.array(list(mix))
        self._chan_p = np.array(list(mix.values())) / sum(mix.values())
        self._q = {c: np.exp(np.asarray(profiles.amount_log_quantiles[c])) for c in self._channels}
        self._seq = 0
        self._lseq = 0
        self.index = {a: i for i, a in enumerate(self._ids)}  # account_id -> row position

    @property
    def prefix(self) -> str:
        return self._prefix

    def next_id(self) -> str:
        self._seq += 1
        return f"LTX_{self._prefix}_{self._seq - 1:012d}"

    def make_logins(self, s: np.ndarray, bank_from: datetime, bank_to: datetime) -> list[dict]:
        """One LOGIN event per account position in `s`, at a random time in the window, from the account's own device."""
        rng, k = self.rng, len(s)
        span = max(int((np.datetime64(bank_to, "us") - np.datetime64(bank_from, "us")).astype(np.int64)), 1)
        lts = np.datetime64(bank_from, "us") + rng.integers(0, span, k).astype("timedelta64[us]")
        ids = [f"LLG_{self._prefix}_{self._lseq + i:012d}" for i in range(k)]
        self._lseq += k
        return pd.DataFrame({
            "event_id": ids, "account_id": self._ids[s],
            "timestamp": lts.astype(object), "device_id": self._device[s],
            "ip_id": [f"IP_{c}" for c in self._cust_of[s]], "country": self._country[s], "city": self._city[s],
            "event_type": "LOGIN", "success": rng.random(k) < 0.98})[DATASET_SCHEMA["login_events"]].to_dict("records")

    def generate(self, n: int, bank_from: datetime, bank_to: datetime) -> tuple[list[dict], list[dict]]:
        rng = self.rng
        span = (np.datetime64(bank_to, "us") - np.datetime64(bank_from, "us")).astype(np.int64)
        ts = np.datetime64(bank_from, "us") + rng.integers(0, span, n).astype("timedelta64[us]")
        day = pd.DatetimeIndex(ts).day.to_numpy()

        mid = bank_from + (bank_to - bank_from) / 2
        w = self._act[self._active] * np.asarray(self.profiles.hourly_weights)[(mid.hour + self._shift[self._active]) % 24]
        s = self._active[np.searchsorted(np.cumsum(w), rng.random(n) * w.sum(), side="right").clip(0, len(w) - 1)]

        # receiver: a payee with p=0.9 (if the sender has any), else a random account
        recv = rng.integers(0, len(self._ids), n)
        kind = np.full(n, "", dtype=object)
        use = (rng.random(n) < 0.9) & self._has_payee[s]
        u = self._pe_base[s[use]] + rng.random(int(use.sum()))
        j = np.searchsorted(self._pe_cum, u, side="right").clip(self._pe_start[s[use]], self._pe_start[s[use] + 1] - 1)
        recv[use], kind[use] = self._pe_recv[j], self._pe_kind[j]
        recv = np.where(recv == s, (recv + 1) % len(self._ids), recv)  # never self

        chan = self._channels[rng.choice(len(self._channels), n, p=self._chan_p)]
        amount = np.empty(n)
        for c in self._channels:
            m = chan == c
            amount[m] = np.interp(rng.random(int(m.sum())), np.linspace(0, 1, len(self._q[c])), self._q[c])
        salary = (kind == "employer") & (day == self._sal_day[s])
        rent = (kind == "rent") & (day == self._rent_day[s])
        amount[salary] = self._income[s][salary]
        amount[rent] = self._income[s][rent] * _RENT_SHARE
        amount = np.round(np.maximum(amount, 0.01), 2)

        ids = [f"LTX_{self._prefix}_{self._seq + i:012d}" for i in range(n)]
        self._seq += n
        pydt = ts.astype("datetime64[us]").astype(object)
        txs = pd.DataFrame({
            "transaction_id": ids, "timestamp": pydt, "sender_account_id": self._ids[s],
            "receiver_account_id": self._ids[recv], "beneficiary_id": None, "company_id": None, "merchant_id": None,
            "amount": amount, "currency": "INR", "transaction_type": [_TX_TYPE.get(c, "TRANSFER") for c in chan],
            "channel": chan, "sender_country": self._country[s], "receiver_country": self._country[recv],
            "device_id": self._device[s], "ip_id": [f"IP_{c}" for c in self._cust_of[s]], "status": "COMPLETED",
            "reference_transaction_id": None})[DATASET_SCHEMA["transactions"]]

        k = n // 3  # ~1 login per 3 transactions, from the account's own device
        logins = self.make_logins(s[rng.integers(0, n, k)], bank_from, bank_to)
        return txs.to_dict("records"), logins
