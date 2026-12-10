"""Soak test: the bank at a forced rate (bursts off), the real worker and API alongside, then hard assertions.

    AML_POSTGRES_URI=postgresql+psycopg://.../aml_soak python -m live.soak --seconds 300 --tps 1000

Checks: every emitted row landed in live.transactions, no duplicate transaction_id, the worker catches up
(lag_seq == 0) within 60 s of the bank stopping, the free-disk drop stays within the expected bound, and during
the run GET /api/live/stream gives its first tick in < 2 s and /api/transactions/summary?window=1h answers in < 1 s.
Prints a JSON receipt; exits 1 if any check fails. Only runs in a *_soak database (it writes a lot of rows).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import replace
from pathlib import Path

import httpx
import numpy as np
from sqlalchemy import make_url, text

import live.bank as bank_mod
from live.bank import Bank, pattern_examples, setup_population
from live.config import load_live_config
from live.criminal import PlannerUnavailable, plan_scheme
from live.db import make_engine, migrate
from live.profiles import load_profiles

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[1]
DRAIN_S = 60
PROBE_EVERY_S = 30
STREAM_FIRST_TICK_S, SUMMARY_S = 2.0, 1.0
MIN_RATE_SHARE = 0.95  # achieved tps must reach 95% of --tps
# Disk bound: per stored transaction (row + 4 indexes, ~1/3 login row, agent scores, WAL) plus fixed slack
# for WAL segments and checkpoints. Measured ~0.7 KB/row (300 s soak); the bound leaves ~6x headroom.
DISK_BYTES_PER_ROW = 4096
DISK_SLACK_BYTES = 2 * 1024**3


def soak_uri() -> str:
    uri = os.getenv("AML_POSTGRES_URI")
    if not uri:
        raise SystemExit("set AML_POSTGRES_URI to a dedicated soak database (name ending in _soak)")
    name = make_url(uri).database or ""
    if not name.endswith("_soak"):  # allow-list: the soak floods the DB, so never aml_live, aml_sim, ...
        raise SystemExit(f"refusing to soak database {name!r}: use aml_soak or another *_soak database")
    return uri


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _offline(prompt: str, **_) -> dict:
    raise PlannerUnavailable("soak: template plans only (keeps Ollama off the measurement)")


def _wait(pred, timeout: float, what: str, step: float = 1.0) -> float:
    start = time.monotonic()
    while not pred():
        if time.monotonic() - start > timeout:
            raise SystemExit(f"timed out after {timeout:.0f}s waiting for {what}")
        time.sleep(step)
    return time.monotonic() - start


def probe(base: str) -> dict:
    """Seconds to the first SSE tick and to a 1h transaction summary."""
    t0 = time.perf_counter()
    first_tick = None
    with httpx.Client(timeout=10) as client:
        with client.stream("GET", f"{base}/api/live/stream") as r:
            buf = b""
            for chunk in r.iter_bytes():
                buf += chunk
                if b"event: tick" in buf:
                    first_tick = time.perf_counter() - t0
                    break
        t1 = time.perf_counter()
        r = client.get(f"{base}/api/transactions/summary", params={"window": "1h"})
        summary = time.perf_counter() - t1 if r.status_code == 200 else None
    return {"stream_first_tick_s": round(first_tick, 3) if first_tick is not None else None,
            "summary_1h_s": round(summary, 3) if summary is not None else None, "summary_status": r.status_code}


def main() -> None:
    parser = argparse.ArgumentParser(description="Soak the live bank at a forced rate and assert it keeps up.")
    parser.add_argument("--seconds", type=int, default=300)
    parser.add_argument("--tps", type=int, default=1000)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    uri = soak_uri()
    cfg = replace(load_live_config(), postgres_uri=uri, max_tps=args.tps, archive_dir=None)
    engine = make_engine(cfg)
    migrate(engine)
    profiles = load_profiles()
    rng = np.random.default_rng(cfg.seed)
    t0 = time.monotonic()
    setup_population(cfg, engine, profiles, rng)
    timing = {"population_s": round(time.monotonic() - t0, 1)}

    with engine.begin() as c:  # start from a caught-up worker so it only processes this run's rows
        seq0 = c.execute(text("SELECT coalesce(max(ingest_seq), 0) FROM live.transactions")).scalar()
        c.execute(text("UPDATE live.worker_state SET last_seq = :s, lag_seq = 0, lag_seconds = 0, "
                       "last_cycle_at = NULL"), {"s": seq0})
        c.execute(text("UPDATE live.bank_control SET running = true, level = 'normal', compression = :x"),
                  {"x": cfg.compression})

    logs = Path(tempfile.mkdtemp(prefix="aml_soak_"))
    # Never touch the dev graph: blank (not unset) so .env loaders, which keep existing keys, cannot re-add them.
    env = {**os.environ, "AML_NEO4J_URI": "", "AML_NEO4J_USER": "", "AML_NEO4J_PASSWORD": "",
           "AML_POSTGRES_URI": uri, "PYTHONPATH": str(ROOT)}
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    procs = {
        "worker": subprocess.Popen([sys.executable, "-m", "live.worker"], cwd=ROOT, env=env,
                                   stdout=open(logs / "worker.log", "w"), stderr=subprocess.STDOUT),
        "api": subprocess.Popen([sys.executable, "-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1",
                                 "--port", str(port)], cwd=ROOT, env=env,
                                stdout=open(logs / "api.log", "w"), stderr=subprocess.STDOUT),
    }
    receipt: dict = {"db": make_url(uri).database, "seconds": args.seconds, "target_tps": args.tps,
                     "api_port": port, "logs": str(logs)}
    try:
        def up(name: str, pred):
            def check():
                if procs[name].poll() is not None:
                    raise SystemExit(f"{name} exited early (code {procs[name].returncode}); see {logs}")
                return pred()
            return check

        def api_ok():
            try:
                return httpx.get(f"{base}/api/live/control", timeout=2).status_code == 200
            except httpx.HTTPError:
                return False

        def worker_ok():
            with engine.connect() as c:
                return c.execute(text("SELECT last_cycle_at IS NOT NULL FROM live.worker_state")).scalar()

        timing["api_ready_s"] = round(_wait(up("api", api_ok), 120, "the API"), 1)
        timing["worker_ready_s"] = round(_wait(up("worker", worker_ok), 600, "the worker's first cycle"), 1)

        # Forced rate: every tick emits exactly max_tps rows (no lognormal bursts, no quiet hours).
        bank_mod.burst_count = lambda expected, rng_, max_tps: cfg.max_tps
        prng = random.Random(0)
        examples = pattern_examples(cfg, profiles)
        bank = Bank(cfg, engine, None, lambda pool, shell, h: plan_scheme(_offline, examples, pool, shell, h, prng),
                    rng, profiles)
        bank.start_planner()
        disk0 = shutil.disk_usage(ROOT).free
        with engine.connect() as c:
            db0 = c.execute(text("SELECT pg_database_size(current_database())")).scalar()

        probes: list[dict] = []
        stop = threading.Event()

        def prober():
            while not stop.wait(PROBE_EVERY_S):
                try:
                    probes.append(probe(base))
                except Exception as exc:  # noqa: BLE001 - a failed probe is a failed check, not a crash
                    probes.append({"error": f"{type(exc).__name__}: {exc}"})

        threading.Thread(target=prober, daemon=True).start()
        emitted = ticks = slow_ticks = 0
        max_tick = 0.0
        started = time.monotonic()
        nxt = started
        while time.monotonic() - started < args.seconds:
            t = time.monotonic()
            s = bank.tick()
            took = time.monotonic() - t
            if s.paused_reason:
                raise SystemExit(f"bank paused: {s.paused_reason}")
            emitted += s.count
            ticks += 1
            max_tick = max(max_tick, took)
            slow_ticks += took > 1.0
            nxt += 1.0
            time.sleep(max(0.0, nxt - time.monotonic()))
        elapsed = time.monotonic() - started
        stop.set()
        bank.close()
        with engine.begin() as c:
            c.execute(text("UPDATE live.bank_control SET running = false"))

        def drained():
            with engine.connect() as c:
                last, lag = c.execute(text("SELECT last_seq, lag_seq FROM live.worker_state")).one()
                top = c.execute(text("SELECT coalesce(max(ingest_seq), 0) FROM live.transactions")).scalar()
            return lag == 0 and last == top

        try:
            drain_s = round(_wait(up("worker", drained), DRAIN_S, "the worker to catch up", 0.5), 1)
        except SystemExit:
            drain_s = None
        with engine.connect() as c:
            stored, distinct = c.execute(text(
                "SELECT count(*), count(DISTINCT transaction_id) FROM live.transactions "
                "WHERE ingest_seq > :s AND source = 'generator'"), {"s": seq0}).one()
            lag_seq, lag_seconds = c.execute(text("SELECT lag_seq, lag_seconds FROM live.worker_state")).one()
            db1 = c.execute(text("SELECT pg_database_size(current_database())")).scalar()
        disk_drop = disk0 - shutil.disk_usage(ROOT).free
        bound = stored * DISK_BYTES_PER_ROW + DISK_SLACK_BYTES
        ok_probes = [p for p in probes if "error" not in p]
        worst_tick = max((p["stream_first_tick_s"] or 99 for p in ok_probes), default=None)
        worst_summary = max((p["summary_1h_s"] or 99 for p in ok_probes), default=None)
        achieved = emitted / elapsed
        checks = {
            "rows_stored_equal_emitted": stored == emitted,
            "no_duplicate_transaction_ids": stored == distinct,
            "worker_caught_up_within_60s": drain_s is not None,
            "disk_drop_within_bound": disk_drop <= bound,
            "stream_first_tick_under_2s": bool(ok_probes) and len(ok_probes) == len(probes)
                                          and worst_tick < STREAM_FIRST_TICK_S,
            "summary_1h_under_1s": bool(ok_probes) and len(ok_probes) == len(probes) and worst_summary < SUMMARY_S,
            "achieved_tps_at_least_95pct": achieved >= MIN_RATE_SHARE * args.tps,
        }
        receipt.update({
            "rows": {"emitted": emitted, "stored": stored, "distinct_ids": distinct},
            "rate": {"ticks": ticks, "elapsed_s": round(elapsed, 1), "achieved_tps": round(achieved, 1),
                     "max_tick_s": round(max_tick, 3), "ticks_over_1s": slow_ticks},
            "worker": {"drain_s": drain_s, "lag_seq": lag_seq, "lag_seconds": lag_seconds},
            "disk": {"free_drop_bytes": disk_drop, "bound_bytes": bound, "db_growth_bytes": db1 - db0,
                     "db_bytes_per_row": round((db1 - db0) / max(stored, 1))},
            "http": {"probes": probes, "worst_stream_first_tick_s": worst_tick, "worst_summary_1h_s": worst_summary},
            "timing": timing, "checks": checks, "passed": all(checks.values()),
        })
    finally:
        for p in procs.values():
            p.terminate()
        for p in procs.values():
            try:
                p.wait(30)
            except subprocess.TimeoutExpired:
                p.kill()
    print(json.dumps(receipt, indent=2, default=str))
    sys.exit(0 if receipt.get("passed") else 1)


if __name__ == "__main__":
    main()
