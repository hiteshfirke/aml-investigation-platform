from __future__ import annotations

import numpy as np
from aml_simulator.scenarios.base import ScenarioBase
from aml_simulator.utils import uid


class DormantActivationScenario(ScenarioBase):
    scenario_type = "DORMANT_ACCOUNT_ACTIVATION"

    def create(self, accounts, companies, transactions, scenario_id: str, settings: dict | None = None):
        dormant_accounts = accounts[accounts["status"] == "DORMANT"].account_id.to_numpy()
        all_accounts = accounts.account_id.to_numpy()
        if len(all_accounts) < 2:
            return [], []
        if len(dormant_accounts) > 0:
            target = str(self.rng.choice(dormant_accounts))
        else:
            target = str(self.rng.choice(all_accounts))
        sender = str(self.rng.choice([a for a in all_accounts if a != target]))
        rows = [
            self._new_tx(sender, target, self.rng.uniform(150000, 600000), "NEFT", scenario_id),
            self._new_tx(target, sender, self.rng.uniform(120000, 500000), "IMPS", scenario_id),
        ]
        start_time, _ = self._transaction_window(transactions)
        rows = self._assign_timestamps(rows, start_time, len(rows), 3)
        entities = [("ACCOUNT", target, "DORMANT_TARGET"), ("ACCOUNT", sender, "CORRESPONDENT")]
        return rows, entities

    def _new_tx(self, sender, receiver, amount, tx_type, scenario_id):
        return {
            "transaction_id": uid("TX"),
            "timestamp": None,
            "sender_account_id": sender,
            "receiver_account_id": receiver,
            "beneficiary_id": None,
            "company_id": None,
            "merchant_id": None,
            "amount": round(float(amount), 2),
            "currency": "INR",
            "transaction_type": tx_type,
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
