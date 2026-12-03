from __future__ import annotations
from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd
from aml_simulator.generators.behavior import BehaviorModel
from aml_simulator.utils import uid

# Share of an account's transactions made on its household/shop group's shared device.
SHARED_DEVICE_RATE = {"high": 0.3, "medium": 0.1}


class TransactionGenerator:
    """
    Drift-aware transaction generator.

    For every generated transaction:
      - choose a day offset (0-based)
      - lookup active drift period/profile for that day
      - sample base behavior via BehaviorModel
      - apply drift profile modifiers (amount multiplier + noise, timing, tx-type/channel mixes,
        international ratio, device_sharing, and velocity)
    """

    def __init__(self, cfg: dict, rng: np.random.Generator):
        self.cfg = cfg
        self.rng = rng
        self.behavior = BehaviorModel(cfg, rng)
        # concept drift config
        self.concept_drift = cfg.get("concept_drift", {}) or {}
        self.drift_periods = self.concept_drift.get("periods", []) or []
        self.drift_profiles = self.concept_drift.get("profiles", {}) or {}
        self.transaction_types = cfg.get("transaction_types", {})
        # difficulty controls
        self.difficulty_cfg = cfg.get("difficulty", {}) or {}
        self.difficulty_level = self.difficulty_cfg.get("level")
        self.difficulty_profiles = self.difficulty_cfg.get("profiles", {}) or {}
        self.difficulty_profile = self.difficulty_profiles.get(self.difficulty_level, {}) if self.difficulty_level else {}

    # ---------------------------
    # Helper / lookup functions
    # ---------------------------
    def _drift_profile_for_day(self, day_offset: int) -> tuple[dict | None, dict]:
        """Return (period_def, profile_dict) for the provided 0-based day_offset."""
        day = int(day_offset) + 1
        for period in self.drift_periods:
            start = period.get("start_day")
            end = period.get("end_day")
            if start is None or end is None:
                continue
            if start <= day <= end:
                profile = self.drift_profiles.get(period.get("profile", ""), {}) or {}
                return period, profile
        return None, {}

    def _timing_hour(self, timing: str | None) -> int:
        """Return an hour (0-23) biased by timing label."""
        if timing == "night":
            return int(self.rng.choice([22, 23, 0, 1, 2, 3, 4, 5]))
        if timing == "business_hours":
            return int(self.rng.integers(9, 18))
        if timing == "normal":
            return int(self.rng.integers(8, 21))
        return int(self.rng.integers(0, 24))

    def _density_ratio(self, value: Any) -> float:
        """Map 'low/medium/high' or numeric to float ratio [0,1]."""
        if value is None:
            return 0.0
        if isinstance(value, str):
            mapping = {"low": 0.05, "medium": 0.15, "high": 0.30}
            return mapping.get(value.lower(), 0.0)
        try:
            return float(value)
        except (ValueError, TypeError):
            return 0.0

    def _choose_ip(self, sender_country: str, ip_ids: np.ndarray) -> str | None:
        if ip_ids.size == 0:
            return None
        return str(self.rng.choice(ip_ids))

    def _resolve_tx_type_mix(self, drift_profile: dict[str, Any]) -> list[str] | None:
        """
        If the drift_profile provides a transaction_type mix that maps to valid tx types,
        return that list to sample from. Otherwise None.
        """
        mix = drift_profile.get("transaction_type_mix") or drift_profile.get("tx_type_mix")
        if not mix:
            return None
        if isinstance(mix, str):
            mix = [mix]
        valid_types = set(self.transaction_types.get("normal", []) + self.transaction_types.get("international", []))
        if all(str(item) in valid_types for item in mix):
            return [str(item) for item in mix]
        return None

    def _apply_amount_drift(self, amount: float, drift_profile: dict[str, Any], difficulty_profile: dict[str, Any] | None = None) -> float:
        """
        Apply multiplier and optional noise from drift (and optionally difficulty).
        """
        multiplier = float(drift_profile.get("amount_multiplier", 1.0)) if drift_profile else 1.0
        noise = float(drift_profile.get("amount_noise", 0.0)) if drift_profile else 0.0
        # difficulty_profile can further adjust amplitude/noise if provided
        if difficulty_profile:
            multiplier *= float(difficulty_profile.get("amount_multiplier", 1.0))
            noise = max(noise, float(difficulty_profile.get("amount_noise", 0.0)))
        amt = float(amount) * multiplier
        if noise and noise > 0:
            amt *= 1.0 + float(self.rng.normal(0.0, noise))
        return round(float(max(1.0, amt)), 2)

    def _household_devices(self, account_ids, device_map) -> dict[str, str]:
        """account -> the device its household/shop group shares (not the account's own)."""
        shared: dict[str, str] = {}
        order = [str(a) for a in self.rng.permutation(account_ids)]
        i = 0
        while i < len(order):
            group = order[i:i + int(self.rng.integers(2, 5))]
            i += len(group)
            owner = next((a for a in group if device_map.get(a)), None)
            if owner is None:
                continue
            device = str(device_map[owner][0])
            for account in group:
                if account != owner and device not in map(str, device_map.get(account, [])):
                    shared[account] = device
        return shared

    # ---------------------------
    # Main generator
    # ---------------------------
    def generate(self, accounts, customers, account_devices, beneficiaries,
                 companies, merchants, ips, days: int, target: int) -> pd.DataFrame:
        # Lookup helpers
        customer_type = customers.set_index("customer_id")["customer_type"].to_dict()
        account_to_customer = accounts.set_index("account_id")["customer_id"].to_dict()
        account_country = accounts.set_index("account_id")["country"].to_dict()
        device_map = account_devices.groupby("account_id")["device_id"].apply(list).to_dict()

        beneficiary_ids = beneficiaries.beneficiary_id.to_numpy() if not beneficiaries.empty else np.array([], dtype=object)
        company_ids = companies.company_id.to_numpy() if not companies.empty else np.array([], dtype=object)
        merchant_ids = merchants.merchant_id.to_numpy() if not merchants.empty else np.array([], dtype=object)
        ip_ids = ips.ip_id.to_numpy() if not ips.empty else np.array([], dtype=object)
        account_ids = accounts.account_id.to_numpy() if not accounts.empty else np.array([], dtype=object)

        # Device sharing among ordinary customers happens within a small household or shop
        # group: each group of 2-4 accounts has one shared device (the first member's primary).
        shared_device = self._household_devices(account_ids, device_map)

        start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days)

        # difficulty profile for global adjustments (may be empty)
        diff_profile = self.difficulty_profile if hasattr(self, 'difficulty_profile') else {}

        # transaction rates from behavior model
        rates = []
        for account_id in account_ids:
            cid = account_to_customer[account_id]
            ctype = customer_type[cid]
            rates.append(self.behavior.transaction_rate(ctype, days))

        total_rate = sum(rates)
        scale = float(target) / total_rate if total_rate > 0 else 1.0

        rows = []
        for account_id, rate in zip(account_ids, rates):
            count_mean = max(1.0, rate * scale)
            count = max(1, int(self.rng.poisson(count_mean)))
            cid = account_to_customer[account_id]
            ctype = customer_type[cid]
            sender_country = account_country[account_id]
            for _ in range(count):
                # choose day first
                day_offset = self.behavior.choose_day(days)
                # lookup drift profile for this day (period and profile)
                period_def, drift_profile = self._drift_profile_for_day(day_offset)
                effective_drift = drift_profile or {}
                effective_diff = diff_profile or {}

                # timing hour: prefer drift timing, then difficulty timing, then behavior
                drift_timing = effective_drift.get("timing") or effective_diff.get("timing")
                if drift_timing:
                    hour = self._timing_hour(drift_timing)
                else:
                    # behavior.choose_hour can accept a drift_timing override
                    hour = self.behavior.choose_hour(ctype)

                dt = start + timedelta(
                    days=day_offset,
                    hours=hour,
                    minutes=int(self.rng.integers(0, 60)),
                    seconds=int(self.rng.integers(0, 60)),
                )

                # base domestic decision from behavior model then allow profile to alter
                domestic = self.behavior.is_domestic(ctype)
                if "international" in effective_drift:
                    ratio = self._density_ratio(effective_drift.get("international"))
                    domestic = self.rng.random() >= ratio
                elif "international" in effective_diff:
                    ratio = self._density_ratio(effective_diff.get("international"))
                    domestic = self.rng.random() >= ratio

                # tx type preference: prefer drift's tx_type_mix, then difficulty's
                tx_type_mix = self._resolve_tx_type_mix(effective_drift) or self._resolve_tx_type_mix(effective_diff)
                if tx_type_mix:
                    tx_type = str(self.rng.choice(tx_type_mix))
                else:
                    tx_type = self.behavior.choose_transaction_type(ctype, domestic)

                # sample base amount then apply both drift and difficulty adjustments
                amount = self.behavior.sample_amount(tx_type, ctype)
                amount = self._apply_amount_drift(amount, effective_drift, effective_diff)

                # device selection: prefer explicit setting in drift, then difficulty
                device_sharing = effective_drift.get("device_sharing") or effective_diff.get("device_sharing")
                share_rate = SHARED_DEVICE_RATE.get(device_sharing, 0.0)
                if account_id in shared_device and self.rng.random() < share_rate:
                    device_id = shared_device[account_id]
                else:
                    device_id = str(self.rng.choice(device_map.get(account_id, []))) if account_id in device_map else None

                ip_id = self._choose_ip(sender_country, ip_ids)

                beneficiary_id = None
                company_id = None
                merchant_id = None
                receiver = None
                receiver_country = sender_country

                if tx_type in {"CARD_PAYMENT", "POS_PAYMENT", "ONLINE_CARD_PAYMENT", "MERCHANT_SETTLEMENT"}:
                    merchant_id = str(self.rng.choice(merchant_ids)) if merchant_ids.size else None
                    receiver = None
                elif tx_type in {"CASH_DEPOSIT", "CASH_WITHDRAWAL", "ATM_WITHDRAWAL"}:
                    receiver = None
                elif tx_type in {"SUPPLIER_PAYMENT", "INVOICE_PAYMENT", "TAX_PAYMENT", "LOAN_DISBURSEMENT", "LOAN_REPAYMENT", "SALARY"}:
                    company_id = str(self.rng.choice(company_ids)) if company_ids.size else None
                    receiver = None
                elif tx_type in self.transaction_types.get("international", []):
                    other_countries = [c for c in self.cfg.get("countries", []) if c != sender_country]
                    receiver_country = str(self.rng.choice(other_countries)) if other_countries else sender_country
                    receiver = str(self.rng.choice(account_ids)) if account_ids.size > 1 else None
                    while receiver == account_id and account_ids.size > 1:
                        receiver = str(self.rng.choice(account_ids))
                    beneficiary_id = str(self.rng.choice(beneficiary_ids)) if beneficiary_ids.size else None
                else:
                    receiver = str(self.rng.choice(account_ids)) if account_ids.size > 1 else None
                    while receiver == account_id and account_ids.size > 1:
                        receiver = str(self.rng.choice(account_ids))
                    if beneficiary_ids.size and self.rng.random() < 0.55:
                        beneficiary_id = str(self.rng.choice(beneficiary_ids))

                # channel selection: prefer drift channel_mix, then difficulty channel_mix
                channel = str(self.rng.choice(self.cfg["channels"]))
                chan_mix = effective_drift.get("channel_mix") or effective_diff.get("channel_mix")
                if chan_mix:
                    if isinstance(chan_mix, list):
                        channel = str(self.rng.choice(chan_mix))
                    else:
                        channel = str(chan_mix)

                rows.append({
                    "transaction_id": uid("TX"),
                    "timestamp": dt.isoformat(),
                    "sender_account_id": account_id,
                    "receiver_account_id": receiver,
                    "beneficiary_id": beneficiary_id,
                    "company_id": company_id,
                    "merchant_id": merchant_id,
                    "amount": amount,
                    "currency": "INR",
                    "transaction_type": tx_type,
                    "channel": channel,
                    "sender_country": sender_country,
                    "receiver_country": receiver_country,
                    "device_id": device_id,
                    "ip_id": ip_id,
                    "status": "SUCCESS",
                    "reference_transaction_id": None,
                    "scenario_id": None,
                    "ground_truth_label": "NORMAL",
                    # Add drift and difficulty metadata for easier grouping/validation
                    "drift_period": period_def.get("name") if period_def else None,
                    "drift_profile_name": period_def.get("profile") if period_def else None,
                    "difficulty_level": self.difficulty_level,
                    "difficulty_profile_name": self.difficulty_level,
                })

        return pd.DataFrame(rows).sort_values("timestamp").reset_index(drop=True)
