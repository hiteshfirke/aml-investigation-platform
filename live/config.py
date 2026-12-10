from __future__ import annotations

import os
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

import yaml


@dataclass(frozen=True)
class LevelSpec:
    plan_interval_s: float | None
    controlled_share: float


def _default_levels() -> dict[str, LevelSpec]:
    return {
        "off": LevelSpec(None, 0.0),
        "low": LevelSpec(300, 0.002),
        "normal": LevelSpec(120, 0.005),
        "high": LevelSpec(45, 0.01),
        "crime_wave": LevelSpec(15, 0.02),
    }


@dataclass(frozen=True)
class LiveConfig:
    postgres_uri: str = "postgresql+psycopg://aml_user:aml_pass@localhost:5432/aml_live"
    customers: int = 150_000
    accounts: int = 200_000
    compression: float = 10.0
    max_tps: int = 1000
    retention_bank_days: int = 14
    archive_dir: Path | None = Path("data/archive")
    min_free_disk_gb: float = 5.0
    worker_interval_s: float = 3.0
    window_bank_hours: int = 72
    scheme_horizon_bank_hours: float = 4.0
    tx_per_account_day: float = 3.0  # mean activity per account (realistic 2-5); sets steady-state tx/s
    sanction_share: float = 0.002
    offshore_share: float = 0.005
    levels: dict[str, LevelSpec] = field(default_factory=_default_levels)
    data_dir: Path = Path("data")
    extra_currencies: tuple[str, ...] = ()  # accepted by the ingest API besides INR
    api_statement_timeout_s: float = 15.0  # per statement on the API's connections; 0 disables
    seed: int | None = None


def load_live_config(path: Path = Path("config/live.yaml")) -> LiveConfig:
    raw = {}
    if Path(path).exists():
        raw = yaml.safe_load(Path(path).read_text()) or {}
    known = {f.name for f in fields(LiveConfig)}
    unknown = set(raw) - known
    if unknown:
        raise ValueError(f"unknown live config keys: {sorted(unknown)}")
    if "levels" in raw:
        levels = _default_levels()
        levels.update({k: LevelSpec(**v) for k, v in raw["levels"].items()})
        raw["levels"] = levels
    for key in ("archive_dir", "data_dir"):
        if raw.get(key) is not None:
            raw[key] = Path(raw[key])
    cfg = LiveConfig(**raw)
    uri = os.getenv("AML_POSTGRES_URI")
    return replace(cfg, postgres_uri=uri) if uri else cfg
