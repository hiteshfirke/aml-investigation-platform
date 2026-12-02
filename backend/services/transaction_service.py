from __future__ import annotations

import os
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from backend.services._utils import get_simulation_dir, parse_float, read_csv_rows, read_report

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _postgres_uri() -> str:
    uri = os.getenv("SBS_POSTGRES_URI") or os.getenv("AML_POSTGRES_URI")
    if uri:
        return uri
    try:
        import yaml

        config = yaml.safe_load(
            (PROJECT_ROOT / "config" / "simulation.yaml").read_text(encoding="utf-8")
        )
        uri = config["storage"]["postgres"]["uri"]
    except (OSError, KeyError, TypeError) as exc:
        raise RuntimeError("PostgreSQL URI is not configured") from exc
    if not uri:
        raise RuntimeError("PostgreSQL URI is not configured")
    return uri


def get_transactions(
    sim_id: str,
    limit: int = 100,
    offset: int = 0,
    search: str | None = None,
    date_range: str | None = None,
    country: str | None = None,
    transaction_type: str | None = None,
) -> dict[str, Any]:
    conditions = ["t.simulation_id = :simulation_id"]
    params: dict[str, Any] = {"simulation_id": sim_id}
    if search:
        conditions.append(
            "(t.transaction_id ILIKE :search OR t.sender_account_id ILIKE :search "
            "OR t.receiver_account_id ILIKE :search OR t.beneficiary_id ILIKE :search "
            "OR t.company_id ILIKE :search OR t.merchant_id ILIKE :search "
            "OR t.device_id ILIKE :search OR t.ip_id ILIKE :search "
            "OR ip.ip_address ILIKE :search)"
        )
        params["search"] = f"%{search}%"
    if date_range in {"7", "30"}:
        conditions.append(
            't.timestamp >= (SELECT MAX(timestamp) FROM public."transactions" '
            "WHERE simulation_id = :simulation_id) - make_interval(days => :days)"
        )
        params["days"] = int(date_range)
    if country:
        conditions.append("(t.sender_country ILIKE :country OR t.receiver_country ILIKE :country)")
        params["country"] = country
    if transaction_type:
        conditions.append("t.transaction_type ILIKE :transaction_type")
        params["transaction_type"] = transaction_type

    where_clause = " AND ".join(conditions)
    try:
        engine = create_engine(_postgres_uri())
        with engine.connect():
            pass
    except (RuntimeError, ImportError, SQLAlchemyError):
        # No reachable database: serve the same query from the simulation's CSV output.
        return _transactions_from_csv(sim_id, limit, offset, search, date_range, country, transaction_type)
    try:
        with engine.connect() as connection:
            total = connection.execute(
                text(
                    f'SELECT COUNT(*) FROM public."transactions" AS t '
                    f'LEFT JOIN public."ip_addresses" AS ip '
                    f'ON ip.ip_id = t.ip_id AND ip.simulation_id = t.simulation_id '
                    f'WHERE {where_clause}'
                ),
                params,
            ).scalar_one()
            rows = connection.execute(
                text(
                    f'SELECT t.*, ip.ip_address '
                    f'FROM public."transactions" AS t '
                    f'LEFT JOIN public."ip_addresses" AS ip '
                    f'ON ip.ip_id = t.ip_id AND ip.simulation_id = t.simulation_id '
                    f'WHERE {where_clause} '
                    "ORDER BY t.timestamp, t.transaction_id LIMIT :limit OFFSET :offset"
                ),
                {**params, "limit": limit, "offset": offset},
            ).mappings().all()
        page = [_json_safe_row(dict(row)) for row in rows]
        return {
            "count": len(page),
            "total": int(total),
            "offset": offset,
            "limit": limit,
            "has_more": offset + len(page) < int(total),
            "rows": page,
        }
    finally:
        engine.dispose()


def _transactions_from_csv(
    sim_id: str,
    limit: int,
    offset: int,
    search: str | None,
    date_range: str | None,
    country: str | None,
    transaction_type: str | None,
) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "transactions.csv")
    get_simulation_dir(sim_id)
    ip_address = {r["ip_id"]: r.get("ip_address") for r in read_csv_rows(sim_id, "ip_addresses.csv")}
    if date_range in {"7", "30"} and rows:
        latest = max(datetime.fromisoformat(r["timestamp"]) for r in rows if r.get("timestamp"))
        cutoff = latest - timedelta(days=int(date_range))
        rows = [r for r in rows if _timestamp_at_or_after(r.get("timestamp"), cutoff)]
    if country:
        wanted = country.lower()
        rows = [r for r in rows if wanted in {(r.get("sender_country") or "").lower(), (r.get("receiver_country") or "").lower()}]
    if transaction_type:
        rows = [r for r in rows if (r.get("transaction_type") or "").lower() == transaction_type.lower()]
    if search:
        needle = search.lower()
        id_fields = ("transaction_id", "sender_account_id", "receiver_account_id", "beneficiary_id",
                     "company_id", "merchant_id", "device_id", "ip_id")
        rows = [
            r for r in rows
            if any(needle in (r.get(f) or "").lower() for f in id_fields)
            or needle in (ip_address.get(r.get("ip_id")) or "").lower()
        ]
    rows.sort(key=lambda r: (r.get("timestamp") or "", r.get("transaction_id") or ""))
    page = [
        {**{k: (v if v != "" else None) for k, v in r.items()},
         "amount": parse_float(r.get("amount")),
         "ip_address": ip_address.get(r.get("ip_id"))}
        for r in rows[offset:offset + limit]
    ]
    return {
        "count": len(page),
        "total": len(rows),
        "offset": offset,
        "limit": limit,
        "has_more": offset + len(page) < len(rows),
        "rows": page,
        "source": "csv",
    }


def _json_safe_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: (
            value.isoformat()
            if hasattr(value, "isoformat")
            else float(value)
            if isinstance(value, Decimal)
            else value
        )
        for key, value in row.items()
    }


def _timestamp_at_or_after(value: str | None, cutoff: datetime) -> bool:
    if not value:
        return False
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")) >= cutoff
    except ValueError:
        return False


def stream_transactions_head(sim_id: str, rows: int = 100) -> dict[str, Any]:
    return get_transactions(sim_id, limit=rows, offset=0)


def get_transactions_summary(sim_id: str) -> dict[str, Any]:
    report = read_report(sim_id)
    summary = report.get("summary", {})
    rows = read_csv_rows(sim_id, "transactions.csv")
    total = int(summary.get("transactions") or len(rows) or 0)
    average_amount = parse_float(summary.get("average_amount"), 0.0)
    international_ratio = parse_float(summary.get("international_transaction_pct"), 0.0) / 100.0
    suspicious_ratio = parse_float(summary.get("suspicious_transaction_pct"), 0.0) / 100.0
    return {
        "total": total,
        "total_transactions": total,
        "average_amount": average_amount,
        "average": average_amount,
        "international": international_ratio,
        "international_ratio": international_ratio,
        "suspicious": suspicious_ratio,
        "suspicious_ratio": suspicious_ratio,
    }


def get_transaction_type_distribution(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "transactions.csv")
    if not rows:
        return {"types": []}
    counts = Counter(row.get("transaction_type", "unknown") for row in rows)
    return {"types": [{"type": key, "count": value} for key, value in counts.most_common(10)]}


def get_channel_distribution(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "transactions.csv")
    if not rows:
        return {"channels": []}
    counts = Counter(row.get("channel", "unknown") for row in rows)
    return {"channels": [{"channel": key, "count": value} for key, value in counts.most_common(10)]}


def get_domestic_vs_international(sim_id: str) -> dict[str, Any]:
    rows = read_csv_rows(sim_id, "transactions.csv")
    if not rows:
        return {"domestic": 0, "international": 0}
    international = sum(1 for row in rows if row.get("sender_country") and row.get("receiver_country") and row.get("sender_country") != row.get("receiver_country"))
    total = len(rows)
    return {"domestic": round((total - international) / total, 4) if total else 0, "international": round(international / total, 4) if total else 0}


def get_daily_activity(sim_id: str) -> dict[str, Any]:
    """Transactions per calendar day."""
    get_simulation_dir(sim_id)
    counts = Counter((row.get("timestamp") or "")[:10] for row in read_csv_rows(sim_id, "transactions.csv"))
    counts.pop("", None)
    return {"daily": [{"day": day, "count": counts[day]} for day in sorted(counts)]}


def get_filter_options(sim_id: str) -> dict[str, Any]:
    """Countries and transaction types that actually occur, for the explorer filters."""
    get_simulation_dir(sim_id)
    rows = read_csv_rows(sim_id, "transactions.csv")
    countries = {c for r in rows for c in (r.get("sender_country"), r.get("receiver_country")) if c}
    return {
        "countries": sorted(countries),
        "transaction_types": sorted({r["transaction_type"] for r in rows if r.get("transaction_type")}),
    }
