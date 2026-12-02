from __future__ import annotations

import pandas as pd
from typing import Any

DATASET_SCHEMA: dict[str, list[str]] = {
    "customers": [
        "customer_id",
        "customer_type",
        "age",
        "occupation",
        "country",
        "city",
        "income_monthly",
        "customer_since",
        "risk_profile",
        "status",
    ],
    "accounts": [
        "account_id",
        "customer_id",
        "account_type",
        "currency",
        "country",
        "opened_at",
        "closed_at",
        "status",
        "initial_balance",
        "current_balance",
    ],
    "companies": [
        "company_id",
        "company_name",
        "industry",
        "country",
        "city",
        "registration_date",
        "status",
        "company_type",
        "risk_profile",
    ],
    "company_ownership": [
        "ownership_id",
        "company_id",
        "customer_id",
        "role",
        "ownership_percentage",
        "start_date",
    ],
    "merchants": [
        "merchant_id",
        "merchant_name",
        "merchant_category",
        "country",
        "risk_profile",
    ],
    "devices": [
        "device_id",
        "device_type",
        "os",
        "browser",
        "device_model",
        "country",
        "first_seen",
        "last_seen",
        "is_emulator",
        "is_vpn_capable",
    ],
    "ip_addresses": [
        "ip_id",
        "ip_address",
        "country",
        "city",
        "isp_type",
        "is_vpn",
        "is_proxy",
        "is_tor",
        "first_seen",
    ],
    "beneficiaries": [
        "beneficiary_id",
        "beneficiary_type",
        "account_id",
        "company_id",
        "merchant_id",
        "country",
        "created_at",
        "risk_profile",
    ],
    "account_beneficiaries": [
        "id",
        "account_id",
        "beneficiary_id",
        "added_at",
        "last_used_at",
        "transaction_count",
    ],
    "account_devices": [
        "id",
        "account_id",
        "device_id",
        "first_seen",
        "last_seen",
        "is_primary",
    ],
    "transactions": [
        "transaction_id",
        "timestamp",
        "sender_account_id",
        "receiver_account_id",
        "beneficiary_id",
        "company_id",
        "merchant_id",
        "amount",
        "currency",
        "transaction_type",
        "channel",
        "sender_country",
        "receiver_country",
        "device_id",
        "ip_id",
        "status",
        "reference_transaction_id",
    ],
    "login_events": [
        "event_id",
        "account_id",
        "timestamp",
        "device_id",
        "ip_id",
        "country",
        "city",
        "event_type",
        "success",
    ],
    "criminal_scenarios": [
        "scenario_id",
        "scenario_type",
        "description",
        "start_time",
        "end_time",
        "severity",
        "created_by_simulator",
        "drift_period",
        "drift_profile",
        "difficulty_level",
    ],
    "scenario_entities": [
        "id",
        "scenario_id",
        "entity_type",
        "entity_id",
        "role",
    ],
    "ground_truth": [
        "ground_truth_id",
        "entity_type",
        "entity_id",
        "scenario_id",
        "label",
        "is_suspicious",
        "confidence",
    ],
    "agent_results": [
        "result_id",
        "entity_type",
        "entity_id",
        "agent_name",
        "result_type",
        "result_data",
        "created_at",
    ],
}

# Answer-key tables. They describe what the simulator injected, so they are
# exported apart from observable banking data and must never feed detection.
LABEL_DATASETS = frozenset({"criminal_scenarios", "scenario_entities", "ground_truth"})

# Simulator-internal transaction columns (labels, drift, difficulty). Kept in
# memory for validation; stripped before any CSV or database export. The
# transaction -> scenario link lives in ground_truth (GT_TX_<transaction_id>).
INTERNAL_TRANSACTION_COLUMNS = (
    "scenario_id",
    "ground_truth_label",
    "drift_period",
    "drift_profile_name",
    "difficulty_level",
    "difficulty_profile_name",
)

REQUIRED_DATASETS = [
    name for name in DATASET_SCHEMA.keys() if name != "agent_results"
]


def get_required_columns(table_name: str) -> list[str]:
    return DATASET_SCHEMA.get(table_name, [])


def validate_dataset(table_name: str, data_frame: pd.DataFrame) -> tuple[list[str], list[str]]:
    expected = get_required_columns(table_name)
    missing = [col for col in expected if col not in data_frame.columns]
    extra = [col for col in data_frame.columns if col not in expected]
    return missing, extra


def align_dataframe(table_name: str, data_frame: pd.DataFrame) -> pd.DataFrame:
    expected = get_required_columns(table_name)
    df = data_frame.copy()
    for column in expected:
        if column not in df.columns:
            df[column] = None
    return df[[column for column in expected if column in df.columns]]


def validate_all_datasets(datasets: dict[str, pd.DataFrame]) -> dict[str, dict[str, list[str]]]:
    results: dict[str, dict[str, list[str]]] = {}
    for name, df in datasets.items():
        if name not in DATASET_SCHEMA:
            continue
        missing, extra = validate_dataset(name, df)
        results[name] = {"missing_columns": missing, "extra_columns": extra}
    return results
