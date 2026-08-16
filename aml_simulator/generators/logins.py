from __future__ import annotations
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from aml_simulator.generators.behavior import BehaviorModel
from aml_simulator.utils import uid


class LoginGenerator:
    def __init__(self, cfg: dict, rng: np.random.Generator):
        self.cfg = cfg
        self.rng = rng
        self.behavior = BehaviorModel(cfg, rng)

    def _event_count(self, account_status: str, customer_type: str, days: int) -> int:
        base = self.behavior.login_rate(customer_type, days)
        if account_status == "DORMANT":
            base *= 0.25
        elif account_status == "FROZEN":
            base *= 0.1
        return max(1, int(self.rng.poisson(base)))

    def generate(self, accounts, customers, account_devices, ips, days=30):
        device_map = account_devices.groupby("account_id")["device_id"].apply(list).to_dict()
        ip_ids = ips.ip_id.to_numpy()
        account_country = accounts.set_index("account_id")["country"].to_dict()
        customer_type = customers.set_index("customer_id")["customer_type"].to_dict()
        start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days)
        rows = []

        for account in accounts.itertuples(index=False):
            ctype = customer_type.get(account.customer_id, "default")
            count = self._event_count(account.status, ctype, days)
            devices = device_map.get(account.account_id, [])
            last_device = str(self.rng.choice(devices)) if devices else None
            for _ in range(count):
                day_offset = int(np.clip(int(self.rng.normal(loc=days * 0.5, scale=max(1, days * 0.25))), 0, days - 1))
                dt = start + timedelta(
                    days=day_offset,
                    hours=int(self.rng.integers(6, 24)),
                    minutes=int(self.rng.integers(0, 60)),
                )
                event_roll = self.rng.random()
                if event_roll < 0.05:
                    event_type = "PASSWORD_CHANGED"
                elif event_roll < 0.10:
                    event_type = "DEVICE_REGISTERED"
                    if devices:
                        last_device = str(self.rng.choice(devices))
                elif event_roll < 0.16:
                    event_type = "DEVICE_CHANGED"
                    if devices:
                        last_device = str(self.rng.choice([d for d in devices if d != last_device] or devices))
                elif event_roll < 0.24:
                    event_type = "IP_CHANGED"
                elif event_roll < 0.30:
                    event_type = "LOCATION_CHANGED"
                else:
                    event_type = "LOGIN" if self.rng.random() < 0.7 else "LOGOUT"

                ip_id = str(self.rng.choice(ip_ids)) if ip_ids.size else None
                rows.append({
                    "event_id": uid("LOG"),
                    "account_id": account.account_id,
                    "timestamp": dt.isoformat(),
                    "device_id": last_device,
                    "ip_id": ip_id,
                    "country": account_country.get(account.account_id, "IN"),
                    "city": "SyntheticCity",
                    "event_type": event_type,
                    "success": True,
                })
        return pd.DataFrame(rows).sort_values("timestamp").reset_index(drop=True)
