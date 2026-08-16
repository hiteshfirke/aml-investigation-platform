from __future__ import annotations

import numpy as np
from aml_simulator.scenarios.base import ScenarioBase
from aml_simulator.utils import uid


class StructuringScenario(ScenarioBase):
    scenario_type = "STRUCTURING"

    def create(self, accounts, companies, transactions, scenario_id: str, settings: dict | None = None):
        account_ids = accounts.account_id.to_numpy()
        if len(account_ids) < 2:
            return [], []
        sender, receiver = self.rng.choice(account_ids, size=2, replace=False)
        rows = []
        amount_min = 8000
        amount_max = 49000
        count = self.rng.integers(8, 13)
        for _ in range(count):
            rows.append(self._new_tx(str(sender), str(receiver), self.rng.uniform(amount_min, amount_max), scenario_id))
        start_time, _ = self._transaction_window(transactions)
        rows = self._assign_timestamps(rows, start_time, len(rows), 1)
        entities = [("ACCOUNT", str(sender), "SOURCE"), ("ACCOUNT", str(receiver), "BENEFICIARY")]
        return rows, entities

    def _new_tx(self, sender, receiver, amount, scenario_id):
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
            "transaction_type": "IMPS",
            "channel": "mobile",
            "sender_country": "IN",
            "receiver_country": "IN",
            "device_id": None,
            "ip_id": None,
            "status": "SUCCESS",
            "reference_transaction_id": None,
            "scenario_id": scenario_id,
            "ground_truth_label": self.scenario_type,
        }
