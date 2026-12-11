"""Rule-engine arbitration with a fake clock and fake commander (M2)."""
import unittest

from automation.engine import (AutomationEngine, Decision, PRIORITY_SCHEDULE, PRIORITY_SENSOR,
                               MANUAL_OVERRIDE_SECONDS, Rule)


class FakeCommander:
    def __init__(self):
        self.sent, self.ok = [], True

    def send(self, decision):
        self.sent.append(decision)
        return self.ok


class Fixed(Rule):
    def __init__(self, *decisions):
        self.decisions = decisions

    def on_reading(self, reading, engine):
        return list(self.decisions)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.commander = FakeCommander()

    def engine(self, *rules):
        return AutomationEngine(rules, self.commander, clock=lambda: self.now)

    def test_higher_priority_wins_for_the_same_device(self):
        engine = self.engine(Fixed(Decision("l1", True, "US-03", "a", PRIORITY_SENSOR),
                                   Decision("l1", False, "US-05", "b", PRIORITY_SCHEDULE)))
        engine.reading("t1", "temperature", 25.0)
        self.assertEqual([(d.device_id, d.value, d.rule_id) for d in self.commander.sent], [("l1", False, "US-05")])

    def test_skips_when_observed_state_already_matches(self):
        engine = self.engine(Fixed(Decision("ac1", True, "US-01", "hot")))
        engine.status("ac1", True)
        entries = engine.reading("t1", "temperature", 31.0)
        self.assertEqual(entries[0].outcome, "unchanged")
        self.assertEqual(self.commander.sent, [])

    def test_resends_only_after_the_resend_gap(self):
        engine = self.engine(Fixed(Decision("ac1", True, "US-01", "hot")))
        engine.reading("t1", "temperature", 31.0)
        self.now += 5
        engine.reading("t1", "temperature", 31.0)
        self.now += 10
        engine.reading("t1", "temperature", 31.0)
        self.assertEqual(len(self.commander.sent), 2)

    def test_manual_override_blocks_lower_priority_until_it_expires(self):
        engine = self.engine(Fixed(Decision("ac1", True, "US-01", "hot")))
        engine.manual("ac1", False)
        self.assertEqual(engine.reading("t1", "temperature", 31.0)[0].outcome, "overridden")
        self.now += MANUAL_OVERRIDE_SECONDS
        self.assertEqual(engine.reading("t1", "temperature", 31.0)[0].outcome, "sent")

    def test_failed_send_is_logged_and_retried(self):
        engine = self.engine(Fixed(Decision("ac1", True, "US-01", "hot")))
        self.commander.ok = False
        self.assertEqual(engine.reading("t1", "temperature", 31.0)[0].outcome, "send_failed")
        self.commander.ok = True
        self.assertEqual(engine.reading("t1", "temperature", 31.0)[0].outcome, "sent")

    def test_ignores_unknown_or_mismatched_sensors(self):
        engine = self.engine(Fixed(Decision("ac1", True, "US-01", "hot")))
        self.assertEqual(engine.reading("ac1", "temperature", 31.0), [])
        self.assertEqual(engine.reading("t1", "humidity", 31.0), [])


if __name__ == "__main__":
    unittest.main()
