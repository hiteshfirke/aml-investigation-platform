"""Bank clock: bank time runs `compression` times faster than the real (monotonic) clock."""
from __future__ import annotations

import time
from datetime import datetime, timedelta


class BankClock:
    def __init__(self, start: datetime, compression: float, now_fn=time.monotonic):
        self._now_fn, self.compression = now_fn, compression
        self._bank, self._real = start, now_fn()

    def now(self) -> datetime:
        return self._bank + timedelta(seconds=(self._now_fn() - self._real) * self.compression)

    def set_compression(self, x: float) -> None:
        self._bank, self._real = self.now(), self._now_fn()  # rebase so bank time stays continuous
        self.compression = x
