from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from typing import Any
import os
from pathlib import Path

from aml_simulator.config import load_env_file

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_env_file(PROJECT_ROOT / ".env")
OUTPUTS_DIR = PROJECT_ROOT / "outputs"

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


def require_json(request: Request) -> None:
    """State-changing requests must be JSON.

    A cross-site HTML form or simple fetch can POST without a CORS preflight, so CORS
    alone does not stop another website from triggering these endpoints (some of which
    run models or spend API credit). Requiring application/json forces a preflight,
    which the explicit CORS origin list refuses for unknown sites.
    """
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")


STATE_CHANGING = [Depends(require_json)]


@app.get("/")
def root():
    return {
        "service": "Synthetic Banking System (SBS) AML API",
        "status": "online",
        "docs": "/docs",
        "health": "/api/health",
        "frontend_dashboard": "http://127.0.0.1:4173",
    }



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
from backend.agents import get_agent_results, get_agent_runs, get_investigation, run_agents
from backend.services.case_service import create_case, list_cases, update_case
from backend.services import investigation_service
from aml_simulator.simulator import AMLSimulator, StorageExportError


def resolve_sim_id(sim_id: str | None = None) -> str | None:
    """The requested simulation, or the newest complete one."""
    if sim_id:
        return sim_id
    sims = report_service.list_simulations()
    return sims[-1] if sims else None


def _serve(sim_id: str | None, build, *args, **kwargs) -> JSONResponse:
    """Serve real data for a simulation. Never substitutes demo numbers: no
    simulation -> 404, missing data -> 404, anything else -> 500."""
    resolved = resolve_sim_id(sim_id)
    if not resolved:
        raise HTTPException(status_code=404, detail="No simulations available. Generate one first.")
    try:
        return JSONResponse(build(resolved, *args, **kwargs))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/simulations")
def get_simulations():
    sims = report_service.list_simulations()
    return JSONResponse({"simulations": sims})


@app.post("/api/simulations/generate", dependencies=STATE_CHANGING)
def generate_simulation():
    simulator = AMLSimulator(str(PROJECT_ROOT / "config" / "simulation.yaml"))
    warning = None
    try:
        output_dir = simulator.run(str(OUTPUTS_DIR))
    except StorageExportError as exc:
        # Files are complete and usable; only the optional database export failed.
        output_dir = OUTPUTS_DIR / simulator.simulation_id
        warning = str(exc)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Simulation generation failed: {exc}") from exc
    return JSONResponse({"simulation_id": output_dir.name, "output_dir": str(output_dir), "warning": warning})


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


@app.post("/api/simulations/{sim_id}/agents/run", dependencies=STATE_CHANGING)
def execute_agents(sim_id: str):
    try:
        return JSONResponse(run_agents(sim_id))
    except (FileNotFoundError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/agents/results")
def agent_results(
    agent: str | None = Query(None),
    sim_id: str | None = Query(None),
    run_id: str | None = Query(None),
    limit: int = Query(100, ge=1, le=1000),
):
    try:
        return JSONResponse(get_agent_results(agent_name=agent, limit=limit, sim_id=sim_id, run_id=run_id))
    except (FileNotFoundError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/agents/runs")
def agent_runs(sim_id: str | None = Query(None)):
    try:
        return JSONResponse({"runs": get_agent_runs(sim_id=sim_id)})
    except (FileNotFoundError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/agents/investigations/{result_id}")
def agent_investigation(
    result_id: str,
    sim_id: str = Query(...),
    run_id: str | None = Query(None),
):
    try:
        return JSONResponse(get_investigation(result_id, sim_id, run_id=run_id))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (RuntimeError, ImportError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/agents/cases")
def agent_cases(sim_id: str = Query(...), status: str | None = Query(None)):
    try:
        return JSONResponse({"cases": list_cases(sim_id, status=status)})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/agents/cases", dependencies=STATE_CHANGING)
def create_agent_case(payload: dict[str, Any]):
    try:
        return JSONResponse(create_case(
            sim_id=payload["simulation_id"],
            result_id=payload["result_id"],
            run_id=payload.get("run_id"),
            priority=payload.get("priority", "MEDIUM"),
            assignee=payload.get("assignee"),
            notes=payload.get("notes", ""),
        ), status_code=201)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=f"missing field: {exc.args[0]}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.patch("/api/agents/cases/{case_id}", dependencies=STATE_CHANGING)
def update_agent_case(case_id: str, payload: dict[str, Any]):
    try:
        return JSONResponse(update_case(case_id, payload["simulation_id"], payload))
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=f"missing field: {exc.args[0]}") from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/simulations/{sim_id}/transactions/stream")
def stream_transactions_head(sim_id: str, rows: int = Query(100, ge=1, le=10000)):
    try:
        data = transaction_service.stream_transactions_head(sim_id, rows=rows)
        return JSONResponse(data)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/simulations/{sim_id}/investigation-cases")
def investigation_cases(sim_id: str):
    try:
        return JSONResponse(investigation_service.list_cases(sim_id))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/simulations/{sim_id}/investigation-cases/{case_id}")
def investigation_case(sim_id: str, case_id: str):
    try:
        return JSONResponse(investigation_service.get_case(sim_id, case_id))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/simulations/{sim_id}/investigation-cases/{case_id}/narrative")
def investigation_case_narrative(sim_id: str, case_id: str):
    try:
        return JSONResponse(investigation_service.get_narrative(sim_id, case_id))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/simulations/{sim_id}/investigation-cases/{case_id}/narrative", dependencies=STATE_CHANGING)
def generate_investigation_case_narrative(sim_id: str, case_id: str):
    """Ask the LLM Investigator for a grounded narrative (falls back to a template without credentials)."""
    try:
        return JSONResponse(investigation_service.generate_narrative(sim_id, case_id))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except investigation_service.GenerationInProgress as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/simulations/{sim_id}/investigation-cases/{case_id}/str")
def investigation_case_str(sim_id: str, case_id: str):
    try:
        draft = investigation_service.str_draft(sim_id, case_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return Response(
        draft,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="STR_draft_{sim_id}_{case_id}.md"'},
    )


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
def get_overview_summary(sim_id: str | None = Query(None)):
    return _serve(sim_id, lambda sid: report_service.get_simulation_report(sid).get("summary", {}))


@app.get("/api/population/customer-types")
def get_population_customer_types(sim_id: str | None = Query(None)):
    return _serve(sim_id, population_service.customer_types)


@app.get("/api/population/income-distribution")
def get_population_income_distribution(sim_id: str | None = Query(None)):
    return _serve(sim_id, population_service.income_distribution)


@app.get("/api/population/age-distribution")
def get_population_age_distribution(sim_id: str | None = Query(None)):
    return _serve(sim_id, population_service.age_distribution)


@app.get("/api/population/geography")
def get_population_geography(sim_id: str | None = Query(None)):
    return _serve(sim_id, population_service.geography)


@app.get("/api/transactions/summary")
def get_transactions_summary(sim_id: str | None = Query(None)):
    return _serve(sim_id, transaction_service.get_transactions_summary)


@app.get("/api/transactions/activity")
def get_transactions_activity(sim_id: str | None = Query(None)):
    return _serve(sim_id, transaction_service.get_daily_activity)


@app.get("/api/transactions/types")
def get_transaction_types(sim_id: str | None = Query(None)):
    return _serve(sim_id, transaction_service.get_transaction_type_distribution)


@app.get("/api/transactions/channels")
def get_transaction_channels(sim_id: str | None = Query(None)):
    return _serve(sim_id, transaction_service.get_channel_distribution)


@app.get("/api/transactions/domestic-vs-international")
def get_transaction_domestic_vs_international(sim_id: str | None = Query(None)):
    return _serve(sim_id, transaction_service.get_domestic_vs_international)


@app.get("/api/transactions/list")
def get_transaction_list(
    sim_id: str | None = Query(None),
    limit: int = Query(100, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    search: str | None = Query(None, max_length=100),
    date_range: str | None = Query(None, pattern="^(7|30)$"),
    country: str | None = Query(None, max_length=10),
    transaction_type: str | None = Query(None, max_length=50),
):
    return _serve(sim_id, lambda sid: {"simulation_id": sid, **transaction_service.get_transactions(
        sid, limit=limit, offset=offset, search=search, date_range=date_range,
        country=country, transaction_type=transaction_type,
    )})


@app.get("/api/transactions/filters")
def get_transaction_filters(sim_id: str | None = Query(None)):
    return _serve(sim_id, transaction_service.get_filter_options)


@app.get("/api/behavior/hourly")
def get_behavior_hourly(sim_id: str | None = Query(None)):
    return _serve(sim_id, behavior_service.hourly)


@app.get("/api/behavior/device-distribution")
def get_behavior_device_distribution(sim_id: str | None = Query(None)):
    return _serve(sim_id, behavior_service.device_distribution)


@app.get("/api/behavior/beneficiary-growth")
def get_behavior_beneficiary_growth(sim_id: str | None = Query(None)):
    return _serve(sim_id, behavior_service.beneficiary_growth)


@app.get("/api/behavior/customer-comparison")
def get_behavior_customer_comparison(
    groupA: str = Query("students", max_length=40),
    groupB: str = Query("employees", max_length=40),
    sim_id: str | None = Query(None),
):
    return _serve(sim_id, behavior_service.customer_comparison, groupA, groupB)


@app.get("/api/drift/periods")
def get_drift_periods(sim_id: str | None = Query(None)):
    return _serve(sim_id, drift_service.get_periods)


@app.get("/api/drift/amounts")
def get_drift_amounts(period: str | None = None, sim_id: str | None = Query(None)):
    return _serve(sim_id, drift_service.get_amounts, period)


@app.get("/api/drift/channels")
def get_drift_channels(period: str | None = None, sim_id: str | None = Query(None)):
    return _serve(sim_id, drift_service.get_channels, period)


@app.get("/api/drift/international")
def get_drift_international(period: str | None = None, sim_id: str | None = Query(None)):
    return _serve(sim_id, drift_service.get_international, period)


@app.get("/api/drift/device-sharing")
def get_drift_device_sharing(period: str | None = None, sim_id: str | None = Query(None)):
    return _serve(sim_id, drift_service.get_device_sharing, period)


@app.get("/api/scenarios")
def get_scenarios(sim_id: str | None = Query(None)):
    return _serve(sim_id, scenario_service.list_scenarios)


@app.get("/api/scenarios/prevalence")
def get_scenario_prevalence(sim_id: str | None = Query(None)):
    return _serve(sim_id, scenario_service.prevalence)


@app.get("/api/scenarios/multi-stage")
def get_scenario_multi_stage(id: str = Query(..., alias="id"), sim_id: str | None = Query(None)):
    return _serve(sim_id, lambda sid: {"id": id, **scenario_service.multi_stage(sid, scenario_id=id)})


@app.get("/api/networks/graph")
def get_network_graph(center_account: str | None = Query(None, max_length=64), sim_id: str | None = Query(None)):
    return _serve(sim_id, network_service.get_graph, center_account)


@app.get("/api/networks/metrics")
def get_network_metrics(sim_id: str | None = Query(None)):
    return _serve(sim_id, network_service.get_metrics)


@app.get("/api/networks/suspicious-structures")
def get_network_suspicious_structures(sim_id: str | None = Query(None)):
    return _serve(sim_id, network_service.get_suspicious_structures)


@app.get("/api/validation/summary")
def get_validation_summary(sim_id: str | None = Query(None)):
    return _serve(sim_id, validation_service.summary)


@app.get("/api/validation/checklist")
def get_validation_checklist(sim_id: str | None = Query(None)):
    return _serve(sim_id, validation_service.checklist)


@app.get("/api/validation/data-quality")
def get_validation_data_quality(sim_id: str | None = Query(None)):
    return _serve(sim_id, validation_service.data_quality)


@app.get("/api/reports/simulation")
def get_report_simulation(sim_id: str | None = None):
    return _serve(sim_id, reporting_service.simulation_report)


@app.get("/api/reports/behavior")
def get_report_behavior(sim_id: str | None = None):
    return _serve(sim_id, reporting_service.behavior_report)


@app.get("/api/reports/drift")
def get_report_drift(sim_id: str | None = None):
    return _serve(sim_id, reporting_service.drift_report)


@app.get("/api/reports/network")
def get_report_network(sim_id: str | None = None):
    return _serve(sim_id, lambda sid: {**network_service.get_metrics(sid), "report_url": reporting_service.file_url(sid, "dashboard.html")})


@app.get("/api/reports/validation")
def get_report_validation(sim_id: str | None = None):
    return _serve(sim_id, lambda sid: {"summary": validation_service.summary(sid), "report_url": reporting_service.file_url(sid, "simulation_validation.txt")})


@app.get("/api/simulations/{sim_id}/files/{name}")
def download_simulation_file(sim_id: str, name: str):
    try:
        path = reporting_service.resolve_file(sim_id, name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, filename=f"{sim_id}_{name}")


@app.get("/api/health")
def health():
    sims = report_service.list_simulations()
    return JSONResponse({"status": "ok", "available_simulations": sims})
