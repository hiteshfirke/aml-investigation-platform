from __future__ import annotations

import numpy as np

class BehaviorModel:
    def __init__(self, cfg: dict, rng: np.random.Generator):
        self.cfg = cfg
        self.rng = rng
        self.profiles = cfg.get("behavior_profiles", {})
        self.amount_ranges = cfg.get("transaction_amounts", {
            "default": [100, 50000],
            "salary": [25000, 150000],
            "consumer": [50, 20000],
            "business": [500, 250000],
            "cash": [100, 40000],
            "international": [1000, 200000],
        })

    def profile(self, customer_type: str) -> dict:
        return self.profiles.get(customer_type, self.profiles.get("default", {}))

    def hourly_weights(self, customer_type: str) -> np.ndarray:
        weights = self.profile(customer_type).get("hourly_weights")
        if weights is None:
            return np.ones(24, dtype=float) / 24.0
        weights = np.array(weights, dtype=float)
        if weights.size != 24 or weights.sum() <= 0:
            return np.ones(24, dtype=float) / 24.0
        return weights / weights.sum()

    def transaction_rate(self, customer_type: str, days: int) -> float:
        return float(self.profile(customer_type).get("tx_per_day_mean", 0.9)) * days

    def login_rate(self, customer_type: str, days: int) -> float:
        return float(self.profile(customer_type).get("login_per_day_mean", 0.55)) * days

    def choose_day(self, days: int) -> int:
        day = int(np.clip(int(self.rng.normal(loc=days * 0.5, scale=max(1, days * 0.25))), 0, days - 1))
        return day

    def choose_hour(self, customer_type: str, drift_timing: str | None = None) -> int:
        """If drift_timing provided (night/business_hours/normal), honor it; otherwise use profile hourly weights."""
        if drift_timing:
            if drift_timing == "night":
                return int(self.rng.choice([22, 23, 0, 1, 2, 3, 4, 5]))
            if drift_timing == "business_hours":
                return int(self.rng.integers(9, 18))
            if drift_timing == "normal":
                return int(self.rng.integers(8, 21))
        # Fall back to hourly_weights
        weights = self.hourly_weights(customer_type)
        return int(self.rng.choice(np.arange(24), p=weights))

    def is_domestic(self, customer_type: str) -> bool:
        return self.rng.random() >= float(self.profile(customer_type).get("international_ratio", 0.05))

    def choose_transaction_type(self, customer_type: str, domestic: bool) -> str:
        profile = self.profile(customer_type)
        if not domestic:
            return str(self.rng.choice(self.cfg["transaction_types"]["international"]))

        choice_prob = self.rng.random()
        cash_threshold = float(profile.get("cash_ratio", 0.10))
        merchant_threshold = cash_threshold + float(profile.get("merchant_ratio", 0.25))
        transfer_threshold = merchant_threshold + float(profile.get("account_transfer_ratio", 0.20))

        if choice_prob < cash_threshold:
            return str(self.rng.choice(["CASH_DEPOSIT", "CASH_WITHDRAWAL", "ATM_WITHDRAWAL"]))
        if choice_prob < merchant_threshold:
            return str(self.rng.choice(["CARD_PAYMENT", "POS_PAYMENT", "ONLINE_CARD_PAYMENT", "MERCHANT_SETTLEMENT"]))
        if choice_prob < transfer_threshold:
            return str(self.rng.choice(["UPI", "IMPS", "NEFT", "RTGS", "INTERNAL_TRANSFER"]))
        return str(self.rng.choice(["SALARY", "SUPPLIER_PAYMENT", "INVOICE_PAYMENT", "TAX_PAYMENT", "LOAN_DISBURSEMENT", "LOAN_REPAYMENT"]))

    def amount_range(self, tx_type: str) -> tuple[float, float]:
        if tx_type == "SALARY":
            return self.amount_ranges.get("salary", self.amount_ranges.get("default", [100, 50000]))
        if tx_type in {"CARD_PAYMENT", "POS_PAYMENT", "ONLINE_CARD_PAYMENT", "MERCHANT_SETTLEMENT"}:
            return self.amount_ranges.get("consumer", self.amount_ranges.get("default", [100, 50000]))
        if tx_type in {"CASH_DEPOSIT", "CASH_WITHDRAWAL", "ATM_WITHDRAWAL"}:
            return self.amount_ranges.get("cash", self.amount_ranges.get("default", [100, 50000]))
        if tx_type in {"SUPPLIER_PAYMENT", "INVOICE_PAYMENT", "TAX_PAYMENT", "LOAN_DISBURSEMENT", "LOAN_REPAYMENT"}:
            return self.amount_ranges.get("business", self.amount_ranges.get("default", [100, 50000]))
        if tx_type in self.cfg["transaction_types"]["international"]:
            return self.amount_ranges.get("international", self.amount_ranges.get("default", [1000, 200000]))
        return self.amount_ranges.get("default", [100, 50000])

    def sample_amount(self, tx_type: str, customer_type: str, drift_profile: dict | None = None) -> float:
        lo, hi = self.amount_range(tx_type)
        median = max(1.0, np.sqrt(lo * hi))
        amount = float(self.rng.lognormal(np.log(median), 0.95))
        amount = float(np.clip(amount, lo, hi))
        # Optional: allow drift_profile to post-adjust; default keep unchanged (drift applied upstream)
        return round(amount, 2)
