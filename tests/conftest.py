import pytest

from aml_simulator.simulator import AMLSimulator


@pytest.fixture(autouse=True)
def no_database_export(monkeypatch):
    """Tests never write to the developer's PostgreSQL or Neo4j.

    config/simulation.yaml enables both exporters; without this, simulation tests
    fail when no database is running and pollute it with test data when one is.
    Exporter logic is covered by its own tests (test_postgres_schema, test_neo4j_exporter).
    """
    monkeypatch.setattr(AMLSimulator, "_export_storage", lambda self, datasets: None)
    # backend.app loads the developer's .env; keep its Neo4j password out of tests.
    monkeypatch.delenv("AML_NEO4J_PASSWORD", raising=False)


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch):
    """Tests never call a real model: a local Ollama on the developer's machine would make
    them slow and non-deterministic. Ollama tests start their own stub server."""
    monkeypatch.setenv("AML_OLLAMA_URL", "http://127.0.0.1:9")
    monkeypatch.delenv("AML_LLM_PROVIDER", raising=False)
