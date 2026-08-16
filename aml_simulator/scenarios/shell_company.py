from __future__ import annotations

import numpy as np
from aml_simulator.scenarios.base import ScenarioBase
from aml_simulator.utils import uid


class ShellCompanyScenario(ScenarioBase):
    scenario_type = "SHELL_COMPANY"

    def create(self, accounts, companies, transactions, scenario_id: str, settings: dict | None = None):
        account_ids = accounts.account_id.to_numpy()
        company_ids = companies.company_id.to_numpy() if len(companies) else np.array([])
        if len(account_ids) < 4 or len(company_ids) == 0:
            return [], []

        chosen_accounts = [str(a) for a in self.rng.choice(account_ids, size=min(5, len(account_ids)), replace=False)]
        shell_account = chosen_accounts[0]
        incoming_accounts = chosen_accounts[1:3] if len(chosen_accounts) > 3 else chosen_accounts[1:2]
        outgoing_accounts = chosen_accounts[3:] if len(chosen_accounts) > 3 else chosen_accounts[2:]
        shell_company = str(self.rng.choice(company_ids))

        rows = []
        for src in incoming_accounts:
            rows.append(self._new_tx(src, shell_account, shell_company, self.rng.uniform(50000, 250000), scenario_id))
        for dest in outgoing_accounts:
            rows.append(self._new_tx(shell_account, dest, shell_company, self.rng.uniform(30000, 180000), scenario_id))

        start_time, _ = self._transaction_window(transactions)
        rows = self._assign_timestamps(rows, start_time, len(rows), 3)

        entities = [
            ("COMPANY", shell_company, "SHELL_COMPANY"),
            ("ACCOUNT", shell_account, "SHELL_ACCOUNT"),
        ]
        entities += [("ACCOUNT", acc, "SOURCE_ACCOUNT") for acc in incoming_accounts]
        entities += [("ACCOUNT", acc, "DISTRIBUTOR_ACCOUNT") for acc in outgoing_accounts]

        return rows, entities

    def _new_tx(self, sender, receiver, company_id, amount, scenario_id):
        return {
            "transaction_id": uid("TX"),
            "timestamp": None,
            "sender_account_id": sender,
            "receiver_account_id": receiver,
            "beneficiary_id": None,
            "company_id": company_id,
            "merchant_id": None,
            "amount": round(float(amount), 2),
            "currency": "INR",
            "transaction_type": "NEFT",
            "channel": "branch",
            "sender_country": "IN",
            "receiver_country": "IN",
            "device_id": None,
            "ip_id": None,
            "status": "SUCCESS",
            "reference_transaction_id": None,
            "scenario_id": scenario_id,
            "ground_truth_label": self.scenario_type,
        }
