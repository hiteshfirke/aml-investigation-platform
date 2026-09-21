from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from aml_simulator.schema import DATASET_SCHEMA, validate_dataset


NODE_SPECS = {
    "Customer": {"dataset": "customers", "id_column": "customer_id"},
    "Account": {"dataset": "accounts", "id_column": "account_id"},
    "Company": {"dataset": "companies", "id_column": "company_id"},
    "Device": {"dataset": "devices", "id_column": "device_id"},
    "Beneficiary": {"dataset": "beneficiaries", "id_column": "beneficiary_id"},
    "IPAddress": {"dataset": "ip_addresses", "id_column": "ip_id"},
}

TRANSACTION_METADATA_COLUMNS = {
    "ground_truth_label",
    "drift_period",
    "drift_profile_name",
    "difficulty_level",
    "difficulty_profile_name",
}


@dataclass(frozen=True)
class RelationshipSpec:
    batch_name: str
    rel_type: str
    start_label: str
    start_id_column: str
    end_label: str
    end_id_column: str


RELATIONSHIP_SPECS: tuple[RelationshipSpec, ...] = (
    RelationshipSpec("customer_account_owns", "OWNS", "Customer", "customer_id", "Account", "account_id"),
    RelationshipSpec("company_ownership_owns", "OWNS", "Customer", "customer_id", "Company", "company_id"),
    RelationshipSpec("company_ownership_director", "DIRECTOR_OF", "Customer", "customer_id", "Company", "company_id"),
    RelationshipSpec("company_ownership_works_for", "WORKS_FOR", "Customer", "customer_id", "Company", "company_id"),
    RelationshipSpec("account_devices_uses", "USES", "Account", "account_id", "Device", "device_id"),
    RelationshipSpec("account_beneficiaries", "BENEFICIARY_OF", "Account", "account_id", "Beneficiary", "beneficiary_id"),
    RelationshipSpec("company_beneficiaries", "BENEFICIARY_OF", "Company", "company_id", "Beneficiary", "beneficiary_id"),
    RelationshipSpec("beneficiaries_account_links", "BENEFICIARY_OF", "Account", "account_id", "Beneficiary", "beneficiary_id"),
    RelationshipSpec("beneficiaries_company_links", "BENEFICIARY_OF", "Company", "company_id", "Beneficiary", "beneficiary_id"),
    RelationshipSpec("login_events_from_device", "LOGGED_IN_FROM", "Account", "account_id", "Device", "device_id"),
    RelationshipSpec("login_events_registered_to_ip", "REGISTERED_TO", "Account", "account_id", "IPAddress", "ip_id"),
    RelationshipSpec("transactions_account_account", "TRANSFERS_TO", "Account", "account_id", "Account", "account_id"),
    RelationshipSpec("transactions_account_beneficiary", "TRANSFERS_TO", "Account", "account_id", "Beneficiary", "beneficiary_id"),
    RelationshipSpec("transactions_account_company", "TRANSFERS_TO", "Account", "account_id", "Company", "company_id"),
    RelationshipSpec("transactions_account_merchant_beneficiary", "TRANSFERS_TO", "Account", "account_id", "Beneficiary", "beneficiary_id"),
)

OBSERVABLE_DATASETS = tuple(NODE_SPECS[label]["dataset"] for label in NODE_SPECS)
REQUIRED_DATASETS = (
    "customers",
    "accounts",
    "companies",
    "devices",
    "ip_addresses",
    "beneficiaries",
    "account_devices",
    "account_beneficiaries",
    "transactions",
    "login_events",
    "company_ownership",
)


@dataclass
class Neo4jExportPlan:
    node_rows: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    relationship_rows: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


@dataclass
class Neo4jExportSummary:
    node_counts: dict[str, int] = field(default_factory=dict)
    relationship_counts: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _normalize_value(value: Any) -> Any:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except Exception:
        pass
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            value = value.item()
        except Exception:
            pass
    if hasattr(value, "isoformat") and not isinstance(value, str):
        try:
            return value.isoformat()
        except Exception:
            pass
    return value


def _clean_record(record: dict[str, Any], allowed_columns: tuple[str, ...] | list[str]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for column in allowed_columns:
        if column in record:
            cleaned[column] = _normalize_value(record.get(column))
    return cleaned


def _canonical_frame(table_name: str, frame: pd.DataFrame) -> pd.DataFrame:
    working = frame.copy()
    if table_name == "transactions":
        working = working.drop(columns=list(TRANSACTION_METADATA_COLUMNS), errors="ignore")
    missing, extra = validate_dataset(table_name, working)
    if missing:
        raise ValueError(f"Dataset '{table_name}' is missing required columns: {', '.join(missing)}")
    if extra:
        raise ValueError(f"Dataset '{table_name}' has unexpected extra columns: {', '.join(extra)}")
    return working


def _require_dataset(datasets: dict[str, pd.DataFrame], name: str) -> pd.DataFrame:
    if name not in datasets:
        raise ValueError(f"Missing required dataset '{name}' for Neo4j export.")
    return _canonical_frame(name, datasets[name])


def _relationship_id(*parts: Any) -> str:
    return "::".join("" if part is None else str(part) for part in parts)


def _stable_first(values: set[str]) -> str | None:
    if not values:
        return None
    return sorted(values)[0]


def build_neo4j_export_plan(
    datasets: dict[str, pd.DataFrame],
    simulation_id: str | None = None,
) -> Neo4jExportPlan:
    frames = {name: _require_dataset(datasets, name) for name in REQUIRED_DATASETS}

    plan = Neo4jExportPlan()

    # Nodes
    for label, spec in NODE_SPECS.items():
        dataset_name = spec["dataset"]
        id_column = spec["id_column"]
        rows: list[dict[str, Any]] = []
        for record in frames[dataset_name].to_dict(orient="records"):
            row = _clean_record(record, tuple(frames[dataset_name].columns))
            if row.get(id_column) is None:
                raise ValueError(f"Dataset '{dataset_name}' contains a missing '{id_column}' value.")
            if simulation_id:
                row["simulation_id"] = simulation_id
            rows.append(row)
        plan.node_rows[label] = rows

    customer_ids = set(frames["customers"]["customer_id"].astype(str).tolist())
    account_ids = set(frames["accounts"]["account_id"].astype(str).tolist())
    company_ids = set(frames["companies"]["company_id"].astype(str).tolist())
    device_ids = set(frames["devices"]["device_id"].astype(str).tolist())
    ip_ids = set(frames["ip_addresses"]["ip_id"].astype(str).tolist())
    beneficiary_ids = set(frames["beneficiaries"]["beneficiary_id"].astype(str).tolist())
    merchant_lookup: dict[str, str] = {}
    for record in frames["beneficiaries"].to_dict(orient="records"):
        merchant_id = _normalize_value(record.get("merchant_id"))
        beneficiary_id = _normalize_value(record.get("beneficiary_id"))
        if merchant_id is not None and beneficiary_id is not None and str(merchant_id) not in merchant_lookup:
            merchant_lookup[str(merchant_id)] = str(beneficiary_id)

    seen_relationship_ids: dict[str, set[str]] = {}

    def add_row(batch_name: str, relationship_id: str, row: dict[str, Any]) -> None:
        seen = seen_relationship_ids.setdefault(batch_name, set())
        if relationship_id in seen:
            return
        seen.add(relationship_id)
        if simulation_id:
            row["simulation_id"] = simulation_id
        plan.relationship_rows.setdefault(batch_name, []).append(row)

    # Customer -> Account ownership
    for record in frames["accounts"].to_dict(orient="records"):
        customer_id = _normalize_value(record.get("customer_id"))
        account_id = _normalize_value(record.get("account_id"))
        if customer_id is None or account_id is None:
            raise ValueError("Account rows must include customer_id and account_id values.")
        if str(customer_id) not in customer_ids:
            raise ValueError(f"Account '{account_id}' references missing customer '{customer_id}'.")
        row = _clean_record(record, tuple(frames["accounts"].columns))
        row.update(
            {
                "relationship_id": _relationship_id("OWNS", customer_id, account_id),
                "start_id": customer_id,
                "end_id": account_id,
            }
        )
        add_row("customer_account_owns", row["relationship_id"], row)

    # Company ownership roles
    for record in frames["company_ownership"].to_dict(orient="records"):
        company_id = _normalize_value(record.get("company_id"))
        customer_id = _normalize_value(record.get("customer_id"))
        role = str(_normalize_value(record.get("role")) or "").upper()
        if company_id is None or customer_id is None:
            raise ValueError("company_ownership rows must include company_id and customer_id values.")
        if str(company_id) not in company_ids:
            raise ValueError(f"company_ownership row references missing company '{company_id}'.")
        if str(customer_id) not in customer_ids:
            raise ValueError(f"company_ownership row references missing customer '{customer_id}'.")

        if role == "DIRECTOR":
            rel_type = "DIRECTOR_OF"
            batch_name = "company_ownership_director"
        elif role == "PARTNER":
            rel_type = "WORKS_FOR"
            batch_name = "company_ownership_works_for"
        else:
            rel_type = "OWNS"
            batch_name = "company_ownership_owns"

        row = _clean_record(record, tuple(frames["company_ownership"].columns))
        row.update(
            {
                "relationship_id": _normalize_value(record.get("ownership_id")),
                "start_id": customer_id,
                "end_id": company_id,
                "relationship_type": rel_type,
            }
        )
        if row["relationship_id"] is None:
            raise ValueError("company_ownership rows must include ownership_id values.")
        add_row(batch_name, row["relationship_id"], row)

    # Account -> Device link
    for record in frames["account_devices"].to_dict(orient="records"):
        account_id = _normalize_value(record.get("account_id"))
        device_id = _normalize_value(record.get("device_id"))
        if account_id is None or device_id is None:
            raise ValueError("account_devices rows must include account_id and device_id values.")
        if str(account_id) not in account_ids:
            raise ValueError(f"account_devices row references missing account '{account_id}'.")
        if str(device_id) not in device_ids:
            raise ValueError(f"account_devices row references missing device '{device_id}'.")
        row = _clean_record(record, tuple(frames["account_devices"].columns))
        row.update(
            {
                "relationship_id": _relationship_id("USES", account_id, device_id),
                "start_id": account_id,
                "end_id": device_id,
            }
        )
        add_row("account_devices_uses", row["relationship_id"], row)

    # Account -> Beneficiary link from explicit account_beneficiaries table
    explicit_beneficiary_pairs: set[str] = set()
    for record in frames["account_beneficiaries"].to_dict(orient="records"):
        account_id = _normalize_value(record.get("account_id"))
        beneficiary_id = _normalize_value(record.get("beneficiary_id"))
        if account_id is None or beneficiary_id is None:
            raise ValueError("account_beneficiaries rows must include account_id and beneficiary_id values.")
        if str(account_id) not in account_ids:
            raise ValueError(f"account_beneficiaries row references missing account '{account_id}'.")
        if str(beneficiary_id) not in beneficiary_ids:
            raise ValueError(f"account_beneficiaries row references missing beneficiary '{beneficiary_id}'.")
        relationship_id = _relationship_id("BENEFICIARY_OF", account_id, beneficiary_id)
        explicit_beneficiary_pairs.add(relationship_id)
        row = _clean_record(record, tuple(frames["account_beneficiaries"].columns))
        row.update(
            {
                "relationship_id": relationship_id,
                "start_id": account_id,
                "end_id": beneficiary_id,
            }
        )
        add_row("account_beneficiaries", relationship_id, row)

    # Beneficiaries connected directly to accounts/companies in the canonical beneficiary table
    merchant_linked_beneficiaries = 0
    for record in frames["beneficiaries"].to_dict(orient="records"):
        beneficiary_id = _normalize_value(record.get("beneficiary_id"))
        account_id = _normalize_value(record.get("account_id"))
        company_id = _normalize_value(record.get("company_id"))
        merchant_id = _normalize_value(record.get("merchant_id"))

        if merchant_id is not None:
            merchant_linked_beneficiaries += 1

        if account_id is not None:
            if str(account_id) not in account_ids:
                raise ValueError(f"beneficiaries row references missing account '{account_id}'.")
            relationship_id = _relationship_id("BENEFICIARY_OF", account_id, beneficiary_id)
            if relationship_id not in explicit_beneficiary_pairs:
                row = {
                    "beneficiary_id": beneficiary_id,
                    "account_id": account_id,
                    "company_id": company_id,
                    "merchant_id": merchant_id,
                    "relationship_id": relationship_id,
                    "start_id": account_id,
                    "end_id": beneficiary_id,
                    "source": "beneficiaries",
                }
                add_row("beneficiaries_account_links", relationship_id, row)

        if company_id is not None:
            if str(company_id) not in company_ids:
                raise ValueError(f"beneficiaries row references missing company '{company_id}'.")
            relationship_id = _relationship_id("BENEFICIARY_OF", company_id, beneficiary_id)
            row = {
                "beneficiary_id": beneficiary_id,
                "account_id": account_id,
                "company_id": company_id,
                "merchant_id": merchant_id,
                "relationship_id": relationship_id,
                "start_id": company_id,
                "end_id": beneficiary_id,
                "source": "beneficiaries",
            }
            add_row("beneficiaries_company_links", relationship_id, row)

    if merchant_linked_beneficiaries:
        plan.warnings.append(
            f"{merchant_linked_beneficiaries} beneficiaries reference merchant_id; merchant_id is preserved as a Beneficiary property because Merchant nodes are out of scope for this phase."
        )

    # Login events -> device/IP relationships
    for record in frames["login_events"].to_dict(orient="records"):
        account_id = _normalize_value(record.get("account_id"))
        device_id = _normalize_value(record.get("device_id"))
        ip_id = _normalize_value(record.get("ip_id"))
        event_id = _normalize_value(record.get("event_id"))
        if account_id is None or event_id is None:
            raise ValueError("login_events rows must include account_id and event_id values.")
        if str(account_id) not in account_ids:
            raise ValueError(f"login_events row references missing account '{account_id}'.")
        if device_id is not None and str(device_id) not in device_ids:
            raise ValueError(f"login_events row references missing device '{device_id}'.")
        if ip_id is not None and str(ip_id) not in ip_ids:
            raise ValueError(f"login_events row references missing ip '{ip_id}'.")

        row = _clean_record(record, tuple(frames["login_events"].columns))
        row.update(
            {
                "relationship_id": str(event_id),
                "start_id": account_id,
                "end_id": device_id,
            }
        )
        if device_id is not None:
            add_row("login_events_from_device", row["relationship_id"], row)

        if ip_id is not None:
            ip_row = dict(row)
            ip_row["end_id"] = ip_id
            ip_row["relationship_type"] = "REGISTERED_TO"
            add_row("login_events_registered_to_ip", ip_row["relationship_id"], ip_row)

    # Transactions
    unresolved_merchant_transactions = 0
    for record in frames["transactions"].to_dict(orient="records"):
        transaction_id = _normalize_value(record.get("transaction_id"))
        sender_account_id = _normalize_value(record.get("sender_account_id"))
        receiver_account_id = _normalize_value(record.get("receiver_account_id"))
        beneficiary_id = _normalize_value(record.get("beneficiary_id"))
        company_id = _normalize_value(record.get("company_id"))
        merchant_id = _normalize_value(record.get("merchant_id"))
        if transaction_id is None or sender_account_id is None:
            raise ValueError("transactions rows must include transaction_id and sender_account_id values.")
        if str(sender_account_id) not in account_ids:
            raise ValueError(f"transactions row references missing sender account '{sender_account_id}'.")

        target_label = None
        target_id = None
        batch_name = None

        if receiver_account_id is not None:
            if str(receiver_account_id) not in account_ids:
                raise ValueError(f"transactions row references missing receiver account '{receiver_account_id}'.")
            target_label = "Account"
            target_id = receiver_account_id
            batch_name = "transactions_account_account"
        elif beneficiary_id is not None:
            if str(beneficiary_id) not in beneficiary_ids:
                raise ValueError(f"transactions row references missing beneficiary '{beneficiary_id}'.")
            target_label = "Beneficiary"
            target_id = beneficiary_id
            batch_name = "transactions_account_beneficiary"
        elif company_id is not None:
            if str(company_id) not in company_ids:
                raise ValueError(f"transactions row references missing company '{company_id}'.")
            target_label = "Company"
            target_id = company_id
            batch_name = "transactions_account_company"
        elif merchant_id is not None:
            resolved_beneficiary_id = merchant_lookup.get(str(merchant_id))
            if resolved_beneficiary_id is not None:
                target_label = "Beneficiary"
                target_id = resolved_beneficiary_id
                batch_name = "transactions_account_merchant_beneficiary"
            else:
                unresolved_merchant_transactions += 1
                continue

        if target_label is None or target_id is None or batch_name is None:
            continue

        row = _clean_record(record, tuple(frames["transactions"].columns))
        row.update(
            {
                "relationship_id": str(transaction_id),
                "start_id": sender_account_id,
                "end_id": target_id,
                "counterparty_type": target_label,
                "scenario_id": None,
            }
        )
        if simulation_id:
            row["simulation_id"] = simulation_id
        # Preserve transaction observability while excluding ground-truth metadata from the graph.
        row.pop("scenario_id", None)
        add_row(batch_name, row["relationship_id"], row)

    if unresolved_merchant_transactions:
        plan.warnings.append(
            f"{unresolved_merchant_transactions} merchant transactions could not be resolved to a Beneficiary because no beneficiary row shared the merchant_id."
        )

    return plan


class Neo4jGraphWriter:
    def __init__(self, uri: str, username: str, password: str, database: str | None = None):
        try:
            from neo4j import GraphDatabase
        except ImportError as exc:
            raise ImportError(
                "Neo4j export requires the neo4j Python driver. Install with `pip install neo4j`."
            ) from exc

        self._driver = GraphDatabase.driver(uri, auth=(username, password))
        self._database = database

    def close(self) -> None:
        self._driver.close()

    def verify_connectivity(self) -> None:
        self._driver.verify_connectivity()

    def ensure_constraints(self) -> None:
        with self._driver.session(database=self._database) as session:
            session.execute_write(self._create_constraints)

    def clear_graph(self) -> None:
        with self._driver.session(database=self._database) as session:
            session.execute_write(self._clear_graph)

    def merge_nodes(self, label: str, id_column: str, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        with self._driver.session(database=self._database) as session:
            session.execute_write(self._merge_nodes, label, id_column, rows)

    def merge_relationships(self, spec: RelationshipSpec, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        with self._driver.session(database=self._database) as session:
            session.execute_write(self._merge_relationships, spec, rows)

    @staticmethod
    def _create_constraints(tx) -> None:
        for label, spec in NODE_SPECS.items():
            id_column = spec["id_column"]
            constraint_name = f"neo4j_{label.lower()}_{id_column}_unique"
            tx.run(
                f"CREATE CONSTRAINT {constraint_name} IF NOT EXISTS FOR (n:{label}) REQUIRE n.{id_column} IS UNIQUE"
            )

    @staticmethod
    def _clear_graph(tx) -> None:
        for label in NODE_SPECS:
            tx.run(f"MATCH (n:{label}) DETACH DELETE n")

    @staticmethod
    def _merge_nodes(tx, label: str, id_column: str, rows: list[dict[str, Any]]) -> None:
        tx.run(
            f"""
            UNWIND $rows AS row
            MERGE (n:{label} {{{id_column}: row.{id_column}, simulation_id: row.simulation_id}})
            SET n += row
            """,
            rows=rows,
        )

    @staticmethod
    def _merge_relationships(tx, spec: RelationshipSpec, rows: list[dict[str, Any]]) -> None:
        tx.run(
            f"""
            UNWIND $rows AS row
            MATCH (start:{spec.start_label} {{{spec.start_id_column}: row.start_id, simulation_id: row.simulation_id}})
            MATCH (end:{spec.end_label} {{{spec.end_id_column}: row.end_id, simulation_id: row.simulation_id}})
            MERGE (start)-[r:{spec.rel_type} {{relationship_id: row.relationship_id, simulation_id: row.simulation_id}}]->(end)
            SET r += row
            """,
            rows=rows,
        )


def export_plan_to_writer(plan: Neo4jExportPlan, writer: Any, clear_graph: bool = False) -> Neo4jExportSummary:
    if hasattr(writer, "verify_connectivity"):
        writer.verify_connectivity()
    if hasattr(writer, "ensure_constraints"):
        writer.ensure_constraints()
    if clear_graph and hasattr(writer, "clear_graph"):
        writer.clear_graph()

    summary = Neo4jExportSummary(warnings=list(plan.warnings))
    for label, spec in NODE_SPECS.items():
        rows = plan.node_rows.get(label, [])
        if hasattr(writer, "merge_nodes"):
            writer.merge_nodes(label, spec["id_column"], rows)
        summary.node_counts[label] = len(rows)

    for batch_name, spec in _relationship_batches():
        rows = plan.relationship_rows.get(batch_name, [])
        if hasattr(writer, "merge_relationships"):
            writer.merge_relationships(spec, rows)
        summary.relationship_counts[spec.rel_type] = summary.relationship_counts.get(spec.rel_type, 0) + len(rows)

    return summary


def _relationship_batches() -> tuple[tuple[str, RelationshipSpec], ...]:
    return tuple((spec.batch_name, spec) for spec in RELATIONSHIP_SPECS)


def export_to_neo4j(
    datasets: dict[str, pd.DataFrame],
    uri: str,
    username: str,
    password: str,
    database: str | None = None,
    clear_graph: bool = False,
    simulation_id: str | None = None,
) -> Neo4jExportSummary:
    plan = build_neo4j_export_plan(datasets, simulation_id=simulation_id)
    writer = Neo4jGraphWriter(uri=uri, username=username, password=password, database=database)
    try:
        summary = export_plan_to_writer(plan, writer, clear_graph=clear_graph)
        return summary
    finally:
        writer.close()
