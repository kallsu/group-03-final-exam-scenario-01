"""US-07 (M4): device alerts and recovery derived from actuator evidence.

An alert is raised when a registered actuator's last status report has gone
stale (disconnected or silent), when a registered actuator has never reported
within the grace period, or when its latest command was not confirmed (timed
out or not published). It recovers when fresh status returns or a later
command is confirmed. Raise and recover transitions are persisted with safe
diagnostics only (device, alert kind, short detail).
"""
from __future__ import annotations

import logging
from threading import Lock, Thread, Event
import time

logger = logging.getLogger(__name__)
NO_STATUS_GRACE_SECONDS = 20
UNCONFIRMED = {"timed_out": "Command not confirmed within 10 s",
               "publication_failed": "Command was not acknowledged by MQTT"}


class AlertService:
    def __init__(self, actuators, store, clock=time.monotonic, utcnow=None):
        self.actuators, self.store, self.clock = actuators, store, clock
        self._first_seen: dict[str, float] = {}
        self._active: dict[tuple[str, str], dict] = {}
        self._lock = Lock()
        self._stop = Event()
        self._thread = None

    def _current(self):
        found = {}
        now = self.clock()
        for row in self.actuators.actuators()["actuators"]:
            device = row["device_id"]
            self._first_seen.setdefault(device, now)
            observed, command = row["observed"], row.get("command") or {}
            if observed["state"] == "stale":
                found[(device, "device_stale")] = "No fresh status report; state is unconfirmed"
            elif observed["state"] == "unknown" and row["activation"] == "active" \
                    and now - self._first_seen[device] >= NO_STATUS_GRACE_SECONDS:
                found[(device, "no_status")] = "Registered actuator has not reported status"
            if command.get("state") in UNCONFIRMED:
                found[(device, "command_unconfirmed")] = UNCONFIRMED[command["state"]]
        return found

    def evaluate(self):
        with self._lock:
            found = self._current()
            for key, detail in found.items():
                if key not in self._active:
                    self._active[key] = dict(device_id=key[0], kind=key[1], detail=detail)
                    self._persist("raised", key, detail)
            for key in [k for k in self._active if k not in found]:
                self._active.pop(key)
                self._persist("recovered", key, "Fresh evidence received")
            return [dict(v) for v in self._active.values()]

    def _persist(self, event, key, detail):
        logger.warning("Alert %s: %s %s", event, key[0], key[1])
        try:
            self.store.record_alert(event=event, device_id=key[0], kind=key[1], detail=detail)
        except Exception as exc:  # diagnostics must never break status reads
            logger.error("Alert persistence failed: %s", type(exc).__name__)

    def start(self, interval=2.0):
        def loop():
            while not self._stop.wait(interval):
                try:
                    self.evaluate()
                except Exception as exc:
                    logger.error("Alert evaluation failed: %s", type(exc).__name__)
        self._thread = Thread(target=loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
