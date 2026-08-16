from __future__ import annotations

import numpy as np
import pandas as pd
from faker import Faker
from datetime import datetime, timedelta

from aml_simulator.utils import uid


class BeneficiaryGenerator:
    def __init__(self, cfg: dict, rng: np.random.Generator):
        self.cfg = cfg
        self.rng = rng
        self.fake = Faker()
        self.fake.seed_instance(int(rng.integers(0, 2**31 - 1)))

    def generate(self, accounts: pd.DataFrame, companies: pd.DataFrame, merchants: pd.DataFrame) -> pd.DataFrame:
        rows = []
        n = self.cfg["simulation"]["beneficiaries"]
        types = ["PERSON", "ACCOUNT", "COMPANY", "MERCHANT", "EXTERNAL_BANK"]
        weights = [0.25, 0.45, 0.15, 0.10, 0.05]
        for _ in range(n):
            beneficiary_type = str(self.rng.choice(types, p=np.array(weights)))
            account_id = None
            company_id = None
            merchant_id = None
            if beneficiary_type == "ACCOUNT":
                account_id = str(self.rng.choice(accounts.account_id.to_numpy()))
            elif beneficiary_type == "COMPANY":
                company_id = str(self.rng.choice(companies.company_id.to_numpy()))
            elif beneficiary_type == "MERCHANT":
                merchant_id = str(self.rng.choice(merchants.merchant_id.to_numpy()))
            rows.append({
                "beneficiary_id": uid("BEN"),
                "beneficiary_type": beneficiary_type,
                "account_id": account_id,
                "company_id": company_id,
                "merchant_id": merchant_id,
                "country": str(self.rng.choice(self.cfg["countries"])),
                "created_at": str(self.fake.date_time_between(start_date="-3y", end_date="now")),
                "risk_profile": str(self.rng.choice(["low", "medium", "high"])),
            })
        return pd.DataFrame(rows)
