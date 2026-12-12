"""US-01 / US-02 (M2): rules plus Environment feedback with a fake clock.

Fixture cases S01-TEMP and S01-HUM from fixtures/scenario-cases.yml.
"""
import unittest

from automation.engine import AutomationEngine
from automation.rules import cooling_rule, ventilation_rule
from environment.environment import Environment


class LoopbackCommander:
    """Apply each command straight to the Environment, like actuator feedback."""

    def __init__(self, environment, engine_ref):
        self.environment, self.engine_ref, self.sent = environment, engine_ref, []

    def send(self, decision):
        self.sent.append(decision)
        self.environment.set_actuator_state(decision.device_id, decision.value)
        self.engine_ref[0].status(decision.device_id, decision.value)
        return True


class ClimateStoryTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.environment = Environment(clock=lambda: self.now)
        ref = []
        self.commander = LoopbackCommander(self.environment, ref)
        self.engine = AutomationEngine([cooling_rule(), ventilation_rule()], self.commander,
                                       clock=lambda: self.now)
        ref.append(self.engine)

    def observe(self, device_id, metric):
        value = self.environment.get_telemetry_value(device_id)
        self.engine.reading(device_id, metric, value)
        return value

    def test_ac01_room_a_cools_and_room_b_is_unaffected(self):
        # Given Room A and Room B have known temperatures and cooling is off
        self.environment.set_scenario_value("t1", 27.0)
        self.environment.set_scenario_value("t2", 27.0)
        for ac in ("ac1", "ac2"):
            self.environment.set_actuator_state(ac, False)
            self.engine.status(ac, False)
        self.observe("t2", "temperature")
        # When Room A reports 31 °C, above the 28 °C trigger
        self.environment.set_scenario_value("t1", 31.0)
        self.assertEqual(self.observe("t1", "temperature"), 31.0)
        # Then cooling starts in Room A only
        self.assertEqual([(d.device_id, d.value, d.rule_id) for d in self.commander.sent], [("ac1", True, "US-01")])
        # And later Room A readings fall
        self.now += 300
        later = self.observe("t1", "temperature")
        self.assertLess(later, 31.0)
        self.assertAlmostEqual(later, 28.0)
        # And Room B received no command; its AC is still off
        self.assertNotIn("ac2", {d.device_id for d in self.commander.sent})
        self.assertIs(self.engine.observed["ac2"], False)

    def test_ac01_hysteresis_stops_cooling_below_26(self):
        self.environment.set_scenario_value("t1", 31.0)
        self.observe("t1", "temperature")
        self.now += 30 * 20  # 20 ticks of -0.3 °C
        self.assertLess(self.observe("t1", "temperature"), 26.0)
        self.assertEqual(self.commander.sent[-1].device_id, "ac1")
        self.assertFalse(self.commander.sent[-1].value)

    def test_ac02_room_b_ventilation_lowers_humidity(self):
        # Given Room B ventilation is off at 60 %
        self.environment.set_actuator_state("f3", False)
        self.engine.status("f3", False)
        self.assertEqual(self.observe("h2", "humidity"), 60.0)
        self.assertEqual(self.commander.sent, [])
        # When Room B reports 75 %, above the 65 % trigger
        self.environment.set_scenario_value("h2", 75.0)
        self.assertEqual(self.observe("h2", "humidity"), 75.0)
        # Then ventilation starts in Room B
        self.assertEqual([(d.device_id, d.value, d.rule_id) for d in self.commander.sent], [("f3", True, "US-02")])
        # And later Room B humidity is lower; Room A humidity is untouched
        self.now += 150
        self.assertEqual(self.observe("h2", "humidity"), 65.0)
        self.assertEqual(self.environment.get_telemetry_value("h1"), 60.0)

    def test_injected_value_above_rest_does_not_snap_back(self):
        self.environment.set_actuator_state("f3", False)
        self.environment.set_scenario_value("h2", 75.0)
        self.now += 600
        self.assertEqual(self.environment.get_telemetry_value("h2"), 75.0)

    def test_scenario_hook_validates_types(self):
        with self.assertRaises(ValueError):
            self.environment.set_scenario_value("h2", "75")
        with self.assertRaises(ValueError):
            self.environment.set_scenario_value("ac1", True)


if __name__ == "__main__":
    unittest.main()
