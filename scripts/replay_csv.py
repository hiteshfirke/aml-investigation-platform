"""Replay a CSV into the ingest API. IBM-format (11 cols, header) or schema-format (transactions columns).

The API accepts timestamps from the retention window (14 bank days) up to one day ahead of bank time, so old
data such as IBM's 2022 files needs --shift-to-now: every row moves by one offset so the newest row lands at the
bank's current time (relative spacing kept); rows that would still fall before the retention window are skipped.

    AML_INGEST_KEY=... python scripts/replay_csv.py data/ibm_aml/HI-Small_Trans.csv --shift-to-now --rate 500
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from live.config import load_live_config  # noqa: E402
from live.profiles import _ibm_channel, to_inr  # noqa: E402

CHUNK = 5000
IBM_COLS = ["ts", "from_bank", "from_acc", "to_bank", "to_acc", "amt_recv", "cur_recv",
            "amt_paid", "cur_paid", "fmt", "laundering"]


def ibm_to_schema(r: list[str], n: int) -> dict:
    """One IBM row (positional) -> schema dict; amount converted to INR with the pipeline's own rate."""
    d = dict(zip(IBM_COLS, r))
    ts = datetime.strptime(d["ts"], "%Y/%m/%d %H:%M").isoformat()
    return {"transaction_id": f"IBM_{n:012d}", "timestamp": ts,
            "sender_account_id": f"{d['from_bank']}_{d['from_acc']}",
            "receiver_account_id": f"{d['to_bank']}_{d['to_acc']}",
            "amount": round(to_inr(float(d["amt_paid"]), d["cur_paid"]), 2), "currency": "INR",
            "channel": _ibm_channel(d["fmt"])}


def rows(path: Path):
    with open(path, newline="") as f:
        rd = csv.reader(f)
        head = next(rd)
        if "transaction_id" in head:  # schema format
            for r in (dict(zip(head, x)) for x in rd):
                if r.get("amount"):
                    r["amount"] = float(r["amount"])
                yield {k: v for k, v in r.items() if v != ""}
        else:
            for n, r in enumerate(rd):
                yield ibm_to_schema(r, n)


def bank_now(url: str) -> datetime:
    """The bank's current time from the control API (local now if the bank has never run, as the bank starts)."""
    r = httpx.get(f"{url}/api/live/control", timeout=10)
    r.raise_for_status()
    t = r.json().get("bank_time")
    return datetime.fromisoformat(t) if t else datetime.now().replace(microsecond=0)


def shifted(path: Path, url: str):
    """Rows moved so the newest lands at bank now; rows still older than the retention window are skipped."""
    newest = max(datetime.fromisoformat(r["timestamp"]) for r in rows(path))
    now = bank_now(url)
    delta, earliest = now - newest, now.date() - timedelta(days=load_live_config().retention_bank_days)
    skipped = 0
    for r in rows(path):
        ts = datetime.fromisoformat(r["timestamp"]) + delta
        if ts.date() < earliest:
            skipped += 1
            continue
        yield {**r, "timestamp": ts.isoformat()}
    if skipped:
        print(f"skipped {skipped} rows older than the retention window after the shift")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", type=Path)
    ap.add_argument("--rate", type=float, default=500, help="rows per second")
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--shift-to-now", action="store_true",
                    help="re-base timestamps so the newest row lands at the bank's current time")
    a = ap.parse_args()
    key = os.getenv("AML_INGEST_KEY")  # env only: keeps the key out of shell history
    if not key:
        sys.exit("set AML_INGEST_KEY in the environment")
    chunk, sent = [], 0

    def post():
        nonlocal chunk, sent
        t0 = time.monotonic()
        for attempt in range(6):  # 503 = DB down or low disk: wait as told, then give up
            r = httpx.post(f"{a.url}/api/ingest/transactions", json={"transactions": chunk},
                           headers={"X-Ingest-Key": key}, timeout=60)
            print(r.status_code, r.text[:300])
            if r.status_code != 503 or attempt == 5:
                break
            time.sleep(float(r.headers.get("Retry-After", 5)))
        if r.status_code >= 400:
            sys.exit(f"ingest refused a chunk after {sent} rows ({r.status_code}): {r.text[:500]}")
        sent += len(chunk)
        time.sleep(max(0.0, len(chunk) / a.rate - (time.monotonic() - t0)))
        chunk = []

    for row in (shifted(a.csv, a.url) if a.shift_to_now else rows(a.csv)):
        chunk.append(row)
        if len(chunk) >= min(CHUNK, max(1, int(a.rate))):
            post()
    if chunk:
        post()
    print(f"sent {sent} rows")


if __name__ == "__main__":
    main()
