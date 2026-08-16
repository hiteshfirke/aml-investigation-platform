from __future__ import annotations

import numpy as np
import pandas as pd

from aml_simulator.generators.accounts import AccountGenerator
from aml_simulator.generators.customers import CustomerGenerator


class PopulationGenerator:
    def __init__(self, cfg: dict, rng: np.random.Generator):
        self.cfg = cfg
        self.rng = rng
        self.customer_generator = CustomerGenerator(cfg, rng)
        self.account_generator = AccountGenerator(cfg, rng)

    def customers(self) -> pd.DataFrame:
        return self.customer_generator.generate()

    def accounts(self, customers: pd.DataFrame) -> pd.DataFrame:
        return self.account_generator.generate(customers)
