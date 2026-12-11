"""US-04 power-limit load shedding."""
import unittest

from automation.energy_rules import load_shedding_rule
from automation.engine import AutomationEngine, PRIORITY_SAFETY


class FakeCommander:
    def __init__(self):
        self.sent = []

    def send(self, decision):
        self.sent.append(decision)
        return True


class EnergyRuleTests(unittest.TestCase):
    def setUp(self):
        self.commander = FakeCommander()
        self.engine = AutomationEngine([load_shedding_rule()], self.commander, clock=lambda: 0.0)

    def test_room_b_over_limit_sheds_only_discretionary_load(self):
        self.engine.status("e2", True)
        self.engine.status("d2", True)

        entries = self.engine.reading("p2", "power", 680.0)

        self.assertEqual(len(entries), 1)
        self.assertEqual(
            (entries[0].decision.device_id, entries[0].decision.value,
             entries[0].decision.rule_id, entries[0].decision.priority),
            ("d2", False, "US-04", PRIORITY_SAFETY),
        )
        self.assertTrue(self.engine.observed["e2"])

    def test_readings_at_or_below_limit_and_other_room_do_not_shed(self):
        self.engine.reading("p2", "power", 600.0)
        self.engine.reading("p2", "power", 550.0)
        self.engine.reading("p1", "power", 700.0)

        self.assertEqual(self.commander.sent, [])


if __name__ == "__main__":
    unittest.main()
