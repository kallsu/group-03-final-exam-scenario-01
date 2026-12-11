"""Controllable simulated clock for time-based rules (M3).

``now()`` is Unix time plus an adjustable offset, so a demo or test can jump to
17:59 Asia/Bangkok and watch the 18:00 closing boundary without waiting. The
offset is the only state; real elapsed time keeps flowing.
"""
from __future__ import annotations

from datetime import datetime
from threading import Lock
import time
from zoneinfo import ZoneInfo

TIMEZONE = ZoneInfo("Asia/Bangkok")


class ScenarioClock:
    def __init__(self, source=time.time, tz=TIMEZONE):
        self._source, self.tz = source, tz
        self._offset = 0.0
        self._lock = Lock()

    def __call__(self) -> float:
        return self.now()

    def now(self) -> float:
        with self._lock:
            return self._source() + self._offset

    def local(self) -> datetime:
        return datetime.fromtimestamp(self.now(), self.tz)

    def set_local(self, text: str) -> None:
        """Jump to a local wall time, e.g. '2026-12-15T17:59:00' (zone = clock tz)."""
        target = datetime.fromisoformat(text)
        if target.tzinfo is None:
            target = target.replace(tzinfo=self.tz)
        with self._lock:
            self._offset = target.timestamp() - self._source()

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("The simulated clock only moves forward")
        with self._lock:
            self._offset += seconds

    def reset(self) -> None:
        with self._lock:
            self._offset = 0.0

    @property
    def offset(self) -> float:
        with self._lock:
            return self._offset
