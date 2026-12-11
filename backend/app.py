from fastapi import FastAPI, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from typing import Any
import os
from pathlib import Path

from aml_simulator.config import load_env_file

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_env_file(PROJECT_ROOT / ".env")

app = FastAPI(title="SBS Data API", version="0.1")

# Browsers may call the API only from these origins (the Vite dev and preview
# servers by default). Set AML_CORS_ORIGINS="https://a.example,https://b.example"
# to change them; a wildcard is never combined with credentials.
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "AML_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
    ).split(",")
    if origin.strip() and origin.strip() != "*"
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


from backend.guards import STATE_CHANGING, require_json  # noqa: E402,F401  (re-exported)
from backend.live_api import router as live_router  # noqa: E402

app.include_router(live_router)


@app.get("/")
def root():
    return {
        "service": "Synthetic Banking System (SBS) AML API",
        "status": "online",
        "docs": "/docs",
        "health": "/api/health",
        "frontend_dashboard": "http://127.0.0.1:4173",
    }



from backend import live_api  # noqa: E402
from backend.live_api import _check_id, _require_reveal, _window  # noqa: E402
from backend.agents import get_agent_results, get_agent_runs, get_investigation  # noqa: E402
from backend.services import (  # noqa: E402
    behavior_service,
    case_service,
    drift_service,
    investigation_service,
    network_service,
    population_service,
    report_service,
    scenario_service,
    transaction_service,
)

# Every read route serves a rolling bank-time window over the live schema: window = 1h | 24h | 7d | all.
WINDOW = Query("24h", description="1h | 24h | 7d | all (bank time)")


def _serve(build, window: str, *args) -> JSONResponse:
    """Run a read service on the live engine; an unknown id/period is a 404, a bad window a 422."""
    delta = _window(window)
    try:
        return JSONResponse(jsonable_encoder(build(live_api._engine(), delta, *args)))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/overview/summary")
def get_overview_summary(window: str = WINDOW):
    return _serve(report_service.overview_summary, window)


@app.get("/api/population/customer-types")
def get_population_customer_types(window: str = WINDOW):
    return _serve(population_service.customer_types, window)


@app.get("/api/population/income-distribution")
def get_population_income_distribution(window: str = WINDOW):
    return _serve(population_service.income_distribution, window)


@app.get("/api/population/age-distribution")
def get_population_age_distribution(window: str = WINDOW):
    return _serve(population_service.age_distribution, window)


@app.get("/api/population/geography")
def get_population_geography(window: str = WINDOW):
    return _serve(population_service.geography, window)


@app.get("/api/customers")
def get_customers(window: str = WINDOW, limit: int = Query(200, ge=1, le=2000), offset: int = Query(0, ge=0)):
    return _serve(population_service.get_customers, window, limit, offset)


@app.get("/api/transactions")
def get_transactions(window: str = WINDOW, limit: int = Query(100, ge=1, le=5000), offset: int = Query(0, ge=0)):
    return _serve(transaction_service.get_transactions, window, limit, offset)


@app.get("/api/transactions/summary")
def get_transactions_summary(window: str = WINDOW):
    return _serve(transaction_service.get_transactions_summary, window)


@app.get("/api/transactions/activity")
def get_transactions_activity(window: str = WINDOW):
    return _serve(transaction_service.get_daily_activity, window)


@app.get("/api/transactions/types")
def get_transaction_types(window: str = WINDOW):
    return _serve(transaction_service.get_transaction_type_distribution, window)


@app.get("/api/transactions/channels")
def get_transaction_channels(window: str = WINDOW):
    return _serve(transaction_service.get_channel_distribution, window)


@app.get("/api/transactions/domestic-vs-international")
def get_transaction_domestic_vs_international(window: str = WINDOW):
    return _serve(transaction_service.get_domestic_vs_international, window)


@app.get("/api/transactions/list")
def get_transaction_list(
    window: str = WINDOW,
    limit: int = Query(100, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    search: str | None = Query(None, max_length=100),
    country: str | None = Query(None, max_length=10),
    transaction_type: str | None = Query(None, max_length=50),
):
    return _serve(lambda engine, delta: {"simulation_id": investigation_service.LIVE, **transaction_service.get_transactions(
        engine, delta, limit=limit, offset=offset, search=search, country=country, transaction_type=transaction_type,
    )}, window)


@app.get("/api/transactions/filters")
def get_transaction_filters(window: str = WINDOW):
    return _serve(transaction_service.get_filter_options, window)


@app.get("/api/behavior/hourly")
def get_behavior_hourly(window: str = WINDOW):
    return _serve(behavior_service.hourly, window)


@app.get("/api/behavior/device-distribution")
def get_behavior_device_distribution(window: str = WINDOW):
    return _serve(behavior_service.device_distribution, window)


@app.get("/api/behavior/beneficiary-growth")
def get_behavior_beneficiary_growth(window: str = WINDOW):
    return _serve(behavior_service.beneficiary_growth, window)


@app.get("/api/behavior/customer-comparison")
def get_behavior_customer_comparison(
    groupA: str = Query("students", max_length=40),
    groupB: str = Query("employees", max_length=40),
    window: str = WINDOW,
):
    return _serve(behavior_service.customer_comparison, window, groupA, groupB)


@app.get("/api/drift/periods")
def get_drift_periods(window: str = WINDOW):
    return _serve(drift_service.get_periods, window)


@app.get("/api/drift/amounts")
def get_drift_amounts(period: str | None = None, window: str = WINDOW):
    return _serve(drift_service.get_amounts, window, period)


@app.get("/api/drift/channels")
def get_drift_channels(period: str | None = None, window: str = WINDOW):
    return _serve(drift_service.get_channels, window, period)


@app.get("/api/drift/international")
def get_drift_international(period: str | None = None, window: str = WINDOW):
    return _serve(drift_service.get_international, window, period)


@app.get("/api/drift/device-sharing")
def get_drift_device_sharing(period: str | None = None, window: str = WINDOW):
    return _serve(drift_service.get_device_sharing, window, period)


# Scenarios are the answer key (labels.*): hidden unless reveal=true, like /api/live/schemes.
@app.get("/api/scenarios")
def get_scenarios(window: str = WINDOW, reveal: bool = False):
    _require_reveal(reveal)
    return _serve(scenario_service.list_scenarios, window)


@app.get("/api/scenarios/prevalence")
def get_scenario_prevalence(window: str = WINDOW, reveal: bool = False):
    _require_reveal(reveal)
    return _serve(scenario_service.prevalence, window)


@app.get("/api/scenarios/multi-stage")
def get_scenario_multi_stage(id: str = Query(..., alias="id"), window: str = WINDOW, reveal: bool = False):
    _require_reveal(reveal)
    _check_id(id)
    return _serve(lambda engine, delta: {"id": id, **scenario_service.multi_stage(engine, delta, id)}, window)


@app.get("/api/networks/graph")
def get_network_graph(center_account: str | None = Query(None, max_length=64), window: str = WINDOW):
    return _serve(network_service.get_graph, window, center_account)


@app.get("/api/networks/metrics")
def get_network_metrics(window: str = WINDOW):
    return _serve(network_service.get_metrics, window)


@app.get("/api/networks/suspicious-structures")
def get_network_suspicious_structures(window: str = WINDOW):
    return _serve(network_service.get_suspicious_structures, window)


@app.get("/api/investigation-cases")
def investigation_cases(window: str = WINDOW):
    return _serve(investigation_service.list_cases, window)


@app.get("/api/investigation-cases/{case_id}")
def investigation_case(case_id: str):
    _check_id(case_id)
    return _serve(lambda engine, _: investigation_service.get_case(engine, case_id), "all")


@app.get("/api/investigation-cases/{case_id}/narrative")
def investigation_case_narrative(case_id: str):
    _check_id(case_id)
    return _serve(lambda engine, _: investigation_service.get_narrative(engine, case_id), "all")


@app.post("/api/investigation-cases/{case_id}/narrative", dependencies=STATE_CHANGING)
def generate_investigation_case_narrative(case_id: str):
    """Ask the LLM Investigator for a grounded narrative (falls back to a template when no model is reachable)."""
    _check_id(case_id)
    try:
        return _serve(lambda engine, _: investigation_service.generate_narrative(engine, case_id), "all")
    except investigation_service.GenerationInProgress as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/investigation-cases/{case_id}/str")
def investigation_case_str(case_id: str):
    _check_id(case_id)
    try:
        draft = investigation_service.str_draft(live_api._engine(), case_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(
        draft,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="STR_draft_{case_id}.md"'},
    )


@app.get("/api/agents/results")
def agent_results(agent: str | None = Query(None, max_length=40), window: str = WINDOW,
                  limit: int = Query(100, ge=1, le=1000), sort: str = Query("recent", pattern="^(recent|score)$")):
    return _serve(get_agent_results, window, agent, limit, sort)


@app.get("/api/agents/runs")
def agent_runs(window: str = WINDOW):
    return _serve(lambda engine, delta: {"runs": get_agent_runs(engine, delta)}, window)


@app.get("/api/agents/investigations/{result_id}")
def agent_investigation(result_id: str, window: str = WINDOW):
    return _serve(get_investigation, window, result_id)


# Analyst cases: one per alert, in live.cases.
@app.get("/api/cases")
def analyst_cases(window: str = WINDOW, status: str | None = Query(None)):
    try:
        return _serve(lambda engine, delta: {"cases": case_service.list_cases(engine, delta, status=status)}, window)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/cases", dependencies=STATE_CHANGING)
def create_analyst_case(payload: dict[str, Any]):
    alert_id = payload.get("alert_id")
    if not isinstance(alert_id, str):
        raise HTTPException(status_code=422, detail="alert_id (string) is required")
    _check_id(alert_id)
    try:
        case = case_service.create_case(
            live_api._engine(), alert_id, priority=payload.get("priority", "MEDIUM"),
            assignee=payload.get("assignee"), notes=payload.get("notes", ""))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TypeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse(jsonable_encoder(case), status_code=201)


@app.patch("/api/cases/{case_id}", dependencies=STATE_CHANGING)
def update_analyst_case(case_id: str, payload: dict[str, Any]):
    _check_id(case_id)
    try:
        return JSONResponse(jsonable_encoder(case_service.update_case(live_api._engine(), case_id, payload)))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TypeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/health")
def health():
    return JSONResponse({"status": "ok", "available_simulations": []})  # key kept for old clients; always empty
