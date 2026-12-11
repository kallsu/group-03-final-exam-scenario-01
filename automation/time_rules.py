"""Time-based rules: US-03 occupancy timeout and US-05 room schedules (M3)."""
from __future__ import annotations

from datetime import datetime, time as wall_time
from zoneinfo import ZoneInfo

from automation.engine import Decision, PRIORITY_SCHEDULE, PRIORITY_SENSOR, Rule

OCCUPANCY_TIMEOUT_SECONDS = 300


class OccupancyTimeoutRule(Rule):
    """US-03 / AC-03: switch a room's light off after 300 s of continuous emptiness.

    The timer starts at the first ``occupied=false`` reading and clears on any
    ``occupied=true`` reading. It fires once per empty period, on the engine
    tick at or after the timeout (299 s: still on; 300 s: off).
    """

    rule_id = "US-03"

    def __init__(self, lights_by_room, timeout=OCCUPANCY_TIMEOUT_SECONDS):
        self.lights_by_room = dict(lights_by_room)
        self.timeout = timeout
        self.empty_since: dict[str, float] = {}
        self._fired: set[str] = set()

    def on_reading(self, reading, engine):
        if reading.metric != "occupancy" or reading.room not in self.lights_by_room:
            return []
        if reading.value is True:
            self.empty_since.pop(reading.room, None)
            self._fired.discard(reading.room)
        elif reading.room not in self.empty_since:
            self.empty_since[reading.room] = reading.at
        return self.on_tick(reading.at, engine)

    def on_tick(self, now, engine):
        decisions = []
        for room, since in self.empty_since.items():
            if room not in self._fired and now - since >= self.timeout:
                self._fired.add(room)
                decisions.append(Decision(self.lights_by_room[room], False, self.rule_id,
                                          f"{room} empty for {int(now - since)} s (timeout {self.timeout} s)",
                                          PRIORITY_SENSOR))
        return decisions

    def timers(self, now):
        return {room: {"empty_since": since, "elapsed_seconds": round(now - since, 1),
                       "remaining_seconds": max(0.0, round(self.timeout - (now - since), 1)),
                       "fired": room in self._fired}
                for room, since in self.empty_since.items()}


class ScheduleRule(Rule):
    """US-05 / AC-05: apply opening/closing states when a boundary is crossed.

    Clock: the automation ScenarioClock (Unix time + offset), evaluated in the
    configured timezone (Asia/Bangkok). A boundary fires when local time moves
    from before it to at-or-after it between two evaluations, so 17:59 -> 18:00
    fires the closing state exactly once. Schedule decisions have priority 20:
    they beat sensor rules (10) and lose to a recent manual command (30).
    """

    rule_id = "US-05"

    def __init__(self, schedules, tz="Asia/Bangkok"):
        self.tz = ZoneInfo(tz)
        self.schedules = {room: dict(open=wall_time.fromisoformat(s["open"]),
                                     close=wall_time.fromisoformat(s["close"]),
                                     on_open=dict(s["on_open"]), on_close=dict(s["on_close"]))
                          for room, s in schedules.items()}
        self._last: datetime | None = None
        self.last_decisions: list[dict] = []

    def _local(self, now):
        return datetime.fromtimestamp(now, self.tz)

    def phase(self, room, now):
        s, t = self.schedules[room], self._local(now).time()
        return "open" if s["open"] <= t < s["close"] else "closed"

    def on_tick(self, now, engine):
        current = self._local(now)
        previous, self._last = self._last, current
        if previous is None or current <= previous:
            return []
        decisions = []
        for room, s in self.schedules.items():
            for boundary, states in (("close", s["on_close"]), ("open", s["on_open"])):
                if self._crossed(previous, current, s[boundary]):
                    label = "closing" if boundary == "close" else "opening"
                    for device_id, value in states.items():
                        decisions.append(Decision(device_id, value, self.rule_id,
                                                  f"{room} {label} at {s[boundary].strftime('%H:%M')} {self.tz.key}",
                                                  PRIORITY_SCHEDULE))
                    self.last_decisions.append(dict(room=room, boundary=label, at=current.isoformat(),
                                                    states=dict(states)))
                    del self.last_decisions[:-20]
        return decisions

    @staticmethod
    def _crossed(previous, current, boundary):
        day = previous.date()
        while day <= current.date():
            instant = datetime.combine(day, boundary, tzinfo=previous.tzinfo)
            if previous < instant <= current:
                return True
            day = day.fromordinal(day.toordinal() + 1)
        return False
