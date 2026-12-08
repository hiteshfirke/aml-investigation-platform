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
    "pakistani rupee": 0.0036, "moroccan dirham": 0.10, "indian rupee": 0.012,
}
IBM_CHANNELS = {"ACH": "NEFT", "Wire": "RTGS", "Credit Card": "CARD", "Cheque": "CHEQUE",
                "Cash": "CASH", "Reinvestment": "INTERNAL", "Bitcoin": "CRYPTO"}
SAML_CHANNELS = {"Credit card": "CARD", "Debit card": "CARD", "Cash Deposit": "CASH", "Cash Withdrawal": "CASH",
                 "ACH": "NEFT", "Cross-border": "RTGS", "Cheque": "CHEQUE"}
_QS = np.linspace(0, 1, 101)


def to_inr(amount: float, currency: str) -> float:
    rate = USD_RATES.get(currency.strip().lower())
    if rate is None:
        raise ValueError(f"unknown currency: {currency!r}")
    return float(amount) * rate * USD_TO_INR * INR_SCALE


@dataclass
class Profiles:
    amount_log_quantiles: dict[str, list[float]]
    hourly_weights: list[float]
    weekday_weights: list[float]
    channel_mix: dict[str, float]
    out_degree_quantiles: list[float]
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


def fit_ibm(trans_csv: Path, max_rows: int = 2_000_000) -> dict:
    df = pd.read_csv(
        trans_csv, header=0, nrows=max_rows, dtype=str, na_filter=False,
        names=["ts", "from_bank", "from_acc", "to_bank", "to_acc", "amt_recv", "cur_recv",
               "amt_paid", "cur_paid", "fmt", "laundering"],
    )
    df = df[df["laundering"] == "0"]
    ts = pd.to_datetime(df["ts"], format="%Y/%m/%d %H:%M")
    inr = _inr_series(df["amt_paid"], df["cur_paid"])
    channel = df["fmt"].map(IBM_CHANNELS)
    if channel.isna().any():
        raise ValueError(f"unknown payment format: {df['fmt'][channel.isna()].iloc[0]!r}")
    amounts = {c: np.log(np.maximum(inr[(channel == c).to_numpy()], 1e-6)) for c in channel.unique()}
    sender = df["from_bank"] + "|" + df["from_acc"]
    receiver = df["to_bank"] + "|" + df["to_acc"]
    days = max((ts.max() - ts.min()).total_seconds() / 86400, 1.0)
    degree = pd.DataFrame({"s": sender, "r": receiver}).drop_duplicates().groupby("s").size()
    mix = channel.value_counts(normalize=True)
    return {
        "amount_log_quantiles": {c: np.quantile(a, _QS).tolist() for c, a in amounts.items()},
        "hourly_weights": _norm(np.bincount(ts.dt.hour, minlength=24).astype(float)),
        "weekday_weights": _norm(np.bincount(ts.dt.day_of_week, minlength=7).astype(float)),
        "channel_mix": mix.to_dict(),
        "out_degree_quantiles": np.quantile(degree.to_numpy(), _QS).tolist(),
        "tx_per_account_day": len(df) / sender.nunique() / days,
        "cross_border_share": float((df["cur_recv"] != df["cur_paid"]).mean()),
    }


def _read_csvs(d: Path, **kw) -> pd.DataFrame | None:
    files = sorted(Path(d).glob("*.csv")) if Path(d).is_dir() else []
    return pd.concat([pd.read_csv(f, **kw) for f in files]) if files else None


def fit_saml_d(dir: Path) -> dict | None:
    df = _read_csvs(dir)
    if df is None:
        return None
    cross = df["Sender_bank_location"] != df["Receiver_bank_location"]
    # countries with the highest laundering rate on the receiving side (min 2 rows, rate > 0)
    g = df.groupby("Receiver_bank_location")["Is_laundering"].agg(["mean", "size"])
    g = g[(g["size"] >= 2) & (g["mean"] > 0)].sort_values("mean", ascending=False)
    return {"cross_border_share": float(cross.mean()), "high_risk_countries": g.index[:10].tolist()}


def saml_d_examples(dir: Path, max_steps: int = 30) -> list[PatternExample]:
    df = _read_csvs(dir)
    if df is None:
        return []
    df = df[df["Is_laundering"] == 1].copy()
    df["ts"] = pd.to_datetime(df["Date"].astype(str) + " " + df["Time"].astype(str))
    out = []
    for typ, g in df.sort_values("ts").groupby("Laundering_type", sort=True):
        g = g.head(max_steps)
        idx: dict = {}
        steps = []
        for r in g.itertuples():
            fi = idx.setdefault(r.Sender_account, len(idx))
            ti = idx.setdefault(r.Receiver_account, len(idx))
            cur = str(r.Payment_currency)
            steps.append({
                "offset_minutes": int((r.ts - g["ts"].iloc[0]).total_seconds() // 60),
                "from_idx": fi, "to_idx": ti,
                "amount_inr": to_inr(r.Amount, cur if cur.lower() in USD_RATES else "UK Pound"),
                "channel": SAML_CHANNELS.get(r.Payment_type, "RTGS"),
            })
        out.append(PatternExample(str(typ), steps))
    return out


def fit_paysim(dir: Path) -> dict | None:
    df = _read_csvs(dir, usecols=["type"])
    if df is None:
        return None
    return {"mobile_money_mix": df["type"].value_counts(normalize=True).to_dict()}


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
        amount_log_quantiles=q, hourly_weights=ibm["hourly_weights"], weekday_weights=ibm["weekday_weights"],
        channel_mix=mix, out_degree_quantiles=ibm["out_degree_quantiles"],
        tx_per_account_day=ibm["tx_per_account_day"], cross_border_share=cross,
        high_risk_countries=saml["high_risk_countries"] if saml else [],
        mobile_money_mix=pay["mobile_money_mix"] if pay else None,
        sources=["ibm"] + (["saml_d"] if saml else []) + (["paysim"] if pay else []),
    )


def save_profiles(p: Profiles, path: Path = Path("models/live_profiles.json")) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(p)))


def load_profiles(path: Path = Path("models/live_profiles.json")) -> Profiles:
    return Profiles(**json.loads(Path(path).read_text()))


def parse_ibm_patterns(path: Path) -> list[PatternExample]:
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
                "amount_inr": to_inr(float(paid), cur),
                "channel": IBM_CHANNELS[fmt],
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
