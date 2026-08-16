from __future__ import annotations
import numpy as np
import pandas as pd
from aml_simulator.utils import uid

class ScenarioBase:
    scenario_type = "BASE"

    def __init__(self, rng: np.random.Generator):
        self.rng = rng

    def create(self, accounts, companies, transactions, scenario_id: str):
        raise NotImplementedError

    def meta(self, scenario_id, start_time=None, end_time=None, description=""):
        return {
            "scenario_id": scenario_id,
            "scenario_type": self.scenario_type,
            "description": description,
            "start_time": start_time,
            "end_time": end_time,
            "severity": "high",
            "created_by_simulator": True,
        }

    def _transaction_window(self, transactions):
        if len(transactions):
            times = pd.to_datetime(transactions["timestamp"])
            return times.min(), times.max()
        now = pd.Timestamp.now()
        return now, now

    def _assign_timestamps(self, rows, base_time, count, duration_days=1):
        if count <= 0:
            return rows
        window = pd.date_range(base_time, periods=count, freq=f"{max(1, int(duration_days * 24 / max(1, count)))}h")
        for row, ts in zip(rows, window):
            row["timestamp"] = ts.isoformat()
        return rows
