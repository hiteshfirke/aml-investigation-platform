import os
from pathlib import Path

import yaml


def load_config(path: str | Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_env_file(path: str | Path = Path(__file__).resolve().parents[1] / ".env") -> None:
    """Read KEY=VALUE lines from the project's gitignored .env into the environment.

    Variables already set in the environment win, so a shell export still overrides the file.
    """
    path = Path(path)
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.removeprefix("export ").split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))
