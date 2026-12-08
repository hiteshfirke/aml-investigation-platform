"""Behaviour profiles fitted from real AML datasets (IBM mandatory; SAML-D, PaySim optional)."""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

USD_TO_INR = 83.0
INR_SCALE = 1.0  # extra multiplier on to_inr; distribution-level rescale to INR_TARGET_MEDIAN happens in build_profiles
INR_TARGET_MEDIAN = 1_500.0
USD_RATES = {  # currency name (lower-case) -> USD per unit
    "australian dollar": 0.66, "bitcoin": 60000.0, "brazil real": 0.20, "canadian dollar": 0.73,
    "euro": 1.08, "mexican peso": 0.055, "ruble": 0.011, "rupee": 0.012, "saudi riyal": 0.267,
    "shekel": 0.27, "swiss franc": 1.10, "uk pound": 1.27, "us dollar": 1.0, "yen": 0.0067, "yuan": 0.14,
    # SAML-D spellings
    "uk pounds": 1.27, "dirham": 0.272, "naira": 0.00065, "turkish lira": 0.03,
    "pakistani rupee": 0.0036, "moroccan dirham": 0.10, "indian rupee": 0.012,  # full public SAML-D set
}
IBM_CHANNELS = {"ACH": "NEFT", "Wire": "RTGS", "Credit Card": "CARD", "Cheque": "CHEQUE",
                "Cash": "CASH", "Reinvestment": "INTERNAL", "Bitcoin": "CRYPTO"}
SAML_CHANNELS = {"Credit card": "CARD", "Debit card": "CARD", "Cash Deposit": "CASH", "Cash Withdrawal": "CASH",
                 "ACH": "NEFT", "Cross-border": "RTGS", "Cheque": "CHEQUE"}
# ASSUMPTION: stand-in retail-payment rhythm used until SAML-D is downloaded (IBM's own
# rhythm is a synthetic artifact: flat hours, data-start spike). Relative weights, normalised below.
_H = [1, 0.5, 0.4, 0.4, 0.5, 1, 2, 4, 6, 8, 9, 10, 10, 9, 8, 7, 7, 8, 9, 9, 8, 6, 3, 1.5]
DEFAULT_HOURLY_WEIGHTS = [v / sum(_H) for v in _H]
_W = [1, 1, 1, 1, 1, 1, 0.6]  # Mon..Sun
DEFAULT_WEEKDAY_WEIGHTS = [v / sum(_W) for v in _W]
_QS = np.linspace(0, 1, 101)


def to_inr(amount: float, currency: str) -> float:
    rate = USD_RATES.get(currency.strip().lower())
    if rate is None:
        raise ValueError(f"unknown currency: {currency!r}")
    return float(amount) * rate * USD_TO_INR * INR_SCALE


@dataclass
class Profiles:
    amount_log_quantiles: dict[str, list[float]]
    hourly_weights: list[float]  # what traffic consumes (SAML-D or default; never IBM)
    weekday_weights: list[float]
    ibm_hourly_weights: list[float]  # IBM-measured, kept for the record
    ibm_weekday_weights: list[float]
    rhythm_source: str  # "saml_d" | "default"
    channel_mix: dict[str, float]
    out_degree_quantiles: list[float]
    inr_log_shift: float
    tx_per_account_day: float
    cross_border_share: float
    high_risk_countries: list[str]
    mobile_money_mix: dict[str, float] | None
    sources: list[str]


@dataclass
class PatternExample:
    typology: str
    steps: list[dict]


def _inr_series(amounts: pd.Series, currencies: pd.Series) -> np.ndarray:
    rates = currencies.str.strip().str.lower().map(USD_RATES)
    if rates.isna().any():
        raise ValueError(f"unknown currency: {currencies[rates.isna()].iloc[0]!r}")
    return (amounts.astype(float) * rates * USD_TO_INR * INR_SCALE).to_numpy()


def _norm(counts: np.ndarray) -> list[float]:
    return (counts / counts.sum()).tolist()


def _count_rows(path: Path) -> int:
    with open(path, "rb") as f:
        return sum(buf.count(b"\n") for buf in iter(lambda: f.read(1 << 24), b"")) - 1


def _h(s: pd.Series) -> np.ndarray:
    return pd.util.hash_pandas_object(s, index=False).to_numpy()


def fit_ibm(trans_csv: Path, max_rows: int = 2_000_000, seed: int = 0) -> dict:
    """Counts/degree/rate are exact over the whole file; amount quantiles use a uniform
    seeded sample of ~max_rows rows drawn across all chunks."""
    trans_csv = Path(trans_csv)
    frac = min(1.0, max_rows / max(_count_rows(trans_csv), 1))
    rng = np.random.default_rng(seed)
    cols = ["ts", "from_bank", "from_acc", "to_bank", "to_acc", "amt_recv", "cur_recv",
            "amt_paid", "cur_paid", "fmt", "laundering"]
    hours, wdays = np.zeros(24), np.zeros(7)
    chan_n: dict[str, int] = {}
    samples: dict[str, list[np.ndarray]] = {}
    senders, pairs = [], []
    n = cross = 0
    tmin = tmax = None
    for df in pd.read_csv(trans_csv, header=0, names=cols, dtype=str, na_filter=False, chunksize=1_000_000):
        df = df[df["laundering"] == "0"]
        if df.empty:
            continue
        ts = pd.to_datetime(df["ts"], format="%Y/%m/%d %H:%M")
        channel = df["fmt"].map(IBM_CHANNELS)
        if channel.isna().any():
            raise ValueError(f"unknown payment format: {df['fmt'][channel.isna()].iloc[0]!r}")
        hours += np.bincount(ts.dt.hour, minlength=24)
        wdays += np.bincount(ts.dt.day_of_week, minlength=7)
        for c, k in channel.value_counts().items():
            chan_n[c] = chan_n.get(c, 0) + int(k)
        n += len(df)
        cross += int((df["cur_recv"] != df["cur_paid"]).sum())
        tmin = ts.min() if tmin is None else min(tmin, ts.min())
        tmax = ts.max() if tmax is None else max(tmax, ts.max())
        sh = _h(df["from_bank"] + "|" + df["from_acc"])
        rh = _h(df["to_bank"] + "|" + df["to_acc"])
        senders.append(np.unique(sh))
        pairs.append(pd.DataFrame({"s": sh, "r": rh}).drop_duplicates())
        pick = rng.random(len(df)) < frac
        inr = _inr_series(df["amt_paid"][pick], df["cur_paid"][pick])
        for c in channel[pick].unique():
            samples.setdefault(c, []).append(np.log(np.maximum(inr[(channel[pick] == c).to_numpy()], 1e-6)))
    n_senders = len(np.unique(np.concatenate(senders)))
    degree = pd.concat(pairs).drop_duplicates().groupby("s").size()
    days = max((tmax - tmin).total_seconds() / 86400, 1.0)
    return {
        "amount_log_quantiles": {c: np.quantile(np.concatenate(a), _QS).tolist() for c, a in samples.items()},
        "hourly_weights": _norm(hours),
        "weekday_weights": _norm(wdays),
        "channel_mix": {c: k / n for c, k in chan_n.items()},
        "out_degree_quantiles": np.quantile(degree.to_numpy(), _QS).tolist(),
        "tx_per_account_day": n / n_senders / days,
        "cross_border_share": cross / n,
    }


def _chunks(d: Path, **kw):
    for f in sorted(Path(d).glob("*.csv")) if Path(d).is_dir() else []:
        yield from pd.read_csv(f, chunksize=1_000_000, **kw)


_SAML_FIT_COLS = ["Time", "Date", "Sender_bank_location", "Receiver_bank_location", "Is_laundering"]
_SAML_EX_COLS = ["Time", "Date", "Sender_account", "Receiver_account", "Amount", "Payment_currency",
                 "Payment_type", "Is_laundering", "Laundering_type"]


def fit_saml_d(dir: Path, min_group: int = 100) -> dict | None:
    """Exact aggregation over every row (chunked, usecols)."""
    n = cross = 0
    by_country = None
    hours, wdays = np.zeros(24), np.zeros(7)
    for df in _chunks(dir, usecols=_SAML_FIT_COLS):
        n += len(df)
        hours += np.bincount(df["Time"].astype(str).str[:2].astype(int), minlength=24)
        wdays += np.bincount(pd.to_datetime(df["Date"]).dt.day_of_week, minlength=7)
        cross += int((df["Sender_bank_location"] != df["Receiver_bank_location"]).sum())
        g = df.groupby("Receiver_bank_location")["Is_laundering"].agg(["sum", "size"])
        by_country = g if by_country is None else by_country.add(g, fill_value=0)
    if by_country is None:
        return None
    by_country["rate"] = by_country["sum"] / by_country["size"]
    g = by_country[(by_country["size"] >= min_group) & (by_country["rate"] > 0)].sort_values("rate", ascending=False)
    return {"cross_border_share": cross / n, "high_risk_countries": g.index[:10].tolist(),
            "hourly_weights": _norm(hours), "weekday_weights": _norm(wdays)}


def _components(g: pd.DataFrame) -> list[list[int]]:
    parent: dict = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in zip(g["Sender_account"], g["Receiver_account"]):
        parent[find(a)] = find(b)
    comp: dict = {}
    for i, a in enumerate(g["Sender_account"]):
        comp.setdefault(find(a), []).append(i)
    return list(comp.values())


def saml_d_examples(dir: Path, max_steps: int = 60, min_steps: int = 3, per_type: int = 3,
                    log_shift: float = 0.0) -> list[PatternExample]:
    parts = [df[df["Is_laundering"] == 1] for df in _chunks(dir, usecols=_SAML_EX_COLS)]
    if not parts:
        return []
    df = pd.concat(parts)
    df["ts"] = pd.to_datetime(df["Date"].astype(str) + " " + df["Time"].astype(str))
    out = []
    for typ, g in df.sort_values("ts").groupby("Laundering_type", sort=True):
        g = g.reset_index(drop=True)
        comps = [c for c in _components(g) if len(c) >= min_steps]
        for c in sorted(comps, key=len, reverse=True)[:per_type]:
            sub = g.iloc[c[:max_steps]]
            idx: dict = {}
            steps = []
            for r in sub.itertuples():
                if r.Payment_type not in SAML_CHANNELS:
                    raise ValueError(f"unknown SAML-D payment type: {r.Payment_type!r}")
                steps.append({
                    "offset_minutes": int((r.ts - sub["ts"].iloc[0]).total_seconds() // 60),
                    "from_idx": idx.setdefault(r.Sender_account, len(idx)),
                    "to_idx": idx.setdefault(r.Receiver_account, len(idx)),
                    "amount_inr": to_inr(r.Amount, str(r.Payment_currency)) * math.exp(log_shift),
                    "channel": SAML_CHANNELS[r.Payment_type],
                })
            out.append(PatternExample(str(typ), steps))
    return out


def fit_paysim(dir: Path) -> dict | None:
    counts = None
    for df in _chunks(dir, usecols=["type"]):
        c = df["type"].value_counts()
        counts = c if counts is None else counts.add(c, fill_value=0)
    if counts is None:
        return None
    return {"mobile_money_mix": (counts / counts.sum()).to_dict()}


def build_profiles(data_dir: Path) -> Profiles:
    data_dir = Path(data_dir)
    ibm = fit_ibm(data_dir / "ibm_aml" / "HI-Small_Trans.csv")
    saml = fit_saml_d(data_dir / "saml_d")
    pay = fit_paysim(data_dir / "paysim")
    q, mix = ibm["amount_log_quantiles"], ibm["channel_mix"]
    shift = math.log(INR_TARGET_MEDIAN) - sum(mix[c] * q[c][50] for c in mix)
    q = {c: [v + shift for v in vs] for c, vs in q.items()}
    cross = ibm["cross_border_share"]
    if saml:
        cross = (cross + saml["cross_border_share"]) / 2
    return Profiles(
        amount_log_quantiles=q, hourly_weights=saml["hourly_weights"] if saml else DEFAULT_HOURLY_WEIGHTS,
        weekday_weights=saml["weekday_weights"] if saml else DEFAULT_WEEKDAY_WEIGHTS,
        ibm_hourly_weights=ibm["hourly_weights"], ibm_weekday_weights=ibm["weekday_weights"],
        rhythm_source="saml_d" if saml else "default",
        channel_mix=mix, out_degree_quantiles=ibm["out_degree_quantiles"], inr_log_shift=shift,
        tx_per_account_day=ibm["tx_per_account_day"], cross_border_share=cross,
        high_risk_countries=saml["high_risk_countries"] if saml else [],
        mobile_money_mix=pay["mobile_money_mix"] if pay else None,
        sources=["ibm"] + (["saml_d"] if saml else []) + (["paysim"] if pay else []),
    )


def save_profiles(p: Profiles, path: Path = Path("models/live_profiles.json")) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(p)) + "\n")


def load_profiles(path: Path = Path("models/live_profiles.json")) -> Profiles:
    return Profiles(**json.loads(Path(path).read_text()))


def _ibm_channel(fmt: str) -> str:
    if fmt not in IBM_CHANNELS:
        raise ValueError(f"unknown payment format: {fmt!r}")
    return IBM_CHANNELS[fmt]


def parse_ibm_patterns(path: Path, log_shift: float = 0.0) -> list[PatternExample]:
    out: list[PatternExample] = []
    typology, rows = None, []

    def flush():
        idx: dict = {}
        t0 = pd.to_datetime(rows[0][0], format="%Y/%m/%d %H:%M")
        steps = []
        for ts, fb, fa, tb, ta, paid, cur, fmt in rows:
            steps.append({
                "offset_minutes": int((pd.to_datetime(ts, format="%Y/%m/%d %H:%M") - t0).total_seconds() // 60),
                "from_idx": idx.setdefault((fb, fa), len(idx)),
                "to_idx": idx.setdefault((tb, ta), len(idx)),
                "amount_inr": to_inr(float(paid), cur) * math.exp(log_shift),
                "channel": _ibm_channel(fmt),
            })
        out.append(PatternExample(typology, steps))

    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line.startswith("BEGIN LAUNDERING ATTEMPT"):
            typology = line.split(" - ", 1)[1].split(":")[0].strip()
            rows = []
        elif line.startswith("END LAUNDERING ATTEMPT"):
            if typology and rows:
                flush()
            typology, rows = None, []
        elif typology and line:
            f = line.split(",")
            rows.append((f[0], f[1], f[2], f[3], f[4], f[7], f[8], f[9]))
    return out


def main() -> None:
    p = build_profiles(Path("data"))
    save_profiles(p)
    print("sources:", p.sources)
    print("tx_per_account_day:", p.tx_per_account_day, "channel_mix:", p.channel_mix)


if __name__ == "__main__":
    main()
