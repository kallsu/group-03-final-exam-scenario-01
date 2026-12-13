"""S01 shared contract (M1): new metrics through Gateway, ingestion and SQL."""
from pathlib import Path
import sys
import unittest
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ingestion"))

from configurations import device_registry as registry
from configurations.room_layout import DEVICE_ROOMS, SCENARIO_ROOMS
from event_transformer import BOOLEAN_METRICS, NUMERIC_METRICS, EventTransformer
from gateway.gateway import Gateway


def envelope(metric, value, unit=None, device="h2"):
    event = dict(type="telemetry", event_id=str(uuid4()), device_id=device, metric=metric,
                 value=value, timestamp=1_765_000_000)
    if unit is not None:
        event["unit"] = unit
    return event


class S01ContractTests(unittest.TestCase):
    def test_ingestion_metric_sets_match_registry(self):
        self.assertEqual(NUMERIC_METRICS, registry.NUMERIC_METRICS)
        self.assertEqual(BOOLEAN_METRICS, registry.BOOLEAN_METRICS)
        self.assertEqual(NUMERIC_METRICS | BOOLEAN_METRICS, set(registry.SENSOR_METRICS))

    def test_scenario_rooms_hold_the_story_devices(self):
        self.assertEqual(SCENARIO_ROOMS["room-a"], "bedroom_1")
        self.assertEqual(SCENARIO_ROOMS["room-b"], "bedroom_2")
        for device in ("t1", "ac1", "h1", "o1", "p1", "l1"):
            self.assertEqual(DEVICE_ROOMS[device], "bedroom_1", device)
        for device in ("t2", "ac2", "h2", "o2", "p2", "f3", "l2", "e2", "d2"):
            self.assertEqual(DEVICE_ROOMS[device], "bedroom_2", device)

    def test_transformer_accepts_new_metrics_in_typed_columns(self):
        transformer = EventTransformer()
        for raw, column, expected in (
                (envelope("humidity", 75, "%"), "numeric_value", 75),
                (envelope("power", 680.5, "W", "p2"), "numeric_value", 680.5),
                (envelope("occupancy", False, None, "o1"), "boolean_value", False)):
            transformer.validate(raw)
            event = transformer.transform(raw)
            self.assertEqual(getattr(event, column), expected)
            self.assertEqual(event.raw_event, raw)

    def test_transformer_rejects_wrong_value_types(self):
        transformer = EventTransformer()
        for raw in (envelope("humidity", "75", "%"), envelope("power", True, "W", "p2"),
                    envelope("occupancy", 0, None, "o1"), envelope("humidity", float("nan"), "%")):
            with self.assertRaises(ValueError):
                transformer.validate(raw)

    def test_gateway_requires_units_and_ranges(self):
        valid = Gateway._valid_sensor_message
        ok = lambda device, metric, value, unit=None: valid(device, metric, dict(
            sensor_id=device, value=value, timestamp=1, **({"unit": unit} if unit else {})))
        self.assertTrue(ok("h2", "humidity", 75, "%"))
        self.assertTrue(ok("p2", "power", 680, "W"))
        self.assertTrue(ok("o1", "occupancy", False))
        self.assertFalse(ok("h2", "humidity", 75))            # missing unit
        self.assertFalse(ok("h2", "humidity", 101, "%"))      # out of range
        self.assertFalse(ok("p2", "power", "680", "W"))       # string value
        self.assertFalse(ok("o1", "occupancy", 1))            # not Boolean
        self.assertFalse(ok("h1", "power", 10, "W"))          # wrong metric for device

    def test_sql_constraints_cover_every_metric(self):
        for path in ("database/init.sql", "database/s01.sql"):
            text = (ROOT / path).read_text(encoding="utf-8")
            for metric in registry.SENSOR_METRICS:
                self.assertIn(f"'{metric}'", text, f"{metric} missing from {path}")


if __name__ == "__main__":
    unittest.main()
