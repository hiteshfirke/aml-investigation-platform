from __future__ import annotations

import numpy as np
import pandas as pd
from faker import Faker

from aml_simulator.utils import uid


class MerchantGenerator:
    def __init__(self, cfg: dict, rng: np.random.Generator):
        self.cfg = cfg
        self.rng = rng
        self.fake = Faker()
        self.fake.seed_instance(int(rng.integers(0, 2**31 - 1)))

    def generate(self) -> pd.DataFrame:
        categories = self.cfg["merchant_categories"]
        rows = []
        n = self.cfg["simulation"]["merchants"]
        for _ in range(n):
            category = str(self.rng.choice(categories))
            rows.append({
                "merchant_id": uid("MER"),
                "merchant_name": f"Synthetic {category.title().replace('_', ' ')} {self.rng.integers(100, 999)}",
                "merchant_category": category,
                "country": str(self.rng.choice(self.cfg["countries"])),
                "risk_profile": str(self.rng.choice(["low", "medium", "high"])),
            })
        return pd.DataFrame(rows)
