from pathlib import Path
import json

import yaml
import pandas as pd
from aml_simulator.config import load_config
from aml_simulator.schema import DATASET_SCHEMA, INTERNAL_TRANSACTION_COLUMNS, validate_dataset
from aml_simulator.simulator import AMLSimulator


def test_simulation_scenario_injection_and_ground_truth(tmp_path):
    cfg = load_config(Path("config") / "simulation.yaml")
    cfg["simulation"]["days"] = 10
    cfg["simulation"]["customers"] = 200
    cfg["simulation"]["accounts"] = 260
    cfg["simulation"]["companies"] = 50
    cfg["simulation"]["merchants"] = 80
    cfg["simulation"]["devices"] = 140
    cfg["simulation"]["ips"] = 80
    cfg["simulation"]["beneficiaries"] = 280
    cfg["simulation"]["target_transactions"] = 2000

    scenario_counts = {
        "money_mule": 1,
        "structuring": 1,
        "layering": 1,
        "circular_transfer": 1,
        "dormant_account_activation": 1,
        "funnel_account": 1,
        "shell_company": 1,
        "cross_border_chain": 1,
    }
    cfg["scenarios"] = scenario_counts

    config_path = tmp_path / "simulation.yaml"
    config_path.write_text(yaml.safe_dump(cfg))

    simulator = AMLSimulator(str(config_path))
    output = simulator.run(tmp_path)

    criminal_scenarios = pd.read_csv(output / "criminal_scenarios.csv")
    scenario_entities = pd.read_csv(output / "scenario_entities.csv")
    ground_truth = pd.read_csv(output / "ground_truth.csv")
    transactions = pd.read_csv(output / "transactions.csv")
    validation_text = (output / "simulation_validation.txt").read_text(encoding="utf-8")

    assert len(criminal_scenarios) == len(scenario_counts)
    assert scenario_entities["scenario_id"].nunique() == len(scenario_counts)
    assert not ground_truth.empty
    assert ground_truth["scenario_id"].isin(criminal_scenarios["scenario_id"]).all()
    # Ground truth must stay out of the observable transaction export.
    assert not set(INTERNAL_TRANSACTION_COLUMNS) & set(transactions.columns)
    assert ground_truth[ground_truth["entity_type"] == "TRANSACTION"]["entity_id"].isin(transactions["transaction_id"]).all()
    assert ground_truth[ground_truth["entity_type"] == "TRANSACTION"].shape[0] > 0
    assert ground_truth[ground_truth["entity_type"] == "COMPANY"].shape[0] > 0
    assert "SIMULATION VALIDATION REPORT" in validation_text
    assert "drift_period" in criminal_scenarios.columns
    assert "drift_profile" in criminal_scenarios.columns
    assert "difficulty_level" in criminal_scenarios.columns


def test_simulation_datasets_match_schema(tmp_path):
    cfg = load_config(Path("config") / "simulation.yaml")
    cfg["simulation"]["days"] = 10
    cfg["simulation"]["customers"] = 200
    cfg["simulation"]["accounts"] = 260
    cfg["simulation"]["companies"] = 50
    cfg["simulation"]["merchants"] = 80
    cfg["simulation"]["devices"] = 140
    cfg["simulation"]["ips"] = 80
    cfg["simulation"]["beneficiaries"] = 280
    cfg["simulation"]["target_transactions"] = 2000

    config_path = tmp_path / "simulation.yaml"
    config_path.write_text(yaml.safe_dump(cfg))

    simulator = AMLSimulator(str(config_path))
    output = simulator.run(tmp_path)

    for dataset_name in DATASET_SCHEMA:
        if dataset_name == "agent_results":
            continue
        dataset_path = output / f"{dataset_name}.csv"
        assert dataset_path.exists(), f"Expected {dataset_path} to exist"
        df = pd.read_csv(dataset_path)
        missing, extra = validate_dataset(dataset_name, df)
        assert not missing, f"Dataset {dataset_name} is missing columns: {missing}"
        assert not extra, f"Dataset {dataset_name} has unexpected columns: {extra}"

    validation_report = json.loads((output / "simulation_report.json").read_text(encoding="utf-8"))
    assert "data_integrity" in validation_report
    assert validation_report["data_integrity"]["total_issues"] == 0


def test_scenario_sequence_generation(tmp_path):
    cfg = load_config(Path("config") / "simulation.yaml")
    cfg["simulation"]["days"] = 10
    cfg["simulation"]["customers"] = 200
    cfg["simulation"]["accounts"] = 260
    cfg["simulation"]["companies"] = 50
    cfg["simulation"]["merchants"] = 80
    cfg["simulation"]["devices"] = 140
    cfg["simulation"]["ips"] = 80
    cfg["simulation"]["beneficiaries"] = 280
    cfg["simulation"]["target_transactions"] = 2000
    cfg["scenarios"] = {}
    cfg["scenario_sequences"] = [
        {
            "name": "dormant_to_money_mule",
            "stages": ["dormant_account_activation", "money_mule"],
            "count": 1,
        }
    ]

    config_path = tmp_path / "simulation.yaml"
    config_path.write_text(yaml.safe_dump(cfg))

    simulator = AMLSimulator(str(config_path))
    output = simulator.run(tmp_path)

    criminal_scenarios = pd.read_csv(output / "criminal_scenarios.csv")
    scenario_entities = pd.read_csv(output / "scenario_entities.csv")
    ground_truth = pd.read_csv(output / "ground_truth.csv")
    transactions = pd.read_csv(output / "transactions.csv")

    assert len(criminal_scenarios) == 1
    assert criminal_scenarios.iloc[0]["scenario_type"] == "COMBINED_DORMANT_ACCOUNT_ACTIVATION_MONEY_MULE"
    assert scenario_entities["scenario_id"].nunique() == 1
    scenario_id = criminal_scenarios.iloc[0]["scenario_id"]
    scenario_labels = ground_truth[ground_truth["scenario_id"] == scenario_id]
    labelled_tx = scenario_labels[scenario_labels["entity_type"] == "TRANSACTION"]["entity_id"]
    assert transactions["transaction_id"].isin(labelled_tx).sum() > 0
    assert scenario_entities[scenario_entities["scenario_id"] == scenario_id]["role"].str.contains("DORMANT_ACCOUNT_ACTIVATION_").any()
    assert scenario_entities[scenario_entities["scenario_id"] == scenario_id]["role"].str.contains("MONEY_MULE_").any()


def test_concept_drift_metadata_and_report(tmp_path):
    cfg = load_config(Path("config") / "simulation.yaml")
    cfg["simulation"]["days"] = 14
    cfg["simulation"]["customers"] = 150
    cfg["simulation"]["accounts"] = 190
    cfg["simulation"]["companies"] = 40
    cfg["simulation"]["merchants"] = 60
    cfg["simulation"]["devices"] = 120
    cfg["simulation"]["ips"] = 60
    cfg["simulation"]["beneficiaries"] = 220
    cfg["simulation"]["target_transactions"] = 1500

    cfg["scenarios"] = {"money_mule": 2, "structuring": 1}

    config_path = tmp_path / "simulation.yaml"
    config_path.write_text(yaml.safe_dump(cfg))

    simulator = AMLSimulator(str(config_path))
    output = simulator.run(tmp_path)

    criminal_scenarios = pd.read_csv(output / "criminal_scenarios.csv")
    validation_report = json.loads((output / "simulation_report.json").read_text(encoding="utf-8"))

    assert not criminal_scenarios.empty
    assert "drift_period" in criminal_scenarios.columns
    assert "drift_profile" in criminal_scenarios.columns
    assert "difficulty_level" in criminal_scenarios.columns
    assert validation_report.get("drift", {}).get("period_counts") is not None
    assert validation_report.get("drift", {}).get("profile_counts") is not None
    assert validation_report.get("drift", {}).get("difficulty_counts") is not None
