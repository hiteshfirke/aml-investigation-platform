from __future__ import annotations
import hashlib
import uuid
from datetime import datetime

def uid(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"

def stable_seed(seed: int, value: str) -> int:
    digest = hashlib.sha256(f"{seed}:{value}".encode()).hexdigest()
    return int(digest[:8], 16)

def iso(dt: datetime) -> str:
    return dt.isoformat()
