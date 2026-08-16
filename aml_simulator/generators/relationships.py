from __future__ import annotations
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from aml_simulator.utils import uid


class RelationshipGenerator:
    def __init__(self, rng: np.random.Generator):
        self.rng = rng

    def account_devices(self, accounts, devices) -> pd.DataFrame:
        rows = []
        device_times = {
            row.device_id: (
                pd.to_datetime(row.first_seen),
                pd.to_datetime(row.last_seen),
            )
            for row in devices.itertuples(index=False)
        }
        for account_id in accounts.account_id:
            count = int(self.rng.choice([1, 1, 1, 2, 2, 3], p=[.35, .2, .15, .12, .1, .08]))
            chosen = self.rng.choice(devices.device_id.to_numpy(), size=count, replace=False)
            for j, device_id in enumerate(chosen):
                first_seen, last_seen = device_times.get(device_id, (None, None))
                rows.append({
                    "id": uid("AD"),
                    "account_id": account_id,
                    "device_id": device_id,
                    "first_seen": str(first_seen) if first_seen is not None else None,
                    "last_seen": str(last_seen) if last_seen is not None else None,
                    "is_primary": j == 0,
                })
        return pd.DataFrame(rows)

    def account_beneficiaries(self, accounts, beneficiaries) -> pd.DataFrame:
        rows = []
        now = datetime.now()
        for account in accounts.itertuples(index=False):
            opened = pd.to_datetime(account.opened_at)
            count = int(self.rng.integers(2, 9))
            chosen = self.rng.choice(beneficiaries.beneficiary_id.to_numpy(), size=count, replace=False)
            for bid in chosen:
                added_at = opened + timedelta(days=int(self.rng.integers(0, max(1, (now - opened).days + 1))))
                last_used_at = added_at + timedelta(days=int(self.rng.integers(0, max(1, (now - added_at).days + 1))))
                rows.append({
                    "id": uid("AB"),
                    "account_id": account.account_id,
                    "beneficiary_id": bid,
                    "added_at": str(added_at),
                    "last_used_at": str(last_used_at),
                    "transaction_count": int(self.rng.integers(1, 21)),
                })
        return pd.DataFrame(rows)

    def company_ownership(self, customers, companies) -> pd.DataFrame:
        rows = []
        for company in companies.itertuples(index=False):
            registration_date = pd.to_datetime(company.registration_date)
            count = int(self.rng.choice([1, 1, 2, 2, 3]))
            chosen = self.rng.choice(customers.customer_id.to_numpy(), size=count, replace=False)
            for j, cid in enumerate(chosen):
                start_date = registration_date + timedelta(days=int(self.rng.integers(0, 365)))
                role = "DIRECTOR" if j == 0 else self.rng.choice(["OWNER", "PARTNER", "BENEFICIAL_OWNER"])
                rows.append({
                    "ownership_id": uid("OWN"),
                    "company_id": company.company_id,
                    "customer_id": cid,
                    "role": role,
                    "ownership_percentage": round(float(self.rng.uniform(5, 80)), 2),
                    "start_date": str(start_date.date()),
                })
        return pd.DataFrame(rows)
