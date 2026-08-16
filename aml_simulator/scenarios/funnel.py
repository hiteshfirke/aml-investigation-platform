from __future__ import annotations

import numpy as np
from aml_simulator.scenarios.base import ScenarioBase
from aml_simulator.utils import uid


class FunnelScenario(ScenarioBase):
    scenario_type = "FUNNEL_ACCOUNT"

    def create(self, accounts, companies, transactions, scenario_id: str, settings: dict | None = None):
        account_ids = accounts.account_id.to_numpy()
        count = min(6, len(account_ids))
        if count < 3:
            return [], []
        chosen = [str(a) for a in self.rng.choice(account_ids, size=count, replace=False)]
        center = chosen[0]
        rows = [
            self._new_tx(src, center, self.rng.uniform(15000, 90000), scenario_id)
            for src in chosen[1:]
        ]
        start_time, _ = self._transaction_window(transactions)
        rows = self._assign_timestamps(rows, start_time, len(rows), 2)
        entities = [("ACCOUNT", center, "FUNNEL_CENTER")] + [("ACCOUNT", src, "FUNNEL_MEMBER") for src in chosen[1:]]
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
