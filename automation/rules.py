"""Sensor-threshold rules for US-01 (cooling) and US-02 (ventilation) (M2)."""
from __future__ import annotations

from configurations.room_layout import ROOM_LAYOUT
from automation.engine import Decision, PRIORITY_SENSOR, Rule


class ThresholdRule(Rule):
    """Switch one actuator per room on above ``on_above`` and off below ``off_below``.

    The gap between the two thresholds (hysteresis) stops the actuator flapping
    when a reading hovers around the trigger. Rooms are independent: a reading
    only ever produces a decision for an actuator in the *same* room.
    """

    def __init__(self, rule_id, metric, actuators_by_room, on_above, off_below):
        if off_below >= on_above:
            raise ValueError("off_below must be lower than on_above")
        self.rule_id, self.metric = rule_id, metric
        self.actuators_by_room = dict(actuators_by_room)
        self.on_above, self.off_below = on_above, off_below

    def on_reading(self, reading, engine):
        if reading.metric != self.metric or reading.room not in self.actuators_by_room:
            return []
        actuator = self.actuators_by_room[reading.room]
        if actuator not in ROOM_LAYOUT[reading.room]:
            raise RuntimeError(f"{actuator} is not in {reading.room}")
        value = reading.value
        if value > self.on_above:
            return [Decision(actuator, True, self.rule_id,
                             f"{reading.device_id} {self.metric}={value} > {self.on_above}", PRIORITY_SENSOR)]
        if value < self.off_below:
            return [Decision(actuator, False, self.rule_id,
                             f"{reading.device_id} {self.metric}={value} < {self.off_below}", PRIORITY_SENSOR)]
        return []


def cooling_rule():
    """US-01 / AC-01: cool each room above 28 °C; stop below 26 °C."""
    return ThresholdRule("US-01", "temperature", {"bedroom_1": "ac1", "bedroom_2": "ac2"},
                         on_above=28.0, off_below=26.0)


def ventilation_rule():
    """US-02 / AC-02: ventilate Room B above 65 % humidity; stop below 55 %."""
    return ThresholdRule("US-02", "humidity", {"bedroom_2": "f3"}, on_above=65.0, off_below=55.0)
