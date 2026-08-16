from __future__ import annotations

import numpy as np
import pandas as pd
from faker import Faker

from aml_simulator.utils import uid


class CustomerGenerator:
    def __init__(self, cfg: dict, rng: np.random.Generator):
        self.cfg = cfg
        self.rng = rng
        self.fake = Faker()
        self.fake.seed_instance(int(rng.integers(0, 2**31 - 1)))

    def _customer_type(self) -> str:
        weights = self.cfg["population"]["customer_types"]
        values = list(weights)
        probabilities = np.array(list(weights.values()), dtype=float)
        probabilities = probabilities / probabilities.sum()
        return str(self.rng.choice(values, p=probabilities))

    def _profile(self, customer_type: str) -> dict:
        profiles = self.cfg["population"].get("customer_profiles", {})
        profile = profiles.get(customer_type, {})
        return {
            "age_range": profile.get("age_range", [18, 75]),
            "income_range": profile.get("income_range", [10000, 200000]),
            "occupation": profile.get("occupation", customer_type.replace("_", " ").title()),
            "risk_profile": profile.get("risk_profile", "low"),
            "status": profile.get("status", "active"),
        }

    def generate(self) -> pd.DataFrame:
        n = self.cfg["simulation"]["customers"]
        countries = self.cfg["countries"]
        rows = []
        for _ in range(n):
            customer_type = self._customer_type()
            profile = self._profile(customer_type)
            age = int(self.rng.integers(*profile["age_range"]))
            income = int(self.rng.integers(*profile["income_range"]))
            rows.append({
                "customer_id": uid("CUS"),
                "customer_type": customer_type,
                "age": age,
                "occupation": profile["occupation"],
                "country": str(self.rng.choice(countries)),
                "city": self.fake.city(),
                "income_monthly": income,
                "customer_since": str(self.fake.date_between(start_date="-8y", end_date="-30d")),
                "risk_profile": profile["risk_profile"],
                "status": profile["status"],
            })
        return pd.DataFrame(rows)
