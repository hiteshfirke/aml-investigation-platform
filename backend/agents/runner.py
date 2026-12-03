from __future__ import annotations

import json
import math
import os
import uuid
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import bindparam, create_engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError

from backend.agents import decision, transaction_model
from backend.agents.decision import decision_agent
from backend.agents.scoring import (
    anomaly_agent,
    behavior_agent,
    ml_transaction_agent,
    combined_risk_agent,
    graph_agent,
    osint_agent,
    scenario_agent,
    similarity_agent,
    transaction_agent,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _json_safe(value: Any) -> Any:
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value


def _postgres_uri() -> str:
    uri = os.getenv("SBS_POSTGRES_URI") or os.getenv("AML_POSTGRES_URI")
    if uri:
        return uri
    try:
        import yaml
        config = yaml.safe_load((PROJECT_ROOT / "config" / "simulation.yaml").read_text(encoding="utf-8"))
        return config["storage"]["postgres"]["uri"]
    except (OSError, KeyError, TypeError) as exc:
        raise RuntimeError("PostgreSQL URI is not configured") from exc


def postgres_engine() -> Any:
    """Engine for a reachable database, or RuntimeError (served as 503) explaining why not."""
    try:
        engine = create_engine(_postgres_uri())
        with engine.connect():
            pass
        return engine
    except (ImportError, SQLAlchemyError) as exc:
        raise RuntimeError(
            f"PostgreSQL is not reachable ({type(exc).__name__}). Agent findings and cases are stored "
            "in PostgreSQL; set AML_POSTGRES_URI to a running database."
        ) from exc


def _read_table(engine: Any, table: str, sim_id: str) -> list[dict[str, Any]]:
    query = text(f'SELECT * FROM public."{table}" WHERE simulation_id = :simulation_id')
    frame = pd.read_sql_query(query, con=engine, params={"simulation_id": sim_id})
    # SQL NULL arrives as NaN; agents test missing values with `not value`, which NaN passes.
    return frame.astype(object).where(frame.notna(), None).to_dict("records")


def _neo4j_metrics(sim_id: str) -> dict[str, Any]:
    try:
        import yaml

        config = yaml.safe_load(
            (PROJECT_ROOT / "config" / "simulation.yaml").read_text(encoding="utf-8")
        )
        neo4j_config = config.get("storage", {}).get("neo4j", {}) or {}
    except (OSError, TypeError):
        neo4j_config = {}
    uri = os.getenv("AML_NEO4J_URI") or neo4j_config.get("uri")
    user = os.getenv("AML_NEO4J_USER") or neo4j_config.get("username", "neo4j")
    password = os.getenv("AML_NEO4J_PASSWORD")
    if not uri or not password:
        return {"hotspots": []}
    from neo4j import GraphDatabase
    from neo4j.exceptions import Neo4jError
    try:
        with GraphDatabase.driver(uri, auth=(user, password)) as driver:
            database = os.getenv("AML_NEO4J_DATABASE") or neo4j_config.get("database") or "neo4j"
            with driver.session(database=database) as session:
                records = session.run(
                    "MATCH (n)-[r]->(m) "
                    "WHERE n.simulation_id = $simulation_id "
                    "AND m.simulation_id = $simulation_id "
                    "AND r.simulation_id = $simulation_id "
                    "WITH n, count(r) AS degree, "
                    "collect(DISTINCT coalesce(m.account_id, m.customer_id, m.company_id, m.device_id, "
                    "m.beneficiary_id, m.merchant_id, m.ip_id)) [..10] AS neighbors "
                    "WHERE degree >= 3 "
                    "RETURN labels(n)[0] AS entity_type, "
                    "coalesce(n.account_id, n.customer_id, n.company_id, n.device_id, "
                    "n.beneficiary_id, n.merchant_id, n.ip_id) AS entity_id, degree, neighbors "
                    "ORDER BY degree DESC LIMIT 100",
                    simulation_id=sim_id,
                )
                return {"hotspots": [record.data() for record in records if record["entity_id"]]}
    except (Neo4jError, ExceptionGroup) as exc:
        return {"hotspots": [], "warning": f"Neo4j unavailable: {exc}"}


def run_agents(sim_id: str) -> dict[str, Any]:
    engine = postgres_engine()
    run_id = f"RUN_{uuid.uuid4().hex[:12]}"
    try:
        transactions = (
            _read_table(engine, "transactions", sim_id)
            if inspect(engine).has_table("transactions", schema="public") else []
        )
        if not transactions:
            raise RuntimeError(
                f"Simulation {sim_id} is not in PostgreSQL (it was probably generated while the database "
                "was unreachable). Generate a new simulation with the database running."
            )
        with engine.begin() as connection:
            connection.execute(text(
                'ALTER TABLE public."agent_results" '
                'ADD COLUMN IF NOT EXISTS "run_id" VARCHAR(64)'
            ))
            connection.execute(text(
                'CREATE INDEX IF NOT EXISTS idx_public_agent_results_run_id '
                'ON public."agent_results" ("run_id")'
            ))
        logins = _read_table(engine, "login_events", sim_id)
        companies = _read_table(engine, "companies", sim_id)
        beneficiaries = _read_table(engine, "beneficiaries", sim_id)
        accounts = _read_table(engine, "accounts", sim_id)
        # The trained model replaces the rule-based Transaction Agent when present.
        model = transaction_model.load()
        results = ml_transaction_agent(transactions, accounts, model) if model else transaction_agent(transactions)
        results.extend(behavior_agent(transactions, logins))
        results.extend(anomaly_agent(transactions, accounts))
        results.extend(graph_agent(_neo4j_metrics(sim_id)))
        results.extend(similarity_agent(transactions))
        results.extend(osint_agent(companies, beneficiaries))
        results.extend(scenario_agent(transactions, accounts))
        # Learned fusion with risk levels when weights are present; otherwise the simple combiner.
        weights = decision.load()
        results.extend(decision_agent(results, transactions, weights) if weights else combined_risk_agent(results))
        if results:
            result_frame = pd.DataFrame(results)
            result_frame["simulation_id"] = sim_id
            result_frame["run_id"] = run_id
            result_frame.to_sql("agent_results", con=engine, schema="public", if_exists="append", index=False)
        return {
            "simulation_id": sim_id,
            "run_id": run_id,
            "count": len(results),
            "agents": sorted({row["agent_name"] for row in results}),
        }
    finally:
        engine.dispose()


def get_agent_results(
    agent_name: str | None = None,
    limit: int = 100,
    sim_id: str | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    engine = postgres_engine()
    try:
        query = "SELECT result_id, simulation_id, run_id, entity_type, entity_id, agent_name, result_type, result_data, created_at FROM public.agent_results"
        params: dict[str, Any] = {}
        conditions = []
        if sim_id:
            conditions.append("simulation_id = :simulation_id")
            params["simulation_id"] = sim_id
        if agent_name:
            conditions.append("agent_name = :agent_name")
            params["agent_name"] = agent_name
        if run_id:
            conditions.append("run_id = :run_id")
            params["run_id"] = run_id
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY created_at DESC LIMIT :limit"
        rows = pd.read_sql_query(text(query), con=engine, params={**params, "limit": limit}).to_dict("records")
        for row in rows:
            row["result_data"] = json.loads(row["result_data"])
            if hasattr(row.get("created_at"), "isoformat"):
                row["created_at"] = row["created_at"].isoformat()
        return _json_safe({"count": len(rows), "results": rows})
    finally:
        engine.dispose()


def get_agent_runs(sim_id: str | None = None) -> list[dict[str, Any]]:
    engine = postgres_engine()
    try:
        conditions = ["run_id IS NOT NULL"]
        params: dict[str, Any] = {}
        if sim_id:
            conditions.append("simulation_id = :simulation_id")
            params["simulation_id"] = sim_id
        query = (
            "SELECT run_id, simulation_id, MAX(created_at) AS created_at, COUNT(*) AS finding_count "
            "FROM public.agent_results "
            f"WHERE {' AND '.join(conditions)} "
            "GROUP BY run_id, simulation_id ORDER BY MAX(created_at) DESC"
        )
        rows = pd.read_sql(text(query), engine, params=params).to_dict(orient="records")
        for row in rows:
            if hasattr(row.get("created_at"), "isoformat"):
                row["created_at"] = row["created_at"].isoformat()
        return rows
    finally:
        engine.dispose()


def get_investigation(result_id: str, sim_id: str, run_id: str | None = None) -> dict[str, Any]:
    """Return the finding and simulation-scoped evidence used to investigate it."""
    engine = postgres_engine()
    try:
        conditions = ["result_id = :result_id", "simulation_id = :simulation_id"]
        params: dict[str, Any] = {"result_id": result_id, "simulation_id": sim_id}
        if run_id:
            conditions.append("run_id = :run_id")
            params["run_id"] = run_id
        finding_rows = pd.read_sql_query(
            text(
                "SELECT result_id, simulation_id, run_id, entity_type, entity_id, "
                "agent_name, result_type, result_data, created_at "
                "FROM public.agent_results WHERE " + " AND ".join(conditions)
            ),
            engine,
            params=params,
        ).to_dict("records")
        if not finding_rows:
            raise FileNotFoundError("Agent finding was not found for this simulation and run")

        finding = finding_rows[0]
        finding["result_data"] = json.loads(finding["result_data"])
        if hasattr(finding.get("created_at"), "isoformat"):
            finding["created_at"] = finding["created_at"].isoformat()
        entity_id = finding["entity_id"]
        agent_name = finding["agent_name"]

        evidence: dict[str, Any] = {"transactions": [], "logins": [], "graph_neighbors": []}
        if agent_name == "transaction":
            transaction_query = text(
                'SELECT * FROM public."transactions" '
                'WHERE simulation_id = :simulation_id AND transaction_id = :entity_id'
            )
            evidence["transactions"] = _json_rows(pd.read_sql_query(
                transaction_query, engine, params={"simulation_id": sim_id, "entity_id": entity_id}
            ))
        elif agent_name in {"behavior", "similarity", "decision"}:
            evidence["transactions"] = _json_rows(pd.read_sql_query(
                text(
                    'SELECT * FROM public."transactions" '
                    'WHERE simulation_id = :simulation_id AND sender_account_id = :entity_id '
                    'ORDER BY timestamp DESC LIMIT 25'
                ),
                engine,
                params={"simulation_id": sim_id, "entity_id": entity_id},
            ))
            evidence["logins"] = _json_rows(pd.read_sql_query(
                text(
                    'SELECT * FROM public."login_events" '
                    'WHERE simulation_id = :simulation_id AND account_id = :entity_id '
                    'ORDER BY timestamp DESC LIMIT 25'
                ),
                engine,
                params={"simulation_id": sim_id, "entity_id": entity_id},
            ))
        elif agent_name == "osint":
            if finding["entity_type"] == "COMPANY":
                evidence["osint"] = _json_rows(pd.read_sql_query(
                    text('SELECT * FROM public."companies" WHERE simulation_id = :simulation_id AND company_id = :entity_id'),
                    engine, params={"simulation_id": sim_id, "entity_id": entity_id},
                ))
            elif finding["entity_type"] == "BENEFICIARY":
                evidence["osint"] = _json_rows(pd.read_sql_query(
                    text('SELECT * FROM public."beneficiaries" WHERE simulation_id = :simulation_id AND beneficiary_id = :entity_id'),
                    engine, params={"simulation_id": sim_id, "entity_id": entity_id},
                ))
        elif agent_name == "scenario":
            transaction_ids = finding["result_data"].get("transaction_ids") or []
            if transaction_ids:
                evidence["transactions"] = _json_rows(pd.read_sql_query(
                    text(
                        'SELECT * FROM public."transactions" '
                        'WHERE simulation_id = :simulation_id AND transaction_id IN :transaction_ids '
                        'ORDER BY timestamp'
                    ).bindparams(bindparam("transaction_ids", expanding=True)),
                    engine,
                    params={"simulation_id": sim_id, "transaction_ids": list(transaction_ids)},
                ))
        if agent_name in {"graph", "decision"}:
            evidence["graph_neighbors"] = _neo4j_neighbors(sim_id, entity_id)

        return _json_safe({"finding": finding, "evidence": evidence})
    finally:
        engine.dispose()


def _json_rows(frame: pd.DataFrame) -> list[dict[str, Any]]:
    rows = frame.to_dict("records")
    for row in rows:
        for key, value in row.items():
            if hasattr(value, "isoformat"):
                row[key] = value.isoformat()
            elif hasattr(value, "item"):
                row[key] = value.item()
    return rows


def _neo4j_neighbors(sim_id: str, entity_id: str) -> list[dict[str, Any]]:
    try:
        import yaml
        config = yaml.safe_load((PROJECT_ROOT / "config" / "simulation.yaml").read_text(encoding="utf-8"))
        neo4j_config = config.get("storage", {}).get("neo4j", {}) or {}
    except (OSError, TypeError):
        neo4j_config = {}
    uri = os.getenv("AML_NEO4J_URI") or neo4j_config.get("uri")
    password = os.getenv("AML_NEO4J_PASSWORD")
    if not uri or not password:
        return []
    from neo4j import GraphDatabase
    from neo4j.exceptions import Neo4jError
    user = os.getenv("AML_NEO4J_USER") or neo4j_config.get("username", "neo4j")
    database = os.getenv("AML_NEO4J_DATABASE") or neo4j_config.get("database") or "neo4j"
    try:
        with GraphDatabase.driver(uri, auth=(user, password)) as driver:
            with driver.session(database=database) as session:
                records = session.run(
                "MATCH (n)-[r]-(m) "
                "WHERE n.simulation_id = $simulation_id "
                "AND m.simulation_id = $simulation_id "
                "AND r.simulation_id = $simulation_id "
                "AND coalesce(n.account_id, n.customer_id, n.company_id, n.device_id, n.beneficiary_id, n.merchant_id, n.ip_id) = $entity_id "
                "RETURN type(r) AS relationship, labels(m)[0] AS entity_type, "
                "coalesce(m.account_id, m.customer_id, m.company_id, m.device_id, m.beneficiary_id, m.merchant_id, m.ip_id) AS entity_id "
                "LIMIT 50",
                simulation_id=sim_id,
                entity_id=entity_id,
            )
                return [record.data() for record in records if record["entity_id"]]
    except (Neo4jError, ExceptionGroup):
        return []
