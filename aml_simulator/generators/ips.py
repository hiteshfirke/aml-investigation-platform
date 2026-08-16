from __future__ import annotations

import numpy as np
import pandas as pd
from faker import Faker
from datetime import datetime, timedelta

from aml_simulator.utils import uid


class IPGenerator:
    def __init__(self, cfg: dict, rng: np.random.Generator):
        self.cfg = cfg
        self.rng = rng
        self.fake = Faker()
        self.fake.seed_instance(int(rng.integers(0, 2**31 - 1)))

    def _fake_ip(self, index: int) -> str:
        return f"198.51.100.{(index % 254) + 1}"

    def generate(self) -> pd.DataFrame:
        rows = []
        for i in range(self.cfg["simulation"]["ips"]):
            first_seen = self.fake.date_time_between(start_date="-2y", end_date="-30d")
            rows.append({
                "ip_id": uid("IP"),
                "ip_address": self._fake_ip(i),
                "country": str(self.rng.choice(self.cfg["countries"])),
                "city": self.fake.city(),
                "isp_type": str(self.rng.choice(["residential", "mobile", "datacenter", "satellite"])),
                "is_vpn": bool(self.rng.random() < 0.05),
                "is_proxy": bool(self.rng.random() < 0.03),
                "is_tor": bool(self.rng.random() < 0.005),
                "first_seen": str(first_seen),
            })
        return pd.DataFrame(rows)
