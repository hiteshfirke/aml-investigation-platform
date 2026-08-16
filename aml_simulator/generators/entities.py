from __future__ import annotations
import numpy as np
import pandas as pd
from faker import Faker
from aml_simulator.utils import uid

class EntityGenerator:
    def __init__(self, cfg: dict, rng: np.random.Generator):
        self.cfg = cfg
        self.rng = rng
        self.fake = Faker()
        self.fake.seed_instance(int(rng.integers(0, 2**31 - 1)))

    def companies(self) -> pd.DataFrame:
        rows = []
        industries = ["IMPORT_EXPORT", "SOFTWARE", "RETAIL", "CONSULTING",
                      "CONSTRUCTION", "LOGISTICS", "HEALTHCARE", "MANUFACTURING"]
        for _ in range(self.cfg["simulation"]["companies"]):
            rows.append({
                "company_id": uid("COM"),
                "company_name": f"{self.fake.company()} Synthetic",
                "industry": str(self.rng.choice(industries)),
                "country": str(self.rng.choice(self.cfg["countries"])),
                "city": self.fake.city(),
                "registration_date": str(self.fake.date_between(start_date="-12y", end_date="today")),
                "status": "active",
                "company_type": "PRIVATE",
                "risk_profile": "low",
            })
        return pd.DataFrame(rows)

    def merchants(self) -> pd.DataFrame:
        cats = self.cfg["merchant_categories"]
        rows = []
        for _ in range(self.cfg["simulation"]["merchants"]):
            cat = str(self.rng.choice(cats))
            rows.append({
                "merchant_id": uid("MER"),
                "merchant_name": f"Synthetic {cat.title().replace('_', ' ')} {self.rng.integers(100,999)}",
                "merchant_category": cat,
                "country": str(self.rng.choice(self.cfg["countries"])),
                "risk_profile": "low",
            })
        return pd.DataFrame(rows)

    def devices(self) -> pd.DataFrame:
        rows = []
        os_list = ["Android", "iOS", "Windows", "macOS"]
        browsers = ["Chrome", "Safari", "Edge", "Firefox"]
        for _ in range(self.cfg["simulation"]["devices"]):
            rows.append({
                "device_id": uid("DEV"),
                "device_type": str(self.rng.choice(["mobile", "desktop", "tablet"])),
                "os": str(self.rng.choice(os_list)),
                "browser": str(self.rng.choice(browsers)),
                "device_model": f"SyntheticModel-{self.rng.integers(100,999)}",
                "country": str(self.rng.choice(self.cfg["countries"])),
                "first_seen": str(self.fake.date_time_between(start_date="-2y", end_date="now")),
                "last_seen": str(self.fake.date_time_between(start_date="-30d", end_date="now")),
                "is_emulator": bool(self.rng.random() < 0.01),
                "is_vpn_capable": bool(self.rng.random() < 0.15),
            })
        return pd.DataFrame(rows)

    def ips(self) -> pd.DataFrame:
        rows = []
        for i in range(self.cfg["simulation"]["ips"]):
            # Synthetic/non-routable style identifiers; not intended as real IP intelligence.
            ip = f"198.51.100.{(i % 254) + 1}"
            rows.append({
                "ip_id": uid("IP"),
                "ip_address": ip,
                "country": str(self.rng.choice(self.cfg["countries"])),
                "city": self.fake.city(),
                "isp_type": str(self.rng.choice(["residential", "mobile", "datacenter"])),
                "is_vpn": bool(self.rng.random() < 0.05),
                "is_proxy": bool(self.rng.random() < 0.03),
                "is_tor": bool(self.rng.random() < 0.005),
            })
        return pd.DataFrame(rows)

    def beneficiaries(self, accounts: pd.DataFrame, companies: pd.DataFrame) -> pd.DataFrame:
        rows = []
        n = self.cfg["simulation"]["beneficiaries"]
        for _ in range(n):
            btype = str(self.rng.choice(["ACCOUNT", "COMPANY", "MERCHANT"], p=[0.7, 0.2, 0.1]))
            account_id = None
            company_id = None
            if btype == "ACCOUNT":
                account_id = str(self.rng.choice(accounts.account_id))
            elif btype == "COMPANY":
                company_id = str(self.rng.choice(companies.company_id))
            rows.append({
                "beneficiary_id": uid("BEN"),
                "beneficiary_type": btype,
                "account_id": account_id,
                "company_id": company_id,
                "country": str(self.rng.choice(self.cfg["countries"])),
                "risk_profile": "low",
            })
        return pd.DataFrame(rows)
