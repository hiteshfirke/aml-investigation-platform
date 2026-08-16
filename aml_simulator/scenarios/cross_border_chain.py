from __future__ import annotations

import numpy as np
from aml_simulator.scenarios.base import ScenarioBase
from aml_simulator.utils import uid


class CrossBorderScenario(ScenarioBase):
    scenario_type = "CROSS_BORDER_CHAIN"

    def create(self, accounts, companies, transactions, scenario_id: str, settings: dict | None = None):
        account_ids = accounts.account_id.to_numpy()
        count = min(4, len(account_ids))
        if count < 3:
            return [], []
        chosen = [str(a) for a in self.rng.choice(account_ids, size=count, replace=False)]
        countries = ["IN", "AE", "SG", "GB", "US", "DE"]
        rows = []
        for i, (sender, receiver) in enumerate(zip(chosen[:-1], chosen[1:])):
            sender_country = countries[i]
            receiver_country = countries[i + 1]
            rows.append(self._new_tx(sender, receiver, self.rng.uniform(50000, 300000), sender_country, receiver_country, scenario_id))
        start_time, _ = self._transaction_window(transactions)
        rows = self._assign_timestamps(rows, start_time, len(rows), 3)
        entities = [("ACCOUNT", a, "CROSS_BORDER_MEMBER") for a in chosen]
        return rows, entities

    def _new_tx(self, sender, receiver, amount, sender_country, receiver_country, scenario_id):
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
            "transaction_type": "INTERNATIONAL_OUTWARD",
            "channel": "wire",
            "sender_country": sender_country,
            "receiver_country": receiver_country,
            "device_id": None,
            "ip_id": None,
            "status": "SUCCESS",
            "reference_transaction_id": None,
            "scenario_id": scenario_id,
            "ground_truth_label": self.scenario_type,
        }
