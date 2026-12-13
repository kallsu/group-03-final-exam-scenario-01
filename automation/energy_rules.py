
"""US-04 (M5): power limit and load shedding."""
from __future__ import annotations

from automation.engine import Decision, PRIORITY_SAFETY, Rule


class LoadSheddingRule(Rule):
    """When a room's measured draw exceeds its limit, switch off the mapped
    discretionary loads only. Essential loads are never in the shed list, so
    they keep running. Shedding is a protective action (priority 40), so it is
    not undone by schedules or a recent manual command.
    """

    rule_id = "US-04"

    def __init__(self, limits_w, discretionary, essential):
        self.limits_w = dict(limits_w)
        self.discretionary = {room: tuple(ids) for room, ids in discretionary.items()}
        self.essential = {room: tuple(ids) for room, ids in essential.items()}
        overlap = {d for ids in self.discretionary.values() for d in ids} & \
                  {e for ids in self.essential.values() for e in ids}
        if overlap:
            raise ValueError(f"Loads cannot be both essential and discretionary: {sorted(overlap)}")

    def on_reading(self, reading, engine):
        if reading.metric != "power" or reading.room not in self.limits_w:
            return []
        limit = self.limits_w[reading.room]
        if reading.value <= limit:
            return []
        return [Decision(device_id, False, self.rule_id,
                         f"{reading.device_id} power={reading.value} W > {limit} W; shedding discretionary load",
                         PRIORITY_SAFETY)
                for device_id in self.discretionary.get(reading.room, ())]


def load_shedding_rule():
    return LoadSheddingRule(limits_w={"bedroom_2": 600}, discretionary={"bedroom_2": ("d2",)},
                            essential={"bedroom_2": ("e2",)})