from __future__ import annotations
import os
from pathlib import Path
import uuid
import pandas as pd
import numpy as np

from aml_simulator.config import load_config
from aml_simulator.generators.population import PopulationGenerator
from aml_simulator.generators.companies import CompanyGenerator
from aml_simulator.generators.merchants import MerchantGenerator
from aml_simulator.generators.devices import DeviceGenerator
from aml_simulator.generators.ips import IPGenerator
from aml_simulator.generators.beneficiaries import BeneficiaryGenerator
from aml_simulator.generators.relationships import RelationshipGenerator
from aml_simulator.generators.transactions import TransactionGenerator
from aml_simulator.generators.logins import LoginGenerator
from aml_simulator.scenarios.manager import ScenarioManager
from aml_simulator.validator import SimulationValidator
from aml_simulator.dashboard import DashboardGenerator
from aml_simulator.schema import DATASET_SCHEMA, INTERNAL_TRANSACTION_COLUMNS, REQUIRED_DATASETS, align_dataframe, validate_dataset

class StorageExportError(RuntimeError):
    """Database export failed after the simulation's files were written completely."""


class AMLSimulator:
    def __init__(self, config_path: str):
        self.cfg = load_config(config_path)
        seed = int(self.cfg["simulation"]["seed"])
        self.rng = np.random.default_rng(seed)
        self.simulation_id = f"SIM_{uuid.uuid4().hex[:10]}"

    def run(self, output_dir: str = "outputs") -> Path:
        out = Path(output_dir) / self.simulation_id
        out.mkdir(parents=True, exist_ok=True)

        pop = PopulationGenerator(self.cfg, self.rng)
        customers = pop.customers()
        accounts = pop.accounts(customers)

        companies = CompanyGenerator(self.cfg, self.rng).generate()
        merchants = MerchantGenerator(self.cfg, self.rng).generate()
        devices = DeviceGenerator(self.cfg, self.rng).generate()
        ips = IPGenerator(self.cfg, self.rng).generate()
        beneficiaries = BeneficiaryGenerator(self.cfg, self.rng).generate(accounts, companies, merchants)

        rel = RelationshipGenerator(self.rng)
        account_devices = rel.account_devices(accounts, devices)
        account_beneficiaries = rel.account_beneficiaries(accounts, beneficiaries)
        company_ownership = rel.company_ownership(customers, companies)

        txgen = TransactionGenerator(self.cfg, self.rng)
        transactions = txgen.generate(
            accounts, customers, account_devices, beneficiaries,
            companies, merchants, ips,
            self.cfg["simulation"]["days"],
            self.cfg["simulation"]["target_transactions"]
        )

        logins = LoginGenerator(self.cfg, self.rng).generate(
            accounts, customers, account_devices, ips, self.cfg["simulation"]["days"]
        )

        scenario_manager = ScenarioManager(self.cfg, self.rng)
        new_rows, scenarios, scenario_entities, transactions = scenario_manager.generate(
            accounts,
            companies,
            transactions,
            account_devices,
            ips,
            self.cfg["simulation"]["days"],
        )

        ground_truth = self._ground_truth(transactions, scenarios, scenario_entities)

        datasets = {
            "customers": customers,
            "accounts": accounts,
            "companies": companies,
            "company_ownership": company_ownership,
            "merchants": merchants,
            "devices": devices,
            "ip_addresses": ips,
            "beneficiaries": beneficiaries,
            "account_devices": account_devices,
            "account_beneficiaries": account_beneficiaries,
            "transactions": transactions.sort_values("timestamp").reset_index(drop=True),
            "login_events": logins,
            "criminal_scenarios": pd.DataFrame(scenarios),
            "scenario_entities": pd.DataFrame(scenario_entities),
            "ground_truth": ground_truth,
        }

        self._validate_datasets(datasets)
        self.cfg["simulation"]["id"] = self.simulation_id
        validator = SimulationValidator(datasets, self.cfg)
        validation_report = validator.run()
        # Drift period definitions travel with the output so the dashboard can
        # split metrics by period even if config/simulation.yaml changes later.
        drift_cfg = self.cfg.get("concept_drift", {}) or {}
        validation_report["drift_periods"] = drift_cfg.get("periods", []) if drift_cfg.get("enabled") else []
        validation_report["simulation_start"] = str(pd.to_datetime(transactions["timestamp"]).min().normalize().date())
        validator.save_report(validation_report, str(out / "simulation_report.json"))
        with open(out / "simulation_validation.txt", "w", encoding="utf-8") as f:
            f.write(validator.render_report(validation_report))

        dashboard = DashboardGenerator(out)
        dashboard.generate(validation_report, datasets["transactions"], datasets["criminal_scenarios"])

        self._save_datasets(datasets, out)

        # The summary marks the output folder as complete; write it before the
        # database export so a database outage cannot leave a half-written run.
        with open(out / "simulation_summary.txt", "w", encoding="utf-8") as f:
            f.write(f"Simulation ID: {self.simulation_id}\n")
            f.write(f"Customers: {len(customers)}\n")
            f.write(f"Accounts: {len(accounts)}\n")
            f.write(f"Transactions: {len(transactions)}\n")
            f.write(f"Scenarios: {len(scenarios)}\n")
            f.write(f"Ground truth entities: {len(ground_truth)}\n")

        try:
            self._export_storage(datasets)
        except Exception as exc:
            raise StorageExportError(f"Simulation {self.simulation_id} was written to {out}, but database export failed: {exc}") from exc

        return out

    def _save_datasets(self, datasets: dict[str, pd.DataFrame], output_dir: Path) -> None:
        for name, df in datasets.items():
            df_to_save = df.copy()
            if name == "transactions":
                # Drop internal-only metadata (ground truth, drift, difficulty) before saving canonical transactions
                df_to_save = df_to_save.drop(columns=list(INTERNAL_TRANSACTION_COLUMNS), errors="ignore")
            df_to_save = align_dataframe(name, df_to_save)
            df_to_save.to_csv(output_dir / f"{name}.csv", index=False)

    def _validate_datasets(self, datasets: dict[str, pd.DataFrame]) -> None:
        missing_tables = [name for name in REQUIRED_DATASETS if name not in datasets]
        if missing_tables:
            raise ValueError(f"Missing required dataset tables: {', '.join(missing_tables)}")
        for name, df in datasets.items():
            if name not in DATASET_SCHEMA:
                continue
            df_for_validation = df.copy()
            if name == "transactions":
                # Remove internal-only fields before validation so schema remains canonical
                df_for_validation = df_for_validation.drop(columns=list(INTERNAL_TRANSACTION_COLUMNS), errors="ignore")
            missing, extra = validate_dataset(name, df_for_validation)
            if missing:
                raise ValueError(f"Dataset '{name}' is missing required columns: {', '.join(missing)}")
            if extra:
                raise ValueError(f"Dataset '{name}' has unexpected extra columns: {', '.join(extra)}")

    def _export_storage(self, datasets: dict[str, pd.DataFrame]) -> None:
        storage_cfg = self.cfg.get("storage", {}) or {}
        postgres_cfg = storage_cfg.get("postgres", {}) or {}
        neo4j_cfg = storage_cfg.get("neo4j", {}) or {}

        if postgres_cfg.get("enabled"):
            connection_string = postgres_cfg.get("uri")
            if not connection_string:
                raise ValueError("PostgreSQL export is enabled but `storage.postgres.uri` is missing in configuration.")
            export_datasets = {
                name: align_dataframe(name, df.drop(columns=["ground_truth_label"], errors="ignore") if name == "transactions" else df)
                for name, df in datasets.items()
                if name in DATASET_SCHEMA
            }
            from aml_simulator.exporters.postgres import export_to_postgres

            export_to_postgres(
                export_datasets,
                connection_string=connection_string,
                schema=postgres_cfg.get("schema", "public"),
                if_exists=postgres_cfg.get("if_exists", "replace"),
                simulation_id=self.simulation_id,
                label_schema=postgres_cfg.get("label_schema", "labels"),
            )

        if neo4j_cfg.get("enabled"):
            uri = neo4j_cfg.get("uri") or os.getenv("AML_NEO4J_URI")
            username = neo4j_cfg.get("username") or os.getenv("AML_NEO4J_USER", "neo4j")
            password = os.getenv("AML_NEO4J_PASSWORD") or neo4j_cfg.get("password")
            if not uri or not username or password is None:
                raise ValueError("Neo4j export is enabled but the URI, username or password is missing. Set AML_NEO4J_PASSWORD (and optionally AML_NEO4J_URI / AML_NEO4J_USER).")
            export_datasets = {
                name: align_dataframe(name, df.drop(columns=["ground_truth_label"], errors="ignore") if name == "transactions" else df)
                for name, df in datasets.items()
                if name in DATASET_SCHEMA
            }
            from aml_simulator.exporters.neo4j import export_to_neo4j

            export_to_neo4j(
                export_datasets,
                uri=uri,
                username=username,
                password=password,
                database=neo4j_cfg.get("database"),
                simulation_id=self.simulation_id,
            )

    @staticmethod
    def _ground_truth(transactions, scenarios, scenario_entities):
        tx = transactions[transactions["ground_truth_label"] != "NORMAL"].copy()
        rows = []
        for _, r in tx.iterrows():
            rows.append({
                "ground_truth_id": f"GT_TX_{r.transaction_id}",
                "entity_type": "TRANSACTION",
                "entity_id": r.transaction_id,
                "scenario_id": r.scenario_id,
                "label": r.ground_truth_label,
                "is_suspicious": True,
                "confidence": 1.0,
            })
        for e in scenario_entities:
            rows.append({
                "ground_truth_id": f"GT_{e['entity_type']}_{e['entity_id']}_{e['scenario_id']}",
                "entity_type": e["entity_type"],
                "entity_id": e["entity_id"],
                "scenario_id": e["scenario_id"],
                "label": e["role"],
                "is_suspicious": True,
                "confidence": 1.0,
            })
        return pd.DataFrame(rows).drop_duplicates()
