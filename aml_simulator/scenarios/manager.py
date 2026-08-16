from __future__ import annotations
import uuid
from datetime import timedelta
from typing import Any

import numpy as np
import pandas as pd
from aml_simulator.scenarios.scenarios import SCENARIO_MAP


class ScenarioManager:
    def __init__(self, cfg: dict, rng: np.random.Generator):
        self.cfg = cfg
        self.rng = rng
        self.sequence_config = cfg.get("scenario_sequences", []) or []
        self.scenario_config = cfg.get("scenarios", {}) or {}
        self.concept_drift = cfg.get("concept_drift", {}) or {}
        self.drift_periods = self.concept_drift.get("periods", []) or []
        self.drift_profiles = self.concept_drift.get("profiles", {}) or {}
        self.difficulty = cfg.get("difficulty", {}) or {}
        self.difficulty_level = self.difficulty.get("level", "medium")
        self.difficulty_profiles = self.difficulty.get("profiles", {}) or {}
        self.difficulty_profile = self.difficulty_profiles.get(self.difficulty_level, {})

    def generate(
        self,
        accounts: pd.DataFrame,
        companies: pd.DataFrame,
        transactions: pd.DataFrame,
        account_devices: pd.DataFrame,
        ips: pd.DataFrame,
        days: int,
    ):
        scenario_rows = []
        scenarios = []
        scenario_entities = []
        simulation_start = self._simulation_start(transactions, days)

        scenario_rows, scenarios, scenario_entities, transactions = self._generate_count_scenarios(
            accounts,
            companies,
            transactions,
            account_devices,
            ips,
            simulation_start,
            days,
            scenario_rows,
            scenarios,
            scenario_entities,
        )

        scenario_rows, scenarios, scenario_entities, transactions = self._generate_sequence_scenarios(
            accounts,
            companies,
            transactions,
            account_devices,
            ips,
            simulation_start,
            days,
            scenario_rows,
            scenarios,
            scenario_entities,
        )

        return scenario_rows, scenarios, scenario_entities, transactions

    def _generate_count_scenarios(
        self,
        accounts: pd.DataFrame,
        companies: pd.DataFrame,
        transactions: pd.DataFrame,
        account_devices: pd.DataFrame,
        ips: pd.DataFrame,
        simulation_start: pd.Timestamp,
        days: int,
        scenario_rows: list[dict[str, Any]],
        scenarios: list[dict[str, Any]],
        scenario_entities: list[dict[str, Any]],
    ):
        for key, count in self.scenario_config.items():
            if key == "scenario_sequences":
                continue
            cls = SCENARIO_MAP.get(key)
            if cls is None:
                continue
            for _ in range(int(count)):
                sid = f"SCN_{uuid.uuid4().hex[:8]}"
                period = self._choose_drift_period()
                scenario_settings = self._build_scenario_settings(period, simulation_start, days)
                generator = cls(self.rng)
                rows, entities = generator.create(accounts, companies, transactions, sid, scenario_settings)
                if not rows:
                    continue
                rows = self._apply_drift_and_difficulty(rows, scenario_settings)
                rows = self._attach_devices_and_ips(rows, account_devices, ips, scenario_settings)
                # Normalize timestamps to second precision to avoid parsing issues later
                for r in rows:
                    ts = r.get("timestamp")
                    if ts is not None:
                        try:
                            p = pd.to_datetime(ts)
                            r["timestamp"] = p.strftime("%Y-%m-%dT%H:%M:%S")
                        except Exception:
                            # leave as-is on parse failure
                            pass
                scenario_rows.extend(rows)
                scenario_entities.extend(self._normalize_entities(entities, key, sid))
                start_time, end_time = self._extract_time_bounds(rows)
                scenarios.append(
                    self._meta(
                        sid,
                        key,
                        start_time,
                        end_time,
                        drift_period=scenario_settings.get("drift_period"),
                        drift_profile=scenario_settings.get("drift_profile_name"),
                        difficulty_level=scenario_settings.get("difficulty_level"),
                    )
                )
                transactions = pd.concat([transactions, pd.DataFrame(rows)], ignore_index=True)
        return scenario_rows, scenarios, scenario_entities, transactions

    def _generate_sequence_scenarios(
        self,
        accounts: pd.DataFrame,
        companies: pd.DataFrame,
        transactions: pd.DataFrame,
        account_devices: pd.DataFrame,
        ips: pd.DataFrame,
        simulation_start: pd.Timestamp,
        days: int,
        scenario_rows: list[dict[str, Any]],
        scenarios: list[dict[str, Any]],
        scenario_entities: list[dict[str, Any]],
    ):
        for sequence in self.sequence_config:
            name = sequence.get("name", "combined_sequence")
            stages = sequence.get("stages", [])
            count = int(sequence.get("count", 1))

            for _ in range(count):
                sid = f"SCN_{uuid.uuid4().hex[:8]}"
                period = self._choose_drift_period()
                scenario_settings = self._build_scenario_settings(period, simulation_start, days)
                combined_rows = []
                combined_entities = []
                combined_transactions = transactions.copy()
                stage_type_parts = []

                for stage_key in stages:
                    cls = SCENARIO_MAP.get(stage_key)
                    if cls is None:
                        continue
                    stage_type_parts.append(stage_key.upper())
                    generator = cls(self.rng)
                    stage_rows, stage_entities = generator.create(
                        accounts,
                        companies,
                        combined_transactions,
                        sid,
                        scenario_settings,
                    )
                    if not stage_rows:
                        continue
                    stage_rows = self._apply_drift_and_difficulty(stage_rows, scenario_settings)
                    stage_rows = self._attach_devices_and_ips(stage_rows, account_devices, ips, scenario_settings)
                    # Normalize timestamps to second precision for sequence stages
                    for r in stage_rows:
                        ts = r.get("timestamp")
                        if ts is not None:
                            try:
                                p = pd.to_datetime(ts)
                                r["timestamp"] = p.strftime("%Y-%m-%dT%H:%M:%S")
                            except Exception:
                                pass
                    combined_rows.extend(stage_rows)
                    combined_transactions = pd.concat([combined_transactions, pd.DataFrame(stage_rows)], ignore_index=True)
                    combined_entities.extend(self._normalize_entities(stage_entities, stage_key, sid))

                if not combined_rows:
                    continue
 
                scenario_rows.extend(combined_rows)
                scenario_entities.extend(combined_entities)
                start_time, end_time = self._extract_time_bounds(combined_rows)
                scenarios.append(
                    self._meta(
                        sid,
                        f"COMBINED_{'_'.join(stage_type_parts)}",
                        start_time,
                        end_time,
                        name,
                        drift_period=scenario_settings.get("drift_period"),
                        drift_profile=scenario_settings.get("drift_profile_name"),
                        difficulty_level=scenario_settings.get("difficulty_level"),
                    )
                )
                transactions = pd.concat([transactions, pd.DataFrame(combined_rows)], ignore_index=True)

        return scenario_rows, scenarios, scenario_entities, transactions

    def _normalize_entities(self, entities: list[tuple[str, str, str]], stage_key: str, scenario_id: str) -> list[dict[str, str]]:
        normalized = []
        for entity_type, entity_id, role in entities:
            normalized.append({
                "id": f"{scenario_id}_{stage_key}_{entity_id}",
                "scenario_id": scenario_id,
                "entity_type": entity_type,
                "entity_id": entity_id,
                "role": f"{stage_key.upper()}_{role}",
            })
        return normalized

    def _choose_drift_period(self):
        if not self.concept_drift.get("enabled", False) or not self.drift_periods:
            return None
        weights = [max(1, int(period.get("end_day", 0) - period.get("start_day", 1) + 1)) for period in self.drift_periods]
        probabilities = np.array(weights, dtype=float)
        probabilities /= probabilities.sum()
        return self.rng.choice(self.drift_periods, p=probabilities.tolist())

    def _build_scenario_settings(self, period: dict[str, Any] | None, simulation_start: pd.Timestamp, days: int):
        if not period:
            period_start = simulation_start
            period_end = simulation_start + timedelta(days=max(1, days - 1))
            drift_profile = {}
            period_name = None
            profile_name = None
        else:
            day_index = int(self.rng.integers(period["start_day"] - 1, period["end_day"]))
            period_start = simulation_start + timedelta(days=day_index)
            period_end = simulation_start + timedelta(days=period.get("end_day", day_index))
            drift_profile = self.drift_profiles.get(period.get("profile", ""), {})
            period_name = period.get("name")
            profile_name = period.get("profile")

        return {
            "period_start": pd.Timestamp(period_start),
            "period_end": pd.Timestamp(period_end),
            "drift_period": period_name,
            "drift_profile": drift_profile,
            "drift_profile_name": profile_name,
            "difficulty_profile": self.difficulty_profile,
            "difficulty_level": self.difficulty_level,
        }

    def _apply_drift_and_difficulty(self, rows: list[dict[str, Any]], settings: dict[str, Any]):
        if not rows:
            return rows

        drift = settings.get("drift_profile", {}) or {}
        difficulty = settings.get("difficulty_profile", {}) or {}
        amount_multiplier = float(drift.get("amount_multiplier", 1.0)) * float(difficulty.get("amount_multiplier", 1.0))
        amount_noise = float(difficulty.get("amount_noise", 0.0))
        channel_mix = drift.get("channel_mix") or difficulty.get("channel_mix") or []
        velocity = drift.get("velocity") or difficulty.get("velocity") or "medium"
        timing = drift.get("timing") or difficulty.get("timing") or "normal"
        period_start = settings["period_start"].replace(hour=self._timing_start_hour(timing), minute=0, second=0, microsecond=0)
        period_end = settings.get("period_end", period_start + timedelta(days=1))

        timestamps = pd.to_datetime([row["timestamp"] for row in rows])
        source_start = timestamps.min()
        relative = timestamps - source_start
        velocity_factor = self._velocity_factor(velocity)
        scaled_relative = relative * velocity_factor

        if len(scaled_relative):
            max_offset = scaled_relative.max()
            allowed_duration = period_end - period_start
            if allowed_duration.total_seconds() > 0 and max_offset > allowed_duration:
                scaling = allowed_duration / max_offset
                scaled_relative = scaled_relative * scaling

        international_ratio = self._density_ratio(drift.get("international")) or self._density_ratio(difficulty.get("international"))

        for row, offset in zip(rows, scaled_relative):
            adjusted = period_start + offset
            row["timestamp"] = adjusted.isoformat()
            if row.get("amount") is not None:
                amount = float(row["amount"])
                noise = self.rng.normal(0, amount_noise)
                scaled_amount = round(max(1.0, amount * amount_multiplier * (1 + noise)), 2)
                row["amount"] = scaled_amount
            if channel_mix:
                row["channel"] = str(self.rng.choice(channel_mix))
            if international_ratio and row.get("sender_country") and row.get("receiver_country") and row["sender_country"] == row["receiver_country"]:
                if self.rng.random() < international_ratio:
                    other_countries = [c for c in self.cfg.get("countries", []) if c != row["sender_country"]]
                    if other_countries:
                        row["receiver_country"] = str(self.rng.choice(other_countries))
                        international_types = self.cfg.get("transaction_types", {}).get("international", [])
                        if international_types:
                            row["transaction_type"] = str(self.rng.choice(international_types))

        return rows

    def _density_ratio(self, value: Any) -> float:
        if value is None:
            return 0.0
        if isinstance(value, str):
            mapping = {"low": 0.05, "medium": 0.15, "high": 0.30}
            return mapping.get(value.lower(), 0.0)
        try:
            return float(value)
        except (ValueError, TypeError):
            return 0.0

    def _attach_devices_and_ips(self, rows: list[dict[str, Any]], account_devices: pd.DataFrame, ips: pd.DataFrame, settings: dict[str, Any]):
        if not rows:
            return rows
        if account_devices.empty:
            return rows

        account_device_map = {
            str(account_id): list(group.device_id.astype(str).to_numpy())
            for account_id, group in account_devices.groupby("account_id")
        }
        ip_ids = ips.ip_id.astype(str).to_numpy() if not ips.empty else []

        device_sharing = settings.get("drift_profile", {}).get("device_sharing") or settings.get("difficulty_profile", {}).get("device_sharing") or "medium"
        shared_device = None
        scenario_accounts = {
            row["sender_account_id"] for row in rows if row.get("sender_account_id") is not None
        }
        scenario_accounts |= {
            row["receiver_account_id"] for row in rows if row.get("receiver_account_id") is not None
        }
        scenario_devices = []
        for account_id in scenario_accounts:
            scenario_devices.extend(account_device_map.get(str(account_id), []))
        if device_sharing == "high" and scenario_devices:
            shared_device = str(self.rng.choice(scenario_devices))

        for row in rows:
            account_id = str(row.get("sender_account_id"))
            devices = account_device_map.get(account_id) or scenario_devices
            if device_sharing == "high" and shared_device:
                row["device_id"] = shared_device
            elif device_sharing == "low" and devices:
                row["device_id"] = str(self.rng.choice(devices))
            elif devices:
                row["device_id"] = str(self.rng.choice(devices))
            else:
                row["device_id"] = None

            if len(ip_ids):
                row["ip_id"] = str(self.rng.choice(ip_ids))

        return rows

    def _velocity_factor(self, velocity: str) -> float:
        if velocity == "high":
            return 0.25
        if velocity == "low":
            return 2.0
        return 1.0

    def _timing_start_hour(self, timing: str) -> int:
        if timing == "night":
            return 23
        if timing == "business_hours":
            return 10
        if timing == "normal":
            return 8
        return 0

    def _simulation_start(self, transactions: pd.DataFrame, days: int) -> pd.Timestamp:
        if len(transactions):
            return pd.to_datetime(transactions["timestamp"]).min().normalize()
        return pd.Timestamp.now().normalize() - timedelta(days=days)

    def _extract_time_bounds(self, rows: list[dict[str, Any]]):
        timestamps = [row["timestamp"] for row in rows if row.get("timestamp") is not None]
        if not timestamps:
            return None, None
        times = pd.to_datetime(timestamps)
        return times.min().isoformat(), times.max().isoformat()

    def _meta(
        self,
        scenario_id: str,
        scenario_type: str,
        start_time: str | None,
        end_time: str | None,
        name: str | None = "",
        drift_period: str | None = None,
        drift_profile: str | None = None,
        difficulty_level: str | None = None,
    ):
        return {
            "scenario_id": scenario_id,
            "scenario_type": scenario_type,
            "description": f"Combined scenario {name}" if name else f"Synthetic {scenario_type} scenario",
            "start_time": start_time,
            "end_time": end_time,
            "severity": "high",
            "created_by_simulator": True,
            "drift_period": drift_period,
            "drift_profile": drift_profile,
            "difficulty_level": difficulty_level,
        }
