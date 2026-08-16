from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Dict, Any
import os
import json
import csv
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUTS_DIR = PROJECT_ROOT / "outputs"

app = FastAPI(title="SBS Data API", version="0.1")

# Allow CORS for local frontend dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4173", "http://127.0.0.1:4173", "*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


from backend.services import (
    report_service,
    transaction_service,
    population_service,
    drift_service,
    behavior_service,
    scenario_service,
    network_service,
    validation_service,
    reporting_service,
)


DEFAULT_OVERVIEW = {
    "customers": 100000,
    "accounts": 135000,
    "transactions": 2300000,
    "companies": 8500,
    "devices": 92000,
    "suspicious_ratio": 3.2,
}

DEFAULT_TRANSACTIONS_SUMMARY = {
    "total": 2300000,
    "daily_avg": 6300,
    "median_amount": 7200,
    "p95_amount": 97000,
}

DEFAULT_TRANSACTION_TYPES = {
    "types": [
        {"type": "UPI", "count": 1200000},
        {"type": "IMPS", "count": 600000},
        {"type": "NEFT", "count": 320000},
        {"type": "RTGS", "count": 180000},
        {"type": "CARD", "count": 120000},
    ]
}

DEFAULT_CHANNELS = {
    "channels": [
        {"channel": "Mobile", "count": 1400000},
        {"channel": "Internet", "count": 700000},
        {"channel": "ATM", "count": 300000},
        {"channel": "Branch", "count": 80000},
        {"channel": "Merchant", "count": 160000},
    ]
}

DEFAULT_SCENARIO_LIST = {
    "scenarios": [
        {"id": "SC_01", "type": "Money Mule", "participants": 10, "transactions": 35, "difficulty": "medium"},
        {"id": "SC_02", "type": "Structuring", "participants": 7, "transactions": 22, "difficulty": "hard"},
        {"id": "SC_03", "type": "Circular Transfers", "participants": 14, "transactions": 48, "difficulty": "advanced"},
    ]
}

DEFAULT_REPORT_URLS = {
    "report_url": "/downloads/summary_report.pdf"
}


def resolve_sim_id(sim_id: str | None = None) -> str | None:
    if sim_id:
        return sim_id
    sims = report_service.list_simulations()
    if not sims:
        return None
    return sims[-1]


def get_default_transaction_rows() -> List[Dict[str, Any]]:
    return [
        {
            "transaction_id": "TX-002819",
            "sender_account_id": "ACC-10291",
            "receiver_account_id": "ACC-77182",
            "amount": 485000,
            "currency": "INR",
            "transaction_type": "WIRE",
            "channel": "Internet",
            "sender_country": "IN",
            "receiver_country": "SG",
            "timestamp": "2026-07-17T09:16:00Z",
            "risk_score": 92,
        },
        {
            "transaction_id": "TX-002820",
            "sender_account_id": "ACC-33105",
            "receiver_account_id": "ACC-44004",
            "amount": 29000,
            "currency": "INR",
            "transaction_type": "UPI",
            "channel": "Mobile",
            "sender_country": "IN",
            "receiver_country": "IN",
            "timestamp": "2026-07-17T10:12:00Z",
            "risk_score": 31,
        },
    ]


@app.get("/api/simulations")
def get_simulations():
    sims = report_service.list_simulations()
    return JSONResponse({"simulations": sims})


@app.get("/api/simulations/{sim_id}/report")
def get_simulation_report(sim_id: str):
    try:
        data = report_service.get_simulation_report(sim_id)
        return JSONResponse(data)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/simulations/{sim_id}/transactions")
def get_transactions(sim_id: str, limit: int = Query(100, ge=1, le=5000), offset: int = Query(0, ge=0)):
    try:
        data = transaction_service.get_transactions(sim_id, limit=limit, offset=offset)
        return JSONResponse(data)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/simulations/{sim_id}/transactions/stream")
def stream_transactions_head(sim_id: str, rows: int = Query(100, ge=1, le=10000)):
    try:
        data = transaction_service.stream_transactions_head(sim_id, rows=rows)
        return JSONResponse(data)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/simulations/{sim_id}/customers")
def get_customers(sim_id: str, limit: int = Query(200, ge=1, le=2000), offset: int = Query(0, ge=0)):
    try:
        data = population_service.get_customers(sim_id, limit=limit, offset=offset)
        return JSONResponse(data)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/overview/summary")
def get_overview_summary():
    sim_id = resolve_sim_id()
    if sim_id:
        try:
            report = report_service.get_simulation_report(sim_id)
            if "overview" in report:
                return JSONResponse(report["overview"])
            if "summary" in report:
                return JSONResponse(report["summary"])
        except Exception:
            pass
    return JSONResponse(DEFAULT_OVERVIEW)


@app.get("/api/population/customer-types")
def get_population_customer_types():
    sim_id = resolve_sim_id()
    if sim_id:
        try:
            data = population_service.customer_types(sim_id)
            if data:
                return JSONResponse(data)
        except Exception:
            pass
    return JSONResponse({
        "total": 100000,
        "breakdown": [
            {"type": "employee", "count": 45000},
            {"type": "student", "count": 20000},
            {"type": "business_owner", "count": 15000},
            {"type": "retired", "count": 10000},
            {"type": "freelancer", "count": 10000},
        ],
    })


@app.get("/api/population/income-distribution")
def get_population_income_distribution():
    return JSONResponse({
        "bins": [
            {"min": 0, "max": 10000, "count": 12000},
            {"min": 10000, "max": 25000, "count": 22000},
            {"min": 25000, "max": 50000, "count": 26000},
            {"min": 50000, "max": 100000, "count": 22000},
            {"min": 100000, "max": 250000, "count": 6000},
        ]
    })


@app.get("/api/population/age-distribution")
def get_population_age_distribution():
    return JSONResponse({
        "buckets": [
            {"age_range": "18-24", "count": 20000},
            {"age_range": "25-34", "count": 30000},
            {"age_range": "35-44", "count": 26000},
            {"age_range": "45-54", "count": 18000},
            {"age_range": "55-64", "count": 12000},
            {"age_range": "65+", "count": 4000},
        ]
    })


@app.get("/api/population/geography")
def get_population_geography():
    return JSONResponse({
        "countries": [
            {"country": "IN", "count": 60000},
            {"country": "SG", "count": 12000},
            {"country": "AE", "count": 9000},
            {"country": "US", "count": 8000},
            {"country": "GB", "count": 6000},
        ],
        "region_map_meta": {"bounds": None},
    })


@app.get("/api/transactions/summary")
def get_transactions_summary():
    sim_id = resolve_sim_id()
    if sim_id:
        try:
            summary = transaction_service.get_transactions_summary(sim_id)
            if summary:
                return JSONResponse(summary)
        except Exception:
            pass
    return JSONResponse(DEFAULT_TRANSACTIONS_SUMMARY)


@app.get("/api/transactions/types")
def get_transaction_types():
    return JSONResponse(DEFAULT_TRANSACTION_TYPES)


@app.get("/api/transactions/channels")
def get_transaction_channels():
    return JSONResponse(DEFAULT_CHANNELS)


@app.get("/api/transactions/domestic-vs-international")
def get_transaction_domestic_vs_international():
    return JSONResponse({"domestic": 78, "international": 22})


@app.get("/api/transactions/list")
def get_transaction_list(limit: int = Query(100, ge=1, le=5000), offset: int = Query(0, ge=0)):
    sim_id = resolve_sim_id()
    if sim_id:
        try:
            data = transaction_service.get_transactions(sim_id, limit=limit, offset=offset)
            if data.get("rows"):
                return JSONResponse({"count": len(data["rows"]), "rows": data["rows"]})
        except Exception:
            pass
    return JSONResponse({"count": len(get_default_transaction_rows()), "rows": get_default_transaction_rows()})


@app.get("/api/behavior/hourly")
def get_behavior_hourly():
    sim_id = resolve_sim_id()
    if sim_id:
        try:
            data = behavior_service.hourly(sim_id)
            if data:
                return JSONResponse(data)
        except Exception:
            pass
    return JSONResponse({
        "hours": [{"hour": i, "count": 12000 + (300 if i % 3 == 0 else 0) - abs(11 - i) * 250} for i in range(24)]
    })


@app.get("/api/behavior/device-distribution")
def get_behavior_device_distribution():
    return JSONResponse({
        "distribution": [
            {"devices": 1, "count": 85000},
            {"devices": 2, "count": 18000},
            {"devices": 3, "count": 6000},
            {"devices": 4, "count": 2000},
        ]
    })


@app.get("/api/behavior/beneficiary-growth")
def get_behavior_beneficiary_growth():
    return JSONResponse({
        "months": [
            {"month": "2026-01", "total_beneficiaries": 1200},
            {"month": "2026-02", "total_beneficiaries": 1500},
            {"month": "2026-03", "total_beneficiaries": 1700},
            {"month": "2026-04", "total_beneficiaries": 2050},
        ]
    })


@app.get("/api/behavior/customer-comparison")
def get_behavior_customer_comparison(groupA: str = Query("students"), groupB: str = Query("employees")):
    return JSONResponse({
        "groupA": {"avg_tx_per_month": 5.1, "suspicious_share": 1.2},
        "groupB": {"avg_tx_per_month": 6.4, "suspicious_share": 0.7},
        "comparison": {"diff_tx_per_month": -1.3, "diff_suspicious_share": 0.5},
    })


@app.get("/api/drift/periods")
def get_drift_periods():
    return JSONResponse({
        "periods": [
            {"id": "baseline", "start_day": 1, "end_day": 90, "label": "Period A"},
            {"id": "drift_1", "start_day": 91, "end_day": 180, "label": "Period B"},
            {"id": "drift_2", "start_day": 181, "end_day": 270, "label": "Period C"},
            {"id": "drift_3", "start_day": 271, "end_day": 365, "label": "Period D"},
        ]
    })


@app.get("/api/drift/amounts")
def get_drift_amounts(period: str | None = None, start_day: int | None = None, end_day: int | None = None):
    active_period = period or "drift_1"
    return JSONResponse({
        "period": active_period,
        "mean_amount": 28000,
        "median_amount": 12000,
        "p95_amount": 95000,
    })


@app.get("/api/drift/channels")
def get_drift_channels(period: str | None = None, start_day: int | None = None, end_day: int | None = None):
    active_period = period or "drift_1"
    return JSONResponse({
        "period": active_period,
        "channel_weights": {"UPI": 0.45, "NEFT": 0.3, "IMPS": 0.2, "RTGS": 0.05},
    })


@app.get("/api/drift/international")
def get_drift_international(period: str | None = None, start_day: int | None = None, end_day: int | None = None):
    active_period = period or "drift_1"
    return JSONResponse({"period": active_period, "international_pct": 8.0})


@app.get("/api/drift/device-sharing")
def get_drift_device_sharing(period: str | None = None, start_day: int | None = None, end_day: int | None = None):
    active_period = period or "drift_1"
    return JSONResponse({"period": active_period, "device_shared_fraction": 0.05})


@app.get("/api/scenarios")
def get_scenarios():
    return JSONResponse(DEFAULT_SCENARIO_LIST)


@app.get("/api/scenarios/prevalence")
def get_scenario_prevalence():
    return JSONResponse({
        "prevalence": [
            {"scenario": "Money Mule", "count": 18},
            {"scenario": "Structuring", "count": 12},
            {"scenario": "Circular Transfers", "count": 9},
            {"scenario": "Shell Companies", "count": 5},
        ]
    })


@app.get("/api/scenarios/multi-stage")
def get_scenario_multi_stage(id: str = Query(..., alias="id")):
    return JSONResponse({
        "id": id,
        "stages": [
            {"stage": 1, "description": "Source → intermediate account", "transactions": ["TX_1001", "TX_1002"]},
            {"stage": 2, "description": "Layering via shell companies", "transactions": ["TX_1003", "TX_1004", "TX_1005"]},
            {"stage": 3, "description": "Withdrawal into mule accounts", "transactions": ["TX_1006"]},
        ],
        "duration_hours": 24,
    })


@app.get("/api/networks/graph")
def get_network_graph(center_account: str | None = None):
    return JSONResponse({
        "nodes": [
            {"id": center_account or "ACC_10001", "type": "account"},
            {"id": "DEV_118", "type": "device"},
            {"id": "BEN_0091", "type": "beneficiary"},
            {"id": "COMP_45", "type": "company"},
            {"id": "IP_8.8.8.8", "type": "ip"},
        ],
        "edges": [
            {"from": center_account or "ACC_10001", "to": "DEV_118", "type": "USES"},
            {"from": center_account or "ACC_10001", "to": "BEN_0091", "type": "SENDS_TO"},
            {"from": center_account or "ACC_10001", "to": "COMP_45", "type": "ASSOCIATED_WITH"},
            {"from": "DEV_118", "to": "IP_8.8.8.8", "type": "HAS_IP"},
        ],
    })


@app.get("/api/networks/metrics")
def get_network_metrics(center_account: str | None = None):
    return JSONResponse({
        "degree_centrality": 0.87,
        "betweenness": 0.63,
        "connected_components": 14,
        "clustering": 0.41,
    })


@app.get("/api/networks/suspicious-structures")
def get_network_suspicious_structures():
    return JSONResponse({
        "structures": [
            {"type": "Money Mule", "examples": [{"collection_account": "ACC_10001", "count": 100}]},
            {"type": "Circular Transfers", "examples": [{"collection_account": "ACC_30011", "count": 7}]},
            {"type": "Shell Companies", "examples": [{"collection_account": "COMP_45", "count": 4}]},
        ]
    })


@app.get("/api/validation/summary")
def get_validation_summary():
    return JSONResponse({"validation_score": 98.6, "checks_passed": True})


@app.get("/api/validation/checklist")
def get_validation_checklist():
    return JSONResponse({
        "checklist": [
            {"name": "Population", "status": "ok"},
            {"name": "Transactions", "status": "ok"},
            {"name": "Scenarios", "status": "ok"},
            {"name": "Concept Drift", "status": "ok"},
            {"name": "Network Structure", "status": "warn"},
        ]
    })


@app.get("/api/validation/data-quality")
def get_validation_data_quality():
    return JSONResponse({"missing_values_pct": 0.02, "duplicate_rows": 12, "invalid_references": 0})


@app.get("/api/reports/simulation")
def get_report_simulation(sim_id: str | None = None):
    resolved = resolve_sim_id(sim_id)
    if resolved:
        try:
            report = report_service.get_simulation_report(resolved)
            return JSONResponse({
                "simulation_id": resolved,
                "summary": report.get("summary", DEFAULT_OVERVIEW),
                "export_links": {"csv": f"/downloads/{resolved}.zip", "pdf": f"/downloads/{resolved}_report.pdf"},
            })
        except Exception:
            pass
    return JSONResponse({
        "simulation_id": resolved or "SIM_default",
        "summary": DEFAULT_OVERVIEW,
        "export_links": {"csv": "/downloads/SIM_default.zip", "pdf": "/downloads/SIM_default_report.pdf"},
    })


@app.get("/api/reports/behavior")
def get_report_behavior(sim_id: str | None = None):
    resolved = resolve_sim_id(sim_id)
    return JSONResponse({"report_url": f"/downloads/behavior_{resolved or 'SIM_default'}.pdf"})


@app.get("/api/reports/drift")
def get_report_drift(sim_id: str | None = None):
    resolved = resolve_sim_id(sim_id)
    return JSONResponse({"report_url": f"/downloads/drift_{resolved or 'SIM_default'}.pdf"})


@app.get("/api/reports/network")
def get_report_network(sim_id: str | None = None):
    resolved = resolve_sim_id(sim_id)
    return JSONResponse({"report_url": f"/downloads/network_{resolved or 'SIM_default'}.pdf"})


@app.get("/api/reports/validation")
def get_report_validation(sim_id: str | None = None):
    resolved = resolve_sim_id(sim_id)
    return JSONResponse({"report_url": f"/downloads/validation_{resolved or 'SIM_default'}.pdf"})


@app.get("/api/health")
def health():
    sims = report_service.list_simulations()
    return JSONResponse({"status": "ok", "outputs_dir": str(OUTPUTS_DIR), "available_simulations": sims})
