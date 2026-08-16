from __future__ import annotations
import json
from collections import defaultdict
from datetime import timedelta
from typing import Any

import numpy as np
import pandas as pd


class SimulationValidator:
    def __init__(self, datasets: dict[str, pd.DataFrame], cfg: dict[str, Any]):
        self.datasets = datasets
        self.cfg = cfg
        self.days = int(cfg["simulation"].get("days", 30))

    def run(self) -> dict[str, Any]:
        summary = self._summary_metrics()
        integrity = self._scenario_integrity()
        data_integrity = self._data_integrity()
        drift = self._drift_metrics()
        drift_checks = self._drift_behavior_checks()
        report = {
            "simulation_id": self.cfg["simulation"].get("id", ""),
            "concept_drift_enabled": bool(self.cfg.get("concept_drift", {}).get("enabled", False)),
            "difficulty_level": self.cfg.get("difficulty", {}).get("level", "medium"),
            "summary": summary,
            "integrity": integrity,
            "data_integrity": data_integrity,
            "drift": drift,
            "drift_checks": drift_checks,
        }
        return report

    def _summary_metrics(self) -> dict[str, Any]:
        transactions = self.datasets["transactions"]
        account_devices = self.datasets.get("account_devices", pd.DataFrame())
        account_beneficiaries = self.datasets.get("account_beneficiaries", pd.DataFrame())
        customers = self.datasets.get("customers", pd.DataFrame())
        accounts = self.datasets.get("accounts", pd.DataFrame())
        companies = self.datasets.get("companies", pd.DataFrame())
        merchants = self.datasets.get("merchants", pd.DataFrame())
        devices = self.datasets.get("devices", pd.DataFrame())
        ips = self.datasets.get("ip_addresses", pd.DataFrame())
        beneficiaries = self.datasets.get("beneficiaries", pd.DataFrame())
        criminal_scenarios = self.datasets.get("criminal_scenarios", pd.DataFrame())

        tx_count = len(transactions)
        amounts = pd.to_numeric(transactions["amount"], errors="coerce").dropna()
        night_pct = self._percentage_night_transactions(transactions)
        international_pct = self._percentage_international_transactions(transactions)
        suspicious_pct = self._percentage_suspicious_transactions(transactions)

        return {
            "customers": len(customers),
            "accounts": len(accounts),
            "companies": len(companies),
            "merchants": len(merchants),
            "devices": len(devices),
            "ips": len(ips),
            "beneficiaries": len(beneficiaries),
            "transactions": tx_count,
            "scenarios": len(criminal_scenarios),
            "suspicious_transaction_pct": round(float(suspicious_pct) * 100.0, 2),
            "international_transaction_pct": round(float(international_pct) * 100.0, 2),
            "night_transaction_pct": round(float(night_pct) * 100.0, 2),
            "average_amount": round(float(amounts.mean()) if not amounts.empty else 0.0, 2),
            "median_amount": round(float(amounts.median()) if not amounts.empty else 0.0, 2),
            "amount_95th_percentile": round(float(amounts.quantile(0.95)) if not amounts.empty else 0.0, 2),
            "avg_transactions_per_account_per_day": round(float(tx_count) / max(1, len(accounts)) / max(1, self.days), 4),
            "avg_devices_per_account": round(float(self._avg_group_size(account_devices, "account_id")), 2),
            "avg_beneficiaries_per_account": round(float(self._avg_group_size(account_beneficiaries, "account_id")), 2),
            "avg_accounts_per_customer": round(float(accounts.groupby("customer_id").size().mean()) if not accounts.empty else 0.0, 2),
            "valid_transaction_timestamps_pct": round(float(self._percentage_valid_timestamps(transactions, "timestamp")) * 100.0, 2),
            "valid_login_timestamps_pct": round(float(self._percentage_valid_timestamps(self.datasets.get("login_events", pd.DataFrame()), "timestamp")) * 100.0, 2),
        }

    def _percentage_night_transactions(self, transactions: pd.DataFrame) -> float:
        if transactions.empty:
            return 0.0
        hours = pd.to_datetime(transactions["timestamp"], errors="coerce").dt.hour.dropna().astype(int)
        if hours.empty:
            return 0.0
        return float(((hours >= 22) | (hours <= 5)).sum()) / len(hours)

    def _percentage_international_transactions(self, transactions: pd.DataFrame) -> float:
        if transactions.empty:
            return 0.0
        diff = transactions["sender_country"] != transactions["receiver_country"]
        return float(diff.sum()) / len(transactions)

    def _percentage_suspicious_transactions(self, transactions: pd.DataFrame) -> float:
        if transactions.empty:
            return 0.0
        suspicious = transactions[transactions["scenario_id"].notna()]
        return float(len(suspicious)) / len(transactions)

    def _percentage_valid_timestamps(self, frame: pd.DataFrame, column: str) -> float:
        if frame.empty or column not in frame.columns:
            return 0.0
        parsed = pd.to_datetime(frame[column], errors="coerce")
        return float(parsed.notna().sum()) / len(parsed)

    def _avg_group_size(self, frame: pd.DataFrame, column: str) -> float:
        if frame.empty or column not in frame.columns:
            return 0.0
        groups = frame.groupby(column).size()
        return float(groups.mean()) if not groups.empty else 0.0

    def _scenario_integrity(self) -> dict[str, Any]:
        transactions = self.datasets["transactions"]
        criminal_scenarios = self.datasets.get("criminal_scenarios", pd.DataFrame())
        scenario_entities = self.datasets.get("scenario_entities", pd.DataFrame())
        accounts = self.datasets.get("accounts", pd.DataFrame())

        issues: list[str] = []
        checks: dict[str, int] = defaultdict(int)

        for _, scenario in criminal_scenarios.iterrows():
            scenario_id = scenario["scenario_id"]
            scenario_type = scenario["scenario_type"]
            scenario_rows = transactions[transactions["scenario_id"] == scenario_id]
            scenario_relations = scenario_entities[scenario_entities["scenario_id"] == scenario_id]
            if scenario_rows.empty:
                issues.append(f"Scenario {scenario_id} has no linked transactions.")
                checks[scenario_type] += 1
                continue

            if scenario_relations.empty:
                issues.append(f"Scenario {scenario_id} has no linked scenario entities.")
                checks[scenario_type] += 1

            components = self._scenario_components(scenario_type, scenario_relations)
            for component in components:
                checker = getattr(self, f"_check_{component.lower()}", None)
                if checker:
                    problem = checker(scenario_rows, scenario_relations, accounts)
                    if problem:
                        issues.append(f"{scenario_id}: {problem}")
                        checks[scenario_type] += 1

        return {
            "total_scenarios": len(criminal_scenarios),
            "scenarios_with_issues": len({issue.split(":", 1)[0] for issue in issues}),
            "total_issues": len(issues),
            "issue_breakdown": dict(checks),
            "issues": issues,
        }

    def _data_integrity(self) -> dict[str, Any]:
        issues: list[str] = []
        checks: dict[str, int] = defaultdict(int)

        accounts = set(self.datasets.get("accounts", pd.DataFrame()).account_id.astype(str).to_list())
        devices = set(self.datasets.get("devices", pd.DataFrame()).device_id.astype(str).to_list())
        ips = set(self.datasets.get("ip_addresses", pd.DataFrame()).ip_id.astype(str).to_list())
        beneficiaries = set(self.datasets.get("beneficiaries", pd.DataFrame()).beneficiary_id.astype(str).to_list())
        companies = set(self.datasets.get("companies", pd.DataFrame()).company_id.astype(str).to_list())
        merchants = set(self.datasets.get("merchants", pd.DataFrame()).merchant_id.astype(str).to_list())

        transaction_checks = [
            ("sender_account_id", accounts, "transactions", "sender account"),
            ("receiver_account_id", accounts, "transactions", "receiver account"),
            ("beneficiary_id", beneficiaries, "transactions", "beneficiary"),
            ("company_id", companies, "transactions", "company"),
            ("merchant_id", merchants, "transactions", "merchant"),
            ("device_id", devices, "transactions", "device"),
            ("ip_id", ips, "transactions", "ip"),
        ]
        for field, valid_set, table_name, label in transaction_checks:
            invalid = self._find_invalid_ids(self.datasets.get(table_name, pd.DataFrame()), field, valid_set)
            if invalid:
                issues.append(f"{len(invalid)} {label} reference(s) were invalid in {table_name}.")
                checks[f"invalid_{label}_references"] += len(invalid)

        invalid = self._find_invalid_ids(self.datasets.get("login_events", pd.DataFrame()), "account_id", accounts)
        if invalid:
            issues.append(f"{len(invalid)} login events reference unknown accounts.")
            checks["invalid_login_account_references"] += len(invalid)
        invalid = self._find_invalid_ids(self.datasets.get("login_events", pd.DataFrame()), "device_id", devices)
        if invalid:
            issues.append(f"{len(invalid)} login events reference unknown devices.")
            checks["invalid_login_device_references"] += len(invalid)
        invalid = self._find_invalid_ids(self.datasets.get("login_events", pd.DataFrame()), "ip_id", ips)
        if invalid:
            issues.append(f"{len(invalid)} login events reference unknown IPs.")
            checks["invalid_login_ip_references"] += len(invalid)

        invalid = self._find_invalid_ids(self.datasets.get("account_devices", pd.DataFrame()), "account_id", accounts)
        if invalid:
            issues.append(f"{len(invalid)} account-device links reference unknown accounts.")
            checks["invalid_account_device_account_references"] += len(invalid)
        invalid = self._find_invalid_ids(self.datasets.get("account_devices", pd.DataFrame()), "device_id", devices)
        if invalid:
            issues.append(f"{len(invalid)} account-device links reference unknown devices.")
            checks["invalid_account_device_device_references"] += len(invalid)

        invalid = self._find_invalid_ids(self.datasets.get("account_beneficiaries", pd.DataFrame()), "account_id", accounts)
        if invalid:
            issues.append(f"{len(invalid)} account-beneficiary links reference unknown accounts.")
            checks["invalid_account_beneficiary_account_references"] += len(invalid)
        invalid = self._find_invalid_ids(self.datasets.get("account_beneficiaries", pd.DataFrame()), "beneficiary_id", beneficiaries)
        if invalid:
            issues.append(f"{len(invalid)} account-beneficiary links reference unknown beneficiaries.")
            checks["invalid_account_beneficiary_beneficiary_references"] += len(invalid)

        return {
            "total_issues": len(issues),
            "issue_breakdown": dict(checks),
            "issues": issues,
        }

    def _find_invalid_ids(self, frame: pd.DataFrame, field: str, valid_set: set[str]) -> set[str]:
        if frame.empty or field not in frame.columns:
            return set()
        values = frame[field].dropna().astype(str).unique()
        return {value for value in values if value not in valid_set}

    def _drift_metrics(self) -> dict[str, Any]:
        scenarios = self.datasets.get("criminal_scenarios", pd.DataFrame())
        period_counts = (
            scenarios["drift_period"].value_counts().to_dict()
            if "drift_period" in scenarios.columns else {}
        )
        profile_counts = (
            scenarios["drift_profile"].value_counts().to_dict()
            if "drift_profile" in scenarios.columns else {}
        )
        difficulty_counts = (
            scenarios["difficulty_level"].value_counts().to_dict()
            if "difficulty_level" in scenarios.columns else {}
        )
        return {
            "period_counts": period_counts,
            "profile_counts": profile_counts,
            "difficulty_counts": difficulty_counts,
        }

    def _drift_behavior_checks(self) -> dict[str, Any]:
        """Compute per-drift-profile behavioral summaries and simple checks.

        Returns a dict with per-profile statistics for amounts, hourly distribution,
        channel mix, international ratio, and device-sharing metrics.
        """
        transactions = self.datasets.get("transactions", pd.DataFrame())
        if transactions.empty:
            return {"note": "no transactions"}

        # Ensure timestamp parsed
        tx = transactions.copy()
        tx["timestamp"] = pd.to_datetime(tx["timestamp"], errors="coerce")
        if tx["timestamp"].isna().all():
            return {"note": "no valid timestamps"}

        # Use drift_profile_name when present, otherwise drift_period
        group_field = "drift_profile_name" if "drift_profile_name" in tx.columns else ("drift_period" if "drift_period" in tx.columns else None)
        if group_field is None:
            return {"note": "no drift metadata on transactions"}

        summaries: dict[str, Any] = {}
        profiles = sorted(tx[group_field].dropna().unique())
        for p in profiles:
            subset = tx[tx[group_field] == p]
            amounts = pd.to_numeric(subset["amount"], errors="coerce").dropna()
            hourly = subset["timestamp"].dt.hour.value_counts().sort_index().to_dict()
            channel_counts = subset["channel"].value_counts().to_dict() if "channel" in subset.columns else {}
            international_pct = 0.0
            if "sender_country" in subset.columns and "receiver_country" in subset.columns and len(subset):
                international_pct = float((subset["sender_country"] != subset["receiver_country"]).sum()) / len(subset)
            # device sharing: fraction of transactions using devices that are used by >1 unique account
            device_shared_fraction = 0.0
            if "device_id" in subset.columns and "sender_account_id" in subset.columns:
                dev_counts = subset.groupby("device_id")["sender_account_id"].nunique()
                shared_devs = set(dev_counts[dev_counts > 1].index)
                if len(subset):
                    device_shared_fraction = float(subset[subset["device_id"].isin(shared_devs)].shape[0]) / len(subset)
            summaries[p] = {
                "count": int(len(subset)),
                "mean_amount": float(amounts.mean()) if not amounts.empty else 0.0,
                "median_amount": float(amounts.median()) if not amounts.empty else 0.0,
                "amount_std": float(amounts.std()) if not amounts.empty else 0.0,
                "hourly_counts": hourly,
                "channel_counts": channel_counts,
                "international_pct": round(international_pct * 100.0, 3),
                "device_shared_fraction": round(device_shared_fraction, 4),
            }

        # Simple comparisons: compute mean amount differences between profiles
        comparisons = {}
        means = {p: summaries[p]["mean_amount"] for p in summaries}
        profs = list(means.keys())
        for i in range(len(profs)):
            for j in range(i + 1, len(profs)):
                a = profs[i]
                b = profs[j]
                ma = means[a]
                mb = means[b]
                diff = None
                if ma == 0 and mb == 0:
                    diff = 0.0
                elif mb == 0:
                    diff = float("inf")
                else:
                    diff = (ma - mb) / mb
                comparisons[f"{a}_vs_{b}"] = diff

        return {"profiles": summaries, "comparisons": comparisons}

    def _scenario_components(self, scenario_type: str, entities: pd.DataFrame | None = None) -> list[str]:
        if entities is not None and not entities.empty:
            prefixes = set()
            for role in entities["role"].astype(str).tolist():
                parts = role.split("_")
                if len(parts) > 1:
                    prefixes.add("_".join(parts[:-1]))
            if prefixes:
                return sorted(prefixes)
        if scenario_type.startswith("COMBINED_"):
            return [scenario_type.replace("COMBINED_", "")]
        return [scenario_type]

    def _check_money_mule(self, rows: pd.DataFrame, entities: pd.DataFrame, accounts: pd.DataFrame) -> str | None:
        grouped = rows.groupby("sender_account_id").size()
        incoming = rows.groupby("receiver_account_id").size()
        shared = set(grouped.index).intersection(set(incoming.index))
        if not shared:
            return "Money mule scenario has no account with both incoming and outgoing flows."
        if len(rows) < 3:
            return "Money mule scenario is too small to form a mule chain."
        return None

    def _check_structuring(self, rows: pd.DataFrame, entities: pd.DataFrame, accounts: pd.DataFrame) -> str | None:
        unique_amounts = rows["amount"].nunique()
        if len(rows) < 4:
            return "Structuring scenario has too few transactions to create a pattern."
        if unique_amounts < 2:
            return "Structuring scenario uses too few distinct transaction amounts."
        return None

    def _check_layering(self, rows: pd.DataFrame, entities: pd.DataFrame, accounts: pd.DataFrame) -> str | None:
        if not self._find_chain(rows, min_length=3):
            return "Layering scenario does not create a chain of at least 3 accounts."
        return None

    def _check_circular_transfer(self, rows: pd.DataFrame, entities: pd.DataFrame, accounts: pd.DataFrame) -> str | None:
        if not self._has_cycle(rows):
            return "Circular transfer scenario does not contain a cycle."
        return None

    def _check_funnel_account(self, rows: pd.DataFrame, entities: pd.DataFrame, accounts: pd.DataFrame) -> str | None:
        in_degrees = rows.groupby("receiver_account_id").size()
        if (in_degrees >= 2).sum() == 0:
            return "Funnel scenario does not have a single account receiving funds from multiple sources."
        return None

    def _check_dormant_account_activation(self, rows: pd.DataFrame, entities: pd.DataFrame, accounts: pd.DataFrame) -> str | None:
        account_ids = set(entities[entities["entity_type"] == "ACCOUNT"]["entity_id"].astype(str).to_list())
        dormant_accounts = accounts[accounts["status"] == "DORMANT"]["account_id"].astype(str).to_list()
        if not account_ids.intersection(dormant_accounts):
            return "Dormant activation scenario does not involve an account marked as dormant."
        return None

    def _check_shell_company(self, rows: pd.DataFrame, entities: pd.DataFrame, accounts: pd.DataFrame) -> str | None:
        company_ids = set(entities[entities["entity_type"] == "COMPANY"]["entity_id"].astype(str).to_list())
        if not company_ids:
            return "Shell company scenario does not include a shell company entity."
        shell_account_ids = set(entities[entities["entity_type"] == "ACCOUNT"]["entity_id"].astype(str).to_list())
        if not shell_account_ids:
            return "Shell company scenario does not include associated accounts."
        senders = set(rows["sender_account_id"].astype(str).to_list())
        receivers = set(rows["receiver_account_id"].astype(str).to_list())
        if not shell_account_ids.intersection(senders) and not shell_account_ids.intersection(receivers):
            return "Shell company accounts are not present in shell company transactions."
        if rows[rows["sender_country"] != rows["receiver_country"]].empty:
            return None
        return None

    def _check_cross_border_chain(self, rows: pd.DataFrame, entities: pd.DataFrame, accounts: pd.DataFrame) -> str | None:
        if rows[rows["sender_country"] != rows["receiver_country"]].shape[0] < 2:
            return "Cross-border chain scenario should include at least two cross-border transfers."
        return None

    def _find_chain(self, rows: pd.DataFrame, min_length: int = 3) -> bool:
        edges = defaultdict(set)
        for _, row in rows.iterrows():
            edges[str(row["sender_account_id"])].add(str(row["receiver_account_id"]))
        def dfs(node: str, visited: set[str]) -> bool:
            if len(visited) >= min_length:
                return True
            for neighbor in edges.get(node, set()):
                if neighbor in visited:
                    continue
                if dfs(neighbor, visited | {neighbor}):
                    return True
            return False
        for node in edges:
            if dfs(node, {node}):
                return True
        return False

    def _has_cycle(self, rows: pd.DataFrame) -> bool:
        edges = defaultdict(list)
        for _, row in rows.iterrows():
            edges[str(row["sender_account_id"])].append(str(row["receiver_account_id"]))

        def visit(node: str, stack: set[str], visited: set[str]) -> bool:
            if node in stack:
                return True
            if node in visited:
                return False
            visited.add(node)
            stack.add(node)
            for neighbor in edges.get(node, []):
                if visit(neighbor, stack, visited):
                    return True
            stack.remove(node)
            return False

        visited: set[str] = set()
        for node in edges:
            if visit(node, set(), visited):
                return True
        return False

    def render_report(self, report: dict[str, Any]) -> str:
        lines = ["SIMULATION VALIDATION REPORT", "" ]
        summary = report.get("summary", {})
        lines.append(f"Customers: {summary.get('customers', 0)}")
        lines.append(f"Accounts: {summary.get('accounts', 0)}")
        lines.append(f"Transactions: {summary.get('transactions', 0)}")
        lines.append(f"Scenarios: {summary.get('scenarios', 0)}")
        lines.append("")
        lines.append(f"Suspicious transactions: {summary.get('suspicious_transaction_pct', 0.0)}%")
        lines.append(f"International transactions: {summary.get('international_transaction_pct', 0.0)}%")
        lines.append(f"Night transactions: {summary.get('night_transaction_pct', 0.0)}%")
        lines.append(f"Avg devices/account: {summary.get('avg_devices_per_account', 0.0)}")
        lines.append(f"Avg beneficiaries/account: {summary.get('avg_beneficiaries_per_account', 0.0)}")
        lines.append("")
        drift = report.get("drift", {})
        if drift:
            lines.append("Concept drift:")
            if drift.get("period_counts"):
                lines.append(f"- Drift periods: {drift.get('period_counts')}")
            if drift.get("profile_counts"):
                lines.append(f"- Drift profiles: {drift.get('profile_counts')}")
            if drift.get("difficulty_counts"):
                lines.append(f"- Difficulty levels: {drift.get('difficulty_counts')}")
            lines.append("")
        integrity = report.get("integrity", {})
        lines.append(f"Scenario integrity issues: {integrity.get('total_issues', 0)}")
        data_integrity = report.get("data_integrity", {})
        lines.append(f"Data integrity issues: {data_integrity.get('total_issues', 0)}")
        if integrity.get("issues"):
            lines.append("")
            lines.append("Scenario issues:")
            for issue in integrity["issues"]:
                lines.append(f"- {issue}")
        if data_integrity.get("issues"):
            lines.append("")
            lines.append("Data integrity issues:")
            for issue in data_integrity["issues"]:
                lines.append(f"- {issue}")
        return "\n".join(lines)

    def save_report(self, report: dict[str, Any], path: str | None = None) -> None:
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
