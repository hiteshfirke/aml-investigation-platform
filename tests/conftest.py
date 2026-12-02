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
