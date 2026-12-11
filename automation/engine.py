"""S01 automation rule engine (M2, shared by US-01..US-05).

Rules turn readings (and clock ticks) into Decisions. The engine arbitrates
between rules by priority, skips commands that would not change the observed
actuator state, and hands the winning Decision to a Commander, which sends it
through the backend's authorised command API. Every decision, sent or skipped,
is kept in ``engine.log`` for the dashboard and tests.

Precedence (documented in evidence/group-answer.yml, agreed with M3):
    safety (40) > manual operator override (30) > schedule (20) > sensor rules (10)
"""
from __future__ import annotations

from dataclasses import dataclass, field
import logging
import time
from threading import RLock

from configurations.device_registry import ACTUATOR_IDS, DEVICE_REGISTRY
from configurations.room_layout import DEVICE_ROOMS

logger = logging.getLogger(__name__)

PRIORITY_SENSOR = 10
PRIORITY_SCHEDULE = 20
PRIORITY_MANUAL = 30
PRIORITY_SAFETY = 40

# How long a manual operator command suppresses lower-priority automation.
MANUAL_OVERRIDE_SECONDS = 15 * 60
# Minimum gap before re-sending the same unconfirmed command.
RESEND_SECONDS = 10


@dataclass(frozen=True)
class Decision:
    device_id: str
    value: bool
    rule_id: str
    reason: str
    priority: int = PRIORITY_SENSOR


@dataclass
class Reading:
    device_id: str
    metric: str
    value: object
    room: str
    at: float


class Rule:
    """Base class: override one or both hooks and return Decisions."""

    rule_id = "rule"

    def on_reading(self, reading: Reading, engine: "AutomationEngine") -> list[Decision]:
        return []

    def on_tick(self, now: float, engine: "AutomationEngine") -> list[Decision]:
        return []


@dataclass
class LogEntry:
    at: float
    decision: Decision
    outcome: str  # sent | send_failed | unchanged | overridden


class AutomationEngine:
    def __init__(self, rules, commander, clock=time.time, sink=None):
        self.rules = list(rules)
        self.commander = commander
        self.clock = clock
        # sink.record(entry) persists decisions (M3: backend automation log).
        self.sink = sink
        # Actuator runtime from observed status (US-03 reduced light runtime).
        self._on_since: dict[str, float] = {}
        self._on_total: dict[str, float] = {}
        self._lock = RLock()
        self.observed: dict[str, bool] = {}      # actuator -> last reported state
        self.latest: dict[str, Reading] = {}     # sensor -> last reading
        self._sent: dict[str, tuple[bool, float]] = {}
        self._manual: dict[str, tuple[bool, float]] = {}
        self.log: list[LogEntry] = []

    # ---- inputs -----------------------------------------------------------
    def reading(self, device_id: str, metric: str, value: object) -> list[LogEntry]:
        spec = DEVICE_REGISTRY.get(device_id)
        if spec is None or spec.kind != "sensor" or spec.metric != metric:
            return []
        reading = Reading(device_id, metric, value, DEVICE_ROOMS[device_id], self.clock())
        with self._lock:
            self.latest[device_id] = reading
            decisions = [d for rule in self.rules for d in rule.on_reading(reading, self)]
            return self._apply(decisions)

    def tick(self) -> list[LogEntry]:
        now = self.clock()
        with self._lock:
            decisions = [d for rule in self.rules for d in rule.on_tick(now, self)]
            return self._apply(decisions)

    def status(self, device_id: str, value: bool) -> None:
        if device_id in ACTUATOR_IDS and type(value) is bool:
            with self._lock:
                now = self.clock()
                if value and device_id not in self._on_since:
                    self._on_since[device_id] = now
                elif not value and device_id in self._on_since:
                    started = self._on_since.pop(device_id)
                    self._on_total[device_id] = self._on_total.get(device_id, 0.0) + now - started
                self.observed[device_id] = value

    def runtime(self) -> dict[str, float]:
        """Seconds each actuator has been observed ON since the engine started."""
        now = self.clock()
        with self._lock:
            devices = set(self._on_total) | set(self._on_since)
            return {device: round(self._on_total.get(device, 0.0)
                                  + (now - self._on_since[device] if device in self._on_since else 0.0), 1)
                    for device in sorted(devices)}

    def manual(self, device_id: str, value: bool) -> None:
        """Record an operator command so automation respects it for a while."""
        with self._lock:
            self._manual[device_id] = (value, self.clock())

    # ---- arbitration ------------------------------------------------------
    def _apply(self, decisions: list[Decision]) -> list[LogEntry]:
        winners: dict[str, Decision] = {}
        for decision in decisions:
            current = winners.get(decision.device_id)
            if current is None or decision.priority > current.priority:
                winners[decision.device_id] = decision
        return [self._execute(decision) for decision in winners.values()]

    def _execute(self, decision: Decision) -> LogEntry:
        now = self.clock()
        manual = self._manual.get(decision.device_id)
        if manual and now - manual[1] < MANUAL_OVERRIDE_SECONDS and decision.priority < PRIORITY_MANUAL \
                and manual[0] != decision.value:
            return self._record(decision, "overridden")
        if self.observed.get(decision.device_id) is decision.value:
            return self._record(decision, "unchanged")
        sent = self._sent.get(decision.device_id)
        if sent and sent[0] is decision.value and now - sent[1] < RESEND_SECONDS:
            return self._record(decision, "unchanged")
        ok = bool(self.commander.send(decision))
        if ok:
            self._sent[decision.device_id] = (decision.value, now)
        return self._record(decision, "sent" if ok else "send_failed")

    def _record(self, decision: Decision, outcome: str) -> LogEntry:
        entry = LogEntry(self.clock(), decision, outcome)
        self.log.append(entry)
        del self.log[:-500]
        # Persist every action, and every schedule decision even if unchanged.
        if self.sink is not None and (outcome != "unchanged" or decision.priority >= PRIORITY_SCHEDULE):
            self.sink.record(entry)
        if outcome != "unchanged":
            logger.info("%s %s -> %s (%s): %s", decision.rule_id, decision.device_id,
                        decision.value, outcome, decision.reason)
        return entry
