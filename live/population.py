"""Vectorised bootstrap of the live bank's customers, accounts, behaviour profiles and regular payees."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from faker import Faker
from sqlalchemy import Engine, text

from live.config import LiveConfig
from live.profiles import Profiles

log = logging.getLogger(__name__)
_SIM_CFG = Path(__file__).resolve().parents[1] / "config" / "simulation.yaml"
_OTHER_COUNTRIES = ["AE", "SG", "GB", "US", "DE"]
_PAYEE_KINDS = ["family", "rent", "utility", "merchant", "employer"]
_PAYEE_P = [0.30, 0.08, 0.17, 0.35, 0.10]
_MAX_PAYEES = 25  # out_degree_quantiles tops out at hub accounts (14k); clip for a retail customer
_INDUSTRIES = ["retail", "logistics", "software", "textiles", "pharma", "construction", "food", "consulting"]
# ICIJ jurisdiction names -> ISO-2; anything unmapped is re-sampled from the synthetic country mix.
_ISO2 = {"panama": "PA", "british virgin islands": "VG", "bahamas": "BS", "seychelles": "SC", "samoa": "WS",
         "niue": "NU", "cayman islands": "KY", "cyprus": "CY", "malta": "MT", "hong kong": "HK",
         "singapore": "SG", "united kingdom": "GB", "jersey": "JE", "isle of man": "IM", "mauritius": "MU",
         "luxembourg": "LU", "liechtenstein": "LI", "switzerland": "CH", "belize": "BZ", "anguilla": "AI",
         "cook islands": "CK", "labuan": "MY", "malaysia": "MY", "india": "IN", "united states": "US",
         "nevada": "US", "delaware": "US", "wyoming": "US", "united arab emirates": "AE", "dubai": "AE",
         "ireland": "IE", "bermuda": "BM", "barbados": "BB", "guernsey": "GG", "gibraltar": "GI",
         "mauritius ": "MU", "bahrain": "BH", "lebanon": "LB", "uruguay": "UY", "costa rica": "CR",
         "new zealand": "NZ", "russia": "RU", "china": "CN", "germany": "DE", "canada": "CA"}
_ISO2_RE = re.compile(r"^[A-Za-z]{2}$")
_TABLE_COLS = {
    "customers": ["customer_id", "customer_type", "age", "occupation", "country", "city", "income_monthly",
                  "customer_since", "risk_profile", "status"],
    "accounts": ["account_id", "customer_id", "account_type", "currency", "country", "opened_at", "closed_at",
                 "status", "initial_balance", "current_balance", "profile"],
    "devices": ["device_id", "device_type", "os", "browser", "device_model", "country", "first_seen", "last_seen",
                "is_emulator", "is_vpn_capable"],
    "companies": ["company_id", "company_name", "industry", "country", "city", "registration_date", "status",
                  "company_type", "risk_profile"],
    "beneficiaries": ["beneficiary_id", "beneficiary_type", "account_id", "company_id", "merchant_id", "country",
                      "created_at", "risk_profile"],
    "account_payees": ["account_id", "payee_account_id", "kind", "weight"],
}
_SCHEMA = {"real_entities": "labels"}
_COLS = {**_TABLE_COLS, "real_entities": ["entity_id", "entity_table", "real_source"]}


def _pick(rng, values, n, p=None):
    return np.asarray(values, dtype=object)[rng.choice(len(values), n, p=p)]


def _dates(rng, n, years: float, now: datetime) -> np.ndarray:
    secs = rng.integers(0, int(years * 365 * 86400), n)
    return (np.datetime64(now, "s") - secs.astype("timedelta64[s]")).astype(str)


def _activity(rng, n: int, mean: float) -> np.ndarray:
    """Lognormal rates rescaled so the clipped (0.2-20) population mean equals `mean`."""
    raw = rng.lognormal(0.0, 0.9, n)
    scale = mean / raw.mean()
    for _ in range(20):
        act = np.clip(raw * scale, 0.2, 20)
        scale *= mean / act.mean()
    return np.clip(raw * scale, 0.2, 20)


def _payees(rng, acc_ids: np.ndarray, quantiles: list[float], active, has_salary, has_rent) -> pd.DataFrame:
    """Regular payees among ACTIVE accounts only (both payers and payees); weights sum to 1 per payer."""
    idx = np.flatnonzero(active)
    m = len(idx)
    if m < 2:
        return pd.DataFrame({"account_id": [], "payee_account_id": [], "kind": [], "weight": []})
    q = np.asarray(quantiles)
    counts = np.clip(q[rng.integers(0, len(q), m)], 1, _MAX_PAYEES).astype(int)
    src = np.repeat(np.arange(m), counts)
    dst = (src + rng.integers(1, m, len(src))) % m  # never self
    kind = _pick(rng, _PAYEE_KINDS, len(src), _PAYEE_P)
    kind[(kind == "employer") & ~has_salary[idx][src]] = "merchant"
    kind[(kind == "rent") & ~has_rent[idx][src]] = "utility"
    df = pd.DataFrame({"account_id": acc_ids[idx][src], "payee_account_id": acc_ids[idx][dst], "kind": kind})
    df = df.drop_duplicates(["account_id", "payee_account_id"], ignore_index=True)
    w = rng.exponential(1.0, len(df)) + 0.05
    df["weight"] = w / pd.Series(w).groupby(df["account_id"]).transform("sum")
    return df


def _iso2(country: str | None, rng, fallback_p) -> str:
    c = (country if isinstance(country, str) else "").strip()  # ICIJ jurisdiction can be NaN
    if _ISO2_RE.match(c):
        return c.upper()
    return _ISO2.get(c.lower()) or str(rng.choice(["IN", *_OTHER_COUNTRIES], p=fallback_p))


def bootstrap_population(cfg: LiveConfig, profiles: Profiles, sanctions: list[dict], offshore: list[dict],
                         rng: np.random.Generator) -> dict[str, pd.DataFrame]:
    pop = yaml.safe_load(_SIM_CFG.read_text())["population"]
    now = datetime(2026, 1, 1)
    fake = Faker("en_IN")
    fake.seed_instance(int(rng.integers(0, 2**31 - 1)))
    cities = sorted({fake.city() for _ in range(400)})

    # customers
    nc, na = cfg.customers, cfg.accounts
    types = list(pop["customer_types"])
    ctype = _pick(rng, types, nc, np.array(list(pop["customer_types"].values())) / sum(pop["customer_types"].values()))
    prof = pop["customer_profiles"]
    lo = lambda k: np.array([prof[t][k][0] for t in ctype], dtype=float)  # noqa: E731
    hi = lambda k: np.array([prof[t][k][1] for t in ctype], dtype=float)  # noqa: E731
    cust = pd.DataFrame({
        "customer_id": [f"CUS_{i:07d}" for i in range(nc)],
        "customer_type": ctype,
        "age": rng.integers(lo("age_range"), hi("age_range")),
        "occupation": [prof[t]["occupation"] for t in ctype],
        "country": _pick(rng, ["IN", *_OTHER_COUNTRIES], nc, [0.97, *[0.006] * 5]),
        "city": _pick(rng, cities, nc),
        "income_monthly": rng.integers(lo("income_range"), hi("income_range")),
        "customer_since": _dates(rng, nc, 8, now),
        "risk_profile": [prof[t]["risk_profile"] for t in ctype],
        "status": [prof[t]["status"] for t in ctype],
    })

    # accounts: every customer has one, the rest go to random customers
    owner = np.concatenate([np.arange(nc), rng.integers(0, nc, na - nc)])
    acc_ids = np.array([f"ACC_{i:07d}" for i in range(na)])
    otype = ctype[owner]
    prefs = pop["account_type_preferences"]
    atype = np.empty(na, dtype=object)
    for t, choices in prefs.items():
        m = otype == t
        atype[m] = _pick(rng, [c.upper() for c in choices], int(m.sum()))
    income = cust["income_monthly"].to_numpy()[owner]
    share = np.where(atype == "SALARY", 0.2, np.where(np.isin(atype, ["BUSINESS", "CURRENT"]), 0.1, 0.05))
    bal = np.round(income * share * rng.uniform(1, 1.5, na), 2)
    states = list(pop["account_state_probabilities"])
    status = _pick(rng, states, na, list(pop["account_state_probabilities"].values()))
    has_salary = (atype == "SALARY") | (otype == "employee")
    has_rent = rng.random(na) < 0.3
    mobile = np.zeros(na, bool) if profiles.mobile_money_mix is None else rng.random(na) < 0.15
    sal_day = rng.integers(1, 29, na)
    rent_day = rng.integers(1, 11, na)
    shift = rng.choice([-2, -1, 0, 0, 0, 0, 1, 2], na)
    active = status == "ACTIVE"
    act = np.zeros(na)  # non-ACTIVE accounts are silent; the mean over ACTIVE ones is cfg.tx_per_account_day
    act[active] = _activity(rng, int(active.sum()), cfg.tx_per_account_day)
    opened = _dates(rng, na, 7, now)
    span = (np.datetime64(now, "s") - opened.astype("datetime64[s]")).astype(np.int64)
    closed = (opened.astype("datetime64[s]") + (span * rng.uniform(0.1, 0.9, na)).astype("timedelta64[s]")).astype(str)
    profile = [json.dumps({"activity_per_day": float(a), "home_hours_shift": int(h),
                           "salary_day": int(s) if hs else None, "rent_day": int(r) if hr else None,
                           "mobile_money": bool(m), "controlled": False})
               for a, h, s, hs, r, hr, m in zip(act, shift, sal_day, has_salary, rent_day, has_rent, mobile)]
    acc = pd.DataFrame({
        "account_id": acc_ids, "customer_id": cust["customer_id"].to_numpy()[owner], "account_type": atype,
        "currency": "INR", "country": cust["country"].to_numpy()[owner], "opened_at": opened,
        "closed_at": np.where(status == "CLOSED", closed, None), "status": status, "initial_balance": bal, "current_balance": bal, "profile": profile,
    })

    # devices: one per customer, mostly mobile
    dev = pd.DataFrame({
        "device_id": [f"DEV_{i:07d}" for i in range(nc)],
        "device_type": _pick(rng, ["MOBILE", "DESKTOP", "TABLET"], nc, [0.8, 0.15, 0.05]),
        "os": _pick(rng, ["Android", "iOS", "Windows", "macOS", "Linux"], nc, [0.6, 0.2, 0.12, 0.06, 0.02]),
        "browser": _pick(rng, ["Chrome", "Safari", "Edge", "Firefox"], nc, [0.6, 0.2, 0.12, 0.08]),
        "device_model": "generic", "country": cust["country"], "first_seen": _dates(rng, nc, 3, now),
        "last_seen": _dates(rng, nc, 0.01, now), "is_emulator": False, "is_vpn_capable": rng.random(nc) < 0.1,
    })

    # companies + beneficiaries: synthetic counterparties and real-name ones, drawn from identical distributions
    n_san = min(round(cfg.sanction_share * na), len(sanctions))
    n_off = min(round(cfg.offshore_share * na), len(offshore))
    n_syn = max(na // 100, 1)
    for name, got, want in (("sanctions", len(sanctions), round(cfg.sanction_share * na)),
                            ("offshore", len(offshore), round(cfg.offshore_share * na))):
        if got < want:
            log.warning("only %d %s entities available for a target of %d", got, name, want)
    fb = [0.8, *[0.04] * 5]
    real = [(s["name"], _iso2((s.get("countries") or [None])[0], rng, fb), "opensanctions") for s in sanctions[:n_san]]
    real += [(o["name"], _iso2(o.get("jurisdiction"), rng, fb), "icij") for o in offshore[:n_off]]
    nco = n_syn + len(real)
    syn_names: set[str] = set()
    while len(syn_names) < n_syn:  # unique, like real company names
        shape = rng.integers(0, 4)
        syn_names.add([f"{fake.first_name()} {fake.last_name()}",
                       f"{fake.first_name()} {fake.last_name()} {fake.company_suffix()}",
                       f"{fake.last_name()} {fake.last_name()} Holdings {fake.company_suffix()}",
                       f"{fake.last_name()} {fake.last_name()} {fake.company_suffix()}"][shape])
    names = np.concatenate([list(syn_names), [r[0] for r in real]])
    country = np.concatenate([_pick(rng, ["IN", *_OTHER_COUNTRIES], n_syn, fb), [r[1] for r in real]])
    perm = rng.permutation(nco)  # shuffle before ids exist so id order carries no provenance
    names, country = names[perm], country[perm]
    ids = np.array([f"COM_{i:06d}" for i in range(nco)])
    bids = np.array([f"BEN_{i:06d}" for i in range(nco)])
    src = np.concatenate([[None] * n_syn, [r[2] for r in real]]).astype(object)[perm]
    is_real = src != None  # noqa: E711
    real_entities = pd.DataFrame({
        "entity_id": np.concatenate([ids[is_real], bids[is_real]]),
        "entity_table": ["companies"] * int(is_real.sum()) + ["beneficiaries"] * int(is_real.sum()),
        "real_source": np.concatenate([src[is_real], src[is_real]])})
    risk = _pick(rng, ["low", "medium", "high"], nco, [0.7, 0.25, 0.05])
    comp = pd.DataFrame({
        "company_id": ids, "company_name": names, "industry": _pick(rng, _INDUSTRIES, nco), "country": country,
        "city": _pick(rng, cities, nco), "registration_date": _dates(rng, nco, 15, now), "status": "active",
        "company_type": _pick(rng, ["private_limited", "llp", "partnership"], nco), "risk_profile": risk,
    })
    ben = pd.DataFrame({
        "beneficiary_id": bids, "beneficiary_type": "company", "account_id": None,
        "company_id": ids, "merchant_id": None, "country": country, "created_at": _dates(rng, nco, 5, now),
        "risk_profile": risk,
    })

    return {"customers": cust, "accounts": acc, "devices": dev, "companies": comp, "beneficiaries": ben,
            "account_payees": _payees(rng, acc_ids, profiles.out_degree_quantiles, active, has_salary, has_rent),
            "real_entities": real_entities}


def _copy(raw, table: str, df: pd.DataFrame) -> None:
    cols = _COLS[table]
    clean = df[cols].astype(object).where(df[cols].notna(), None)
    with raw.cursor() as cur, cur.copy(f"COPY {_SCHEMA.get(table, 'live')}.{table} ({', '.join(cols)}) FROM STDIN") as cp:
        for row in clean.itertuples(index=False, name=None):
            cp.write_row(row)


def ensure_population(engine: Engine, cfg: LiveConfig, profiles: Profiles, sanctions: list[dict],
                      offshore: list[dict], rng: np.random.Generator) -> int:
    with engine.connect() as conn:
        existing = conn.execute(text("SELECT count(*) FROM live.customers")).scalar()
    if existing:
        return int(existing)
    pop = bootstrap_population(cfg, profiles, sanctions, offshore, rng)
    raw = engine.raw_connection()
    try:
        for table in _COLS:
            _copy(raw, table, pop[table])
        raw.commit()
    except BaseException:
        raw.rollback()
        raise
    finally:
        raw.close()
    return len(pop["customers"])
