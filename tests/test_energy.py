"""US-04 load shedding and US-08 comparable replay (M5).

Fixture cases S01-ENERGY and S01-COST from fixtures/scenario-cases.yml.
"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from automation.energy_rules import LoadSheddingRule, load_shedding_rule
from automation.engine import AutomationEngine, PRIORITY_SAFETY
from environment.environment import Environment
from tools.cost_compare import replay


class Feedback:
    def __init__(self, environment):
        self.environment, self.engine, self.sent = environment, None, []

    def send(self, decision):
        self.sent.append(decision)
        self.environment.set_actuator_state(decision.device_id, decision.value)
        self.engine.status(decision.device_id, decision.value)
        return True


class EnergyTests(unittest.TestCase):
    def setUp(self):
        self.environment = Environment(clock=lambda: 0)
        self.feedback = Feedback(self.environment)
        self.engine = AutomationEngine([load_shedding_rule()], self.feedback, clock=lambda: 0)
        self.feedback.engine = self.engine

    def test_ac04_sheds_only_the_discretionary_load_and_total_falls(self):
        # Given essential and discretionary loads are running
        for load in ("e2", "d2"):
            self.environment.set_actuator_state(load, True)
            self.engine.status(load, True)
        self.assertEqual(self.environment.get_telemetry_value("p2"), 450)
        # When the room's power draw exceeds 600 W
        self.environment.set_scenario_value("p2", 680)
        self.engine.reading("p2", "power", self.environment.get_telemetry_value("p2"))
        # Then only the mapped discretionary load switches off
        self.assertEqual([(d.device_id, d.value, d.rule_id, d.priority) for d in self.feedback.sent],
                         [("d2", False, "US-04", PRIORITY_SAFETY)])
        self.assertIs(self.engine.observed["e2"], True)
        # And the aggregate draw falls
        self.assertEqual(self.environment.get_telemetry_value("p2"), 250)

    def test_at_or_below_limit_does_nothing(self):
        self.engine.status("d2", True)
        self.engine.reading("p2", "power", 600)
        self.assertEqual(self.feedback.sent, [])

    def test_room_a_power_is_not_shed(self):
        self.engine.reading("p1", "power", 900)
        self.assertEqual(self.feedback.sent, [])

    def test_a_load_cannot_be_essential_and_discretionary(self):
        with self.assertRaises(ValueError):
            LoadSheddingRule({"bedroom_2": 600}, {"bedroom_2": ("e2",)}, {"bedroom_2": ("e2",)})

    def test_ac08_replay_gives_60_vs_40_minutes_on_the_same_timeline(self):
        baseline, prototype = replay(automated=False), replay(automated=True)
        self.assertEqual((baseline["on_minutes"], prototype["on_minutes"]), (60.0, 40.0))
        self.assertEqual(prototype["off_at_minute"], 40.0)
        self.assertEqual((baseline["energy_wh"], prototype["energy_wh"]), (100.0, 66.67))
        self.assertEqual(replay(automated=True), prototype)  # repeatable


if __name__ == "__main__":
    unittest.main()