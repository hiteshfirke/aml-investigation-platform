from __future__ import annotations

import numpy as np
import pandas as pd
from faker import Faker
from datetime import datetime, timedelta

from aml_simulator.utils import uid


class DeviceGenerator:
    def __init__(self, cfg: dict, rng: np.random.Generator):
        self.cfg = cfg
        self.rng = rng
        self.fake = Faker()
        self.fake.seed_instance(int(rng.integers(0, 2**31 - 1)))

    def generate(self) -> pd.DataFrame:
        rows = []
        os_list = ["Android", "iOS", "Windows", "macOS"]
        browsers = ["Chrome", "Safari", "Edge", "Firefox"]
        start = datetime.now() - timedelta(days=730)
        for _ in range(self.cfg["simulation"]["devices"]):
            first_seen = self.fake.date_time_between(start_date="-2y", end_date="-30d")
            last_seen = self.fake.date_time_between(start_date=first_seen, end_date="now")
            rows.append({
                "device_id": uid("DEV"),
                "device_type": str(self.rng.choice(["mobile", "desktop", "tablet"])).upper(),
                "os": str(self.rng.choice(os_list)),
                "browser": str(self.rng.choice(browsers)),
                "device_model": f"SyntheticModel-{self.rng.integers(100, 999)}",
                "country": str(self.rng.choice(self.cfg["countries"])),
                "first_seen": str(first_seen),
                "last_seen": str(last_seen),
                "is_emulator": bool(self.rng.random() < 0.01),
                "is_vpn_capable": bool(self.rng.random() < 0.15),
            })
        return pd.DataFrame(rows)
