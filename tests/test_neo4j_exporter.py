from __future__ import annotations

import copy

import pandas as pd
import pytest

from aml_simulator.exporters.neo4j import (
    NODE_SPECS,
    RELATIONSHIP_SPECS,
    build_neo4j_export_plan,
    export_plan_to_writer,
)


def _base_datasets() -> dict[str, pd.DataFrame]:
    customers = pd.DataFrame(
        [
            {
                "customer_id": "C1",
                "customer_type": "employee",
                "age": 31,
                "occupation": "Employee",
                "country": "IN",
                "city": "Mumbai",
                "income_monthly": 50000,
                "customer_since": "2022-01-01T10:00:00",
                "risk_profile": "low",
                "status": "active",
            },
            {
                "customer_id": "C2",
                "customer_type": "business_owner",
                "age": 42,
                "occupation": "Business Owner",
                "country": "IN",
                "city": "Pune",
                "income_monthly": 150000,
                "customer_since": "2021-05-01T10:00:00",
                "risk_profile": "medium",
                "status": "active",
            },
        ]
    )

    accounts = pd.DataFrame(
        [
            {
                "account_id": "A1",
                "customer_id": "C1",
                "account_type": "SALARY",
                "currency": "INR",
                "country": "IN",
                "opened_at": "2022-01-05T10:00:00",
                "closed_at": None,
                "status": "ACTIVE",
                "initial_balance": 10000,
                "current_balance": 12000,
            },
            {
                "account_id": "A2",
                "customer_id": "C2",
                "account_type": "CURRENT",
                "currency": "INR",
                "country": "IN",
                "opened_at": "2021-05-10T10:00:00",
                "closed_at": None,
                "status": "ACTIVE",
                "initial_balance": 40000,
                "current_balance": 45000,
            },
        ]
    )

    companies = pd.DataFrame(
        [
            {
                "company_id": "CO1",
                "company_name": "Alpha Trading Synthetic",
                "industry": "RETAIL",
                "country": "IN",
                "city": "Delhi",
                "registration_date": "2020-01-01T00:00:00",
                "status": "active",
                "company_type": "LIMITED",
                "risk_profile": "low",
            },
            {
                "company_id": "CO2",
                "company_name": "Beta Services Synthetic",
                "industry": "LOGISTICS",
                "country": "IN",
                "city": "Bengaluru",
                "registration_date": "2020-06-01T00:00:00",
                "status": "active",
                "company_type": "PRIVATE",
                "risk_profile": "medium",
            },
        ]
    )

    devices = pd.DataFrame(
        [
            {
                "device_id": "DEV1",
                "device_type": "mobile",
                "os": "Android",
                "browser": "Chrome",
                "device_model": "Pixel",
                "country": "IN",
                "first_seen": "2023-01-01T00:00:00",
                "last_seen": "2023-01-05T00:00:00",
                "is_emulator": False,
                "is_vpn_capable": True,
            }
        ]
    )

    ip_addresses = pd.DataFrame(
        [
            {
                "ip_id": "IP1",
                "ip_address": "10.0.0.1",
                "country": "IN",
                "city": "Mumbai",
                "isp_type": "residential",
                "is_vpn": False,
                "is_proxy": False,
                "is_tor": False,
                "first_seen": "2023-01-01T00:00:00",
            }
        ]
    )

    beneficiaries = pd.DataFrame(
        [
            {
                "beneficiary_id": "BEN1",
                "beneficiary_type": "ACCOUNT",
                "account_id": "A1",
                "company_id": None,
                "merchant_id": None,
                "country": "IN",
                "created_at": "2023-01-02T00:00:00",
                "risk_profile": "low",
            },
            {
                "beneficiary_id": "BEN2",
                "beneficiary_type": "COMPANY",
                "account_id": None,
                "company_id": "CO1",
                "merchant_id": None,
                "country": "IN",
                "created_at": "2023-01-03T00:00:00",
                "risk_profile": "medium",
            },
            {
                "beneficiary_id": "BEN3",
                "beneficiary_type": "MERCHANT",
                "account_id": None,
                "company_id": None,
                "merchant_id": "MER1",
                "country": "IN",
                "created_at": "2023-01-04T00:00:00",
                "risk_profile": "high",
            },
        ]
    )

    account_devices = pd.DataFrame(
        [
            {
                "id": "AD1",
                "account_id": "A1",
                "device_id": "DEV1",
                "first_seen": "2023-01-02T00:00:00",
                "last_seen": "2023-01-05T00:00:00",
                "is_primary": True,
            },
            {
                "id": "AD2",
                "account_id": "A2",
                "device_id": "DEV1",
                "first_seen": "2023-01-02T00:00:00",
                "last_seen": "2023-01-05T00:00:00",
                "is_primary": False,
            },
        ]
    )

    account_beneficiaries = pd.DataFrame(
        [
            {
                "id": "AB1",
                "account_id": "A1",
                "beneficiary_id": "BEN1",
                "added_at": "2023-01-02T00:00:00",
                "last_used_at": "2023-01-04T00:00:00",
                "transaction_count": 3,
            }
        ]
    )

    company_ownership = pd.DataFrame(
        [
            {
                "ownership_id": "OWN1",
                "company_id": "CO1",
                "customer_id": "C1",
                "role": "OWNER",
                "ownership_percentage": 55.0,
                "start_date": "2020-01-02T00:00:00",
            },
            {
                "ownership_id": "OWN2",
                "company_id": "CO2",
                "customer_id": "C2",
                "role": "DIRECTOR",
                "ownership_percentage": 10.0,
                "start_date": "2020-06-02T00:00:00",
            },
            {
                "ownership_id": "OWN3",
                "company_id": "CO1",
                "customer_id": "C2",
                "role": "PARTNER",
                "ownership_percentage": 20.0,
                "start_date": "2020-07-02T00:00:00",
            },
        ]
    )

    transactions = pd.DataFrame(
        [
            {
                "transaction_id": "TX1",
                "timestamp": "2023-01-05T09:00:00",
                "sender_account_id": "A1",
                "receiver_account_id": "A2",
                "beneficiary_id": None,
                "company_id": None,
                "merchant_id": None,
                "amount": 100.0,
                "currency": "INR",
                "transaction_type": "IMPS",
                "channel": "mobile",
                "sender_country": "IN",
                "receiver_country": "IN",
                "device_id": "DEV1",
                "ip_id": "IP1",
                "status": "SUCCESS",
                "reference_transaction_id": None,
                "scenario_id": None,
                "ground_truth_label": "NORMAL",
                "drift_period": None,
                "drift_profile_name": None,
                "difficulty_level": None,
                "difficulty_profile_name": None,
            },
            {
                "transaction_id": "TX2",
                "timestamp": "2023-01-05T10:00:00",
                "sender_account_id": "A1",
                "receiver_account_id": None,
                "beneficiary_id": "BEN1",
                "company_id": None,
                "merchant_id": None,
                "amount": 200.0,
                "currency": "INR",
                "transaction_type": "NEFT",
                "channel": "web",
                "sender_country": "IN",
                "receiver_country": "IN",
                "device_id": "DEV1",
                "ip_id": "IP1",
                "status": "SUCCESS",
                "reference_transaction_id": None,
                "scenario_id": "SCEN1",
                "ground_truth_label": "SUSPICIOUS",
                "drift_period": "baseline",
                "drift_profile_name": "pattern_a",
                "difficulty_level": "medium",
                "difficulty_profile_name": "medium",
            },
            {
                "transaction_id": "TX3",
                "timestamp": "2023-01-05T11:00:00",
                "sender_account_id": "A2",
                "receiver_account_id": None,
                "beneficiary_id": None,
                "company_id": "CO1",
                "merchant_id": None,
                "amount": 300.0,
                "currency": "INR",
                "transaction_type": "SALARY",
                "channel": "branch",
                "sender_country": "IN",
                "receiver_country": "IN",
                "device_id": "DEV1",
                "ip_id": "IP1",
                "status": "SUCCESS",
                "reference_transaction_id": None,
                "scenario_id": None,
                "ground_truth_label": "NORMAL",
                "drift_period": None,
                "drift_profile_name": None,
                "difficulty_level": None,
                "difficulty_profile_name": None,
            },
            {
                "transaction_id": "TX4",
                "timestamp": "2023-01-05T12:00:00",
                "sender_account_id": "A2",
                "receiver_account_id": None,
                "beneficiary_id": None,
                "company_id": None,
                "merchant_id": "MER1",
                "amount": 400.0,
                "currency": "INR",
                "transaction_type": "CARD_PAYMENT",
                "channel": "pos",
                "sender_country": "IN",
                "receiver_country": "IN",
                "device_id": "DEV1",
                "ip_id": "IP1",
                "status": "SUCCESS",
                "reference_transaction_id": None,
                "scenario_id": None,
                "ground_truth_label": "NORMAL",
                "drift_period": None,
                "drift_profile_name": None,
                "difficulty_level": None,
                "difficulty_profile_name": None,
            },
        ]
    )

    login_events = pd.DataFrame(
        [
            {
                "event_id": "LOG1",
                "account_id": "A1",
                "timestamp": "2023-01-05T08:00:00",
                "device_id": "DEV1",
                "ip_id": "IP1",
                "country": "IN",
                "city": "Mumbai",
                "event_type": "LOGIN",
                "success": True,
            },
            {
                "event_id": "LOG2",
                "account_id": "A2",
                "timestamp": "2023-01-05T08:30:00",
                "device_id": "DEV1",
                "ip_id": "IP1",
                "country": "IN",
                "city": "Pune",
                "event_type": "DEVICE_REGISTERED",
                "success": True,
            },
        ]
    )

    return {
        "customers": customers,
        "accounts": accounts,
        "companies": companies,
        "devices": devices,
        "ip_addresses": ip_addresses,
        "beneficiaries": beneficiaries,
        "account_devices": account_devices,
        "account_beneficiaries": account_beneficiaries,
        "company_ownership": company_ownership,
        "transactions": transactions,
        "login_events": login_events,
        "criminal_scenarios": pd.DataFrame(
            [
                {
                    "scenario_id": "SCEN1",
                    "scenario_type": "MONEY_MULE",
                    "description": "Synthetic scenario",
                    "start_time": "2023-01-01T00:00:00",
                    "end_time": "2023-01-05T00:00:00",
                    "severity": "medium",
                    "created_by_simulator": True,
                    "drift_period": "baseline",
                    "drift_profile": "pattern_a",
                    "difficulty_level": "medium",
                }
            ]
        ),
        "scenario_entities": pd.DataFrame(
            [
                {
                    "id": "SE1",
                    "scenario_id": "SCEN1",
                    "entity_type": "ACCOUNT",
                    "entity_id": "A1",
                    "role": "MULE",
                }
            ]
        ),
        "ground_truth": pd.DataFrame(
            [
                {
                    "ground_truth_id": "GT1",
                    "entity_type": "TRANSACTION",
                    "entity_id": "TX2",
                    "scenario_id": "SCEN1",
                    "label": "MONEY_MULE",
                    "is_suspicious": True,
                    "confidence": 1.0,
                }
            ]
        ),
    }


class InMemoryNeo4jWriter:
    def __init__(self):
        self.constraints_created = False
        self.cleared = 0
        self.nodes: dict[str, dict[str, dict[str, object]]] = {}
        self.relationships: dict[str, dict[str, dict[str, object]]] = {}

    def verify_connectivity(self) -> None:
        return None

    def ensure_constraints(self) -> None:
        self.constraints_created = True

    def clear_graph(self) -> None:
        self.cleared += 1
        self.nodes.clear()
        self.relationships.clear()

    def merge_nodes(self, label: str, id_column: str, rows: list[dict[str, object]]) -> None:
        store = self.nodes.setdefault(label, {})
        for row in rows:
            store[str(row[id_column])] = dict(row)

    def merge_relationships(self, spec, rows: list[dict[str, object]]) -> None:
        store = self.relationships.setdefault(spec.batch_name, {})
        for row in rows:
            store[str(row["relationship_id"])] = dict(row)

    def snapshot(self) -> dict[str, dict[str, int]]:
        node_counts = {label: len(rows) for label, rows in self.nodes.items()}
        relationship_counts: dict[str, int] = {}
        for batch_name, rows in self.relationships.items():
            spec = next(spec for spec in RELATIONSHIP_SPECS if spec.batch_name == batch_name)
            relationship_counts[spec.rel_type] = relationship_counts.get(spec.rel_type, 0) + len(rows)
        return {"nodes": node_counts, "relationships": relationship_counts}


def test_neo4j_plan_creates_expected_nodes_and_relationships():
    plan = build_neo4j_export_plan(_base_datasets())

    assert set(plan.node_rows.keys()) == set(NODE_SPECS.keys())
    assert len(plan.node_rows["Customer"]) == 2
    assert len(plan.node_rows["Account"]) == 2
    assert len(plan.node_rows["Company"]) == 2
    assert len(plan.node_rows["Device"]) == 1
    assert len(plan.node_rows["Beneficiary"]) == 3
    assert len(plan.node_rows["IPAddress"]) == 1

    summary = export_plan_to_writer(plan, InMemoryNeo4jWriter())
    assert summary.node_counts["Customer"] == 2
    assert summary.node_counts["Account"] == 2
    assert summary.node_counts["Company"] == 2
    assert summary.relationship_counts["OWNS"] == 3
    assert summary.relationship_counts["USES"] == 2
    assert summary.relationship_counts["BENEFICIARY_OF"] == 2
    assert summary.relationship_counts["LOGGED_IN_FROM"] == 2
    assert summary.relationship_counts["REGISTERED_TO"] == 2
    assert summary.relationship_counts["TRANSFERS_TO"] == 4
    assert summary.relationship_counts["DIRECTOR_OF"] == 1
    assert summary.relationship_counts["WORKS_FOR"] == 1
    assert summary.warnings


def test_neo4j_export_is_idempotent_on_reexport():
    plan = build_neo4j_export_plan(_base_datasets())
    writer = InMemoryNeo4jWriter()

    first = export_plan_to_writer(plan, writer)
    first_snapshot = writer.snapshot()
    second = export_plan_to_writer(plan, writer)
    second_snapshot = writer.snapshot()

    assert first_snapshot == second_snapshot
    assert first.node_counts == second.node_counts
    assert first.relationship_counts == second.relationship_counts


def test_neo4j_export_rejects_invalid_foreign_references():
    datasets = _base_datasets()
    broken = copy.deepcopy(datasets)
    broken["account_devices"] = broken["account_devices"].copy()
    broken["account_devices"].loc[0, "device_id"] = "DEV-MISSING"

    with pytest.raises(ValueError, match="missing device"):
        build_neo4j_export_plan(broken)


def test_neo4j_plan_excludes_ground_truth_from_observable_graph():
    plan = build_neo4j_export_plan(_base_datasets())

    assert all("scenario_id" not in row for batch in plan.relationship_rows.values() for row in batch)
    assert all("ground_truth_label" not in row for batch in plan.relationship_rows.values() for row in batch)


def test_neo4j_plan_tags_nodes_and_relationships_with_simulation_id():
    plan = build_neo4j_export_plan(_base_datasets(), simulation_id="SIM_test")

    assert all(row["simulation_id"] == "SIM_test" for row in plan.node_rows["Account"])
    assert all(
        row["simulation_id"] == "SIM_test"
        for batch in plan.relationship_rows.values()
        for row in batch
    )
