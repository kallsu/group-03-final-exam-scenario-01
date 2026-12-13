"""US-03 occupancy timeout and US-05 schedules with a simulated clock (M3).

Fixture cases S01-OCC and S01-SCHEDULE from fixtures/scenario-cases.yml.
"""
from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend-api"))

from fastapi.testclient import TestClient
from app.application import Application
from automation.clock import ScenarioClock
from automation.config import SCHEDULES
from automation.engine import AutomationEngine, MANUAL_OVERRIDE_SECONDS
from automation.main import snapshot
from automation.recorder import entry_json
from automation.time_rules import OccupancyTimeoutRule, ScheduleRule

BANGKOK = ZoneInfo("Asia/Bangkok")


class Commander:
    def __init__(self):
        self.engine, self.sent = None, []

    def send(self, decision):
        self.sent.append(decision)
        self.engine.status(decision.device_id, decision.value)  # simulated feedback
        return True


class Sink:
    def __init__(self):
        self.entries = []

    def record(self, entry):
        self.entries.append(entry)


class TimeRuleTests(unittest.TestCase):
    def setUp(self):
        self.real = datetime(2026, 12, 15, 9, 0, tzinfo=BANGKOK).timestamp()
        self.clock = ScenarioClock(source=lambda: self.real)
        self.commander, self.sink = Commander(), Sink()
        self.occupancy = OccupancyTimeoutRule({"bedroom_1": "l1", "bedroom_2": "l2"})
        self.schedule = ScheduleRule(SCHEDULES)
        self.engine = AutomationEngine([self.occupancy, self.schedule], self.commander,
                                       clock=self.clock, sink=self.sink)
        self.commander.engine = self.engine

    def test_ac03_light_on_at_299_s_off_at_300_s_with_reduced_runtime(self):
        # Given a room's light is on and its occupancy timer is clear
        self.engine.status("l1", True)
        self.engine.reading("o1", "occupancy", True)
        self.engine.tick()
        # When the room stays empty
        self.engine.reading("o1", "occupancy", False)
        self.clock.advance(299)
        self.engine.reading("o1", "occupancy", False)   # repeated readings keep the timer
        self.engine.tick()
        self.assertIs(self.engine.observed["l1"], True)
        self.assertEqual(self.occupancy.timers(self.clock.now())["bedroom_1"]["remaining_seconds"], 1.0)
        # Then the light turns off at the timeout
        self.clock.advance(1)
        self.engine.tick()
        self.assertIs(self.engine.observed["l1"], False)
        self.assertEqual([(d.device_id, d.value, d.rule_id) for d in self.commander.sent], [("l1", False, "US-03")])
        # And runtime stops growing (reduced on-time)
        self.clock.advance(600)
        self.assertEqual(self.engine.runtime()["l1"], 300.0)

    def test_ac03_occupancy_clears_the_timer(self):
        self.engine.status("l1", True)
        self.engine.reading("o1", "occupancy", False)
        self.clock.advance(200)
        self.engine.reading("o1", "occupancy", True)
        self.clock.advance(200)
        self.engine.tick()
        self.assertEqual(self.commander.sent, [])
        self.assertNotIn("bedroom_1", self.occupancy.timers(self.clock.now()))

    def test_ac05_closing_boundary_switches_light_and_is_persisted(self):
        # Given room rules and a schedule are active, light on at 17:59
        self.clock.set_local("2026-12-15T17:59:00")
        self.engine.status("l1", True)
        self.engine.tick()
        self.assertEqual(self.schedule.phase("bedroom_1", self.clock.now()), "open")
        # When the 18:00 closing boundary is crossed
        self.clock.advance(60)
        self.engine.tick()
        # Then the light is off and the decision is recorded with a UTC timestamp
        self.assertIs(self.engine.observed["l1"], False)
        self.assertEqual(self.schedule.phase("bedroom_1", self.clock.now()), "closed")
        rows = [entry_json(e) for e in self.sink.entries if e.decision.rule_id == "US-05"]
        self.assertEqual({(r["device_id"], r["value"]) for r in rows}, {("l1", False), ("l2", False)})
        self.assertTrue(all(r["decided_at"].endswith("+00:00") for r in rows))
        self.assertIn("closing at 18:00 Asia/Bangkok", rows[0]["reason"])
        # Fires once only
        self.clock.advance(60)
        self.engine.tick()
        self.assertEqual(len([e for e in self.sink.entries if e.decision.rule_id == "US-05"]), 2)

    def test_ac05_schedule_beats_occupancy_and_loses_to_manual(self):
        self.clock.set_local("2026-12-15T07:59:30")
        self.engine.tick()
        self.engine.manual("l2", False)  # operator switched Room B off just now
        self.clock.advance(60)            # 08:00:30 opening
        self.engine.tick()
        outcomes = {e.decision.device_id: e.outcome for e in self.sink.entries if e.decision.rule_id == "US-05"}
        self.assertEqual(outcomes, {"l1": "sent", "l2": "overridden"})
        self.assertLess(60, MANUAL_OVERRIDE_SECONDS)

    def test_snapshot_reports_clock_timers_and_runtime(self):
        self.clock.set_local("2026-12-15T17:59:00")
        self.engine.status("l1", True)
        self.engine.reading("o1", "occupancy", False)
        state = snapshot(self.engine, self.clock)
        self.assertEqual(state["clock"]["timezone"], "Asia/Bangkok")
        self.assertTrue(state["clock"]["local"].startswith("2026-12-15T17:59:00"))
        self.assertEqual(state["rooms"]["bedroom_1"]["label"], "room-a")
        self.assertEqual(state["rooms"]["bedroom_1"]["schedule"], "open")
        self.assertEqual(state["rooms"]["bedroom_1"]["occupancy_timer"]["remaining_seconds"], 300.0)

    def test_clock_rejects_moving_backwards(self):
        with self.assertRaises(ValueError):
            self.clock.advance(-1)


class AutomationApiTests(unittest.TestCase):
    def setUp(self):
        self.repository = Mock()
        self.repository.insert_many.side_effect = len
        self.repository.recent.return_value = []
        self.client = TestClient(Application(repository=Mock(), registration_service=Mock(),
                                             actuator_service=Mock(), automation_repository=self.repository).app,
                                 headers={"Authorization": "Bearer demo-automation-token"})

    def decision(self, **changes):
        row = dict(decided_at="2026-12-15T11:00:00+00:00", rule_id="US-05", device_id="l1",
                   room="bedroom_1", value=False, outcome="sent", reason="bedroom_1 closing at 18:00 Asia/Bangkok")
        row.update(changes)
        return row

    def test_records_valid_decisions(self):
        response = self.client.post("/api/v1/automation/decisions", json={"decisions": [self.decision()]})
        self.assertEqual(response.status_code, 201)
        saved = self.repository.insert_many.call_args.args[0][0]
        self.assertEqual(saved["decided_at"], datetime(2026, 12, 15, 11, tzinfo=timezone.utc))

    def test_rejects_unknown_device_naive_time_and_string_values(self):
        for bad in (self.decision(device_id="t1"), self.decision(decided_at="2026-12-15T11:00:00"),
                    self.decision(value="false"), self.decision(outcome="maybe")):
            response = self.client.post("/api/v1/automation/decisions", json={"decisions": [bad]})
            self.assertEqual(response.status_code, 400, bad)
        self.repository.insert_many.assert_not_called()

    def test_state_round_trip(self):
        self.assertEqual(self.client.get("/api/v1/automation/state").json(), {"state": None})
        self.client.put("/api/v1/automation/state", json={"clock": {"timezone": "Asia/Bangkok"}})
        self.assertEqual(self.client.get("/api/v1/automation/state").json()["state"]["clock"]["timezone"], "Asia/Bangkok")


if __name__ == "__main__":
    unittest.main()
