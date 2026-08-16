from __future__ import annotations

import numpy as np
import pandas as pd
from aml_simulator.scenarios.base import ScenarioBase
from aml_simulator.utils import uid


class MoneyMuleScenario(ScenarioBase):
    scenario_type = "MONEY_MULE"

    def create(self, accounts, companies, transactions, scenario_id: str, settings: dict | None = None):
        account_ids = accounts.account_id.to_numpy()
        count = min(5, len(account_ids))
        chosen = self.rng.choice(account_ids, size=count, replace=False)
        source = str(chosen[0])
        mules = [str(a) for a in chosen[1:]]
        rows = []
        base_time, _ = self._transaction_window(transactions)
        for mule in mules:
            rows.append(self._new_tx(source, mule, self.rng.uniform(20000, 80000), "IMPS", scenario_id))
        for i in range(len(mules) - 1):
            rows.append(self._new_tx(mules[i], mules[i + 1], self.rng.uniform(18000, 75000), "IMPS", scenario_id))
        if mules:
            rows.append(self._new_tx(mules[-1], source, self.rng.uniform(15000, 65000), "INTERNAL_TRANSFER", scenario_id))
        rows = self._assign_timestamps(rows, base_time, len(rows), 1)
        entities = [("ACCOUNT", source, "SOURCE")] + [("ACCOUNT", mule, "MULE") for mule in mules]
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
