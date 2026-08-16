from __future__ import annotations

import numpy as np
from aml_simulator.scenarios.base import ScenarioBase
from aml_simulator.utils import uid


class LayeringScenario(ScenarioBase):
    scenario_type = "LAYERING"

    def create(self, accounts, companies, transactions, scenario_id: str, settings: dict | None = None):
        account_ids = accounts.account_id.to_numpy()
        count = min(5, len(account_ids))
        if count < 2:
            return [], []
        chosen = self.rng.choice(account_ids, size=count, replace=False)
        rows = []
        for sender, receiver in zip(chosen[:-1], chosen[1:]):
            rows.append(self._new_tx(str(sender), str(receiver), self.rng.uniform(25000, 120000), scenario_id))
        start_time, _ = self._transaction_window(transactions)
        rows = self._assign_timestamps(rows, start_time, len(rows), 2)
        entities = [("ACCOUNT", str(a), "LAYER") for a in chosen]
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
            "transaction_type": "INTERNAL_TRANSFER",
            "channel": "web",
            "sender_country": "IN",
            "receiver_country": "IN",
            "device_id": None,
            "ip_id": None,
            "status": "SUCCESS",
            "reference_transaction_id": None,
            "scenario_id": scenario_id,
            "ground_truth_label": self.scenario_type,
        }
