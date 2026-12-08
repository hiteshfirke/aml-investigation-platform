"""Replay a CSV into the ingest API. IBM-format (11 cols, header) or schema-format (transactions columns)."""
from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", type=Path)
    ap.add_argument("--rate", type=float, default=500, help="rows per second")
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    a = ap.parse_args()
    key = os.getenv("AML_INGEST_KEY")  # env only: keeps the key out of shell history
    if not key:
        sys.exit("set AML_INGEST_KEY in the environment")
    chunk, sent = [], 0

    def post():
        nonlocal chunk, sent
        t0 = time.monotonic()
        r = httpx.post(f"{a.url}/api/ingest/transactions", json={"transactions": chunk}, headers={"X-Ingest-Key": key}, timeout=60)
        print(r.status_code, r.text[:300])
        r.raise_for_status()
        sent += len(chunk)
        time.sleep(max(0.0, len(chunk) / a.rate - (time.monotonic() - t0)))
        chunk = []

    for row in rows(a.csv):
        chunk.append(row)
        if len(chunk) >= min(CHUNK, max(1, int(a.rate))):
            post()
    if chunk:
        post()
    print(f"sent {sent} rows")


if __name__ == "__main__":
    main()
