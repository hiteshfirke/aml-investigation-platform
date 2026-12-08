from live.config import load_live_config


def test_defaults_match_spec(tmp_path):
    p = tmp_path / "live.yaml"
    p.write_text("")
    cfg = load_live_config(p)
    assert cfg.customers == 150_000 and cfg.compression == 10.0 and cfg.max_tps == 1000
    assert cfg.retention_bank_days == 14 and cfg.min_free_disk_gb == 5.0
    assert cfg.worker_interval_s == 3.0 and cfg.window_bank_hours == 72
    assert set(cfg.levels) == {"off", "low", "normal", "high", "crime_wave"}
    assert cfg.tx_per_account_day == 3.0
    assert cfg.levels["off"].plan_interval_s is None


def test_repo_yaml_loads_and_matches_defaults():
    from pathlib import Path
    cfg = load_live_config(Path("config/live.yaml"))
    assert cfg.levels["crime_wave"].plan_interval_s == 15 and cfg.archive_dir == Path("data/archive")


def test_env_overrides_postgres_uri(tmp_path, monkeypatch):
    p = tmp_path / "live.yaml"
    p.write_text("")
    monkeypatch.setenv("AML_POSTGRES_URI", "postgresql+psycopg://x@h/db")
    assert load_live_config(p).postgres_uri == "postgresql+psycopg://x@h/db"
