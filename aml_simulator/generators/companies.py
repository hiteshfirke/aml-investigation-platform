from __future__ import annotations

import numpy as np
import pandas as pd
from faker import Faker

from aml_simulator.utils import uid


class CompanyGenerator:
    def __init__(self, cfg: dict, rng: np.random.Generator):
        self.cfg = cfg
        self.rng = rng
        self.fake = Faker()
        self.fake.seed_instance(int(rng.integers(0, 2**31 - 1)))

    def generate(self) -> pd.DataFrame:
        rows = []
        industries = [
            "IMPORT_EXPORT", "SOFTWARE", "RETAIL", "CONSULTING",
            "CONSTRUCTION", "LOGISTICS", "HEALTHCARE", "MANUFACTURING",
        ]
        n = self.cfg["simulation"]["companies"]
        for _ in range(n):
            rows.append({
                "company_id": uid("COM"),
                "company_name": f"{self.fake.company()} Synthetic",
                "industry": str(self.rng.choice(industries)),
                "country": str(self.rng.choice(self.cfg["countries"])),
                "city": self.fake.city(),
                "registration_date": str(self.fake.date_between(start_date="-12y", end_date="today")),
                "status": str(self.rng.choice(["active", "inactive", "suspended"])),
                "company_type": str(self.rng.choice(["PRIVATE", "LIMITED", "SOLE_PROPRIETORSHIP"])),
                "risk_profile": str(self.rng.choice(["low", "medium", "high"])),
            })
        return pd.DataFrame(rows)
