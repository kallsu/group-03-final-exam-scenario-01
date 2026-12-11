"""Buffer automation decisions and publish them to the backend (M3).

Decisions are buffered in memory and flushed from the service loop, so a slow
or unavailable backend never blocks rule evaluation. A failed flush keeps the
entries (bounded) for the next attempt.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import os
from threading import Lock
from urllib.error import URLError
from urllib.request import Request, urlopen

from configurations.room_layout import DEVICE_ROOMS

logger = logging.getLogger(__name__)
MAX_BUFFER = 500


def entry_json(entry):
    d = entry.decision
    return dict(decided_at=datetime.fromtimestamp(entry.at, timezone.utc).isoformat(),
                rule_id=d.rule_id, device_id=d.device_id, room=DEVICE_ROOMS.get(d.device_id),
                value=d.value, outcome=entry.outcome, reason=d.reason)


class HttpRecorder:
    def __init__(self, base_url=None, token=None, opener=urlopen):
        self.base_url = (base_url or os.getenv("BACKEND_API_URL", "http://backend:8000")).rstrip("/")
        self.token = token if token is not None else os.getenv("AUTOMATION_TOKEN", "")
        self.opener = opener
        self._buffer, self._lock = [], Lock()

    def record(self, entry):
        with self._lock:
            self._buffer.append(entry_json(entry))
            del self._buffer[:-MAX_BUFFER]

    def _request(self, method, path, body):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = Request(f"{self.base_url}{path}", data=json.dumps(body).encode("utf-8"),
                          headers=headers, method=method)
        with self.opener(request, timeout=3) as response:
            return 200 <= response.status < 300

    def flush(self):
        with self._lock:
            batch, self._buffer = self._buffer[:100], self._buffer[100:]
        if not batch:
            return True
        try:
            if self._request("POST", "/api/v1/automation/decisions", {"decisions": batch}):
                return True
        except (URLError, OSError) as exc:
            logger.warning("Decision flush failed: %s", type(exc).__name__)
        with self._lock:
            self._buffer[:0] = batch
        return False

    def push_state(self, state):
        try:
            return self._request("PUT", "/api/v1/automation/state", state)
        except (URLError, OSError) as exc:
            logger.warning("State push failed: %s", type(exc).__name__)
            return False
