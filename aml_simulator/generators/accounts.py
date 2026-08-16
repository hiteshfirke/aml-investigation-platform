from __future__ import annotations

import numpy as np
import pandas as pd
from faker import Faker

from aml_simulator.utils import uid


class AccountGenerator:
    def __init__(self, cfg: dict, rng: np.random.Generator):
        self.cfg = cfg
        self.rng = rng
        self.fake = Faker()
        self.fake.seed_instance(int(rng.integers(0, 2**31 - 1)))

    def _account_type(self, customer_type: str) -> str:
        preferences = self.cfg["population"].get("account_type_preferences", {})
        preferred_types = preferences.get(customer_type, ["savings", "salary", "current"])
        selected = str(self.rng.choice(preferred_types))
        return selected.upper()

    def _account_status(self) -> str:
        states = self.cfg["population"].get("account_states", ["ACTIVE", "DORMANT", "FROZEN", "CLOSED"])
        weights = self.cfg["population"].get("account_state_probabilities", {})
        if weights:
            values = list(states)
            probabilities = [float(weights.get(state, 1.0 / max(1, len(states)))) for state in values]
            total = sum(probabilities)
            probabilities = [p / total for p in probabilities]
            return str(self.rng.choice(values, p=probabilities))
        return str(self.rng.choice(states))

    def _initial_balance(self, income_monthly: float, account_type: str) -> float:
        if account_type == "SALARY":
            base = income_monthly * 0.2
        elif account_type in {"BUSINESS", "CURRENT"}:
            base = income_monthly * 0.1
        else:
            base = income_monthly * 0.05
        return round(float(self.rng.uniform(base, base * 1.5)), 2)

    def generate(self, customers: pd.DataFrame) -> pd.DataFrame:
        n_target = self.cfg["simulation"]["accounts"]
        rows = []
        eligible = customers.index.to_numpy()
        while len(rows) < n_target:
            idx = int(self.rng.choice(eligible))
            customer = customers.loc[idx]
            account_type = self._account_type(str(customer["customer_type"]))
            balance = self._initial_balance(float(customer["income_monthly"]), account_type)
            rows.append({
                "account_id": uid("ACC"),
                "customer_id": customer["customer_id"],
                "account_type": account_type,
                "currency": "INR",
                "country": customer["country"],
                "opened_at": str(self.fake.date_between(start_date="-7y", end_date="today")),
                "closed_at": None,
                "status": self._account_status(),
                "initial_balance": balance,
                "current_balance": balance,
            })
        return pd.DataFrame(rows)
