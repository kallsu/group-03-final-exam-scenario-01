
"""US-08 / S01-COST (M5): replay one occupancy timeline with and without automation.

Both runs use the same room (Room A), the same 100 W light (LOAD_WATTS["l1"]),
the same 60-minute window, the same minute boundaries and the same occupancy
sequence (occupied 0-35 min, empty 35-60 min). The prototype run feeds the
real AutomationEngine + OccupancyTimeoutRule with a simulated clock stepping
one second at a time; the baseline run has no automation, so the light stays
on. Prints a JSON summary used for evidence/cost-benefit.yml.

    python tools/s01_cost_compare.py [--empty-from-minute 35] [--duration-minutes 60]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from automation.engine import AutomationEngine  # noqa: E402
from automation.time_rules import OccupancyTimeoutRule  # noqa: E402
from configurations.device_registry import LOAD_WATTS  # noqa: E402


class _Feedback:
    def __init__(self):
        self.engine = None

    def send(self, decision):
        self.engine.status(decision.device_id, decision.value)
        return True


def replay(duration_minutes=60, empty_from_minute=35, automated=True, sample_seconds=5):
    now = [0.0]
    feedback = _Feedback()
    rules = [OccupancyTimeoutRule({"bedroom_1": "l1"})] if automated else []
    engine = AutomationEngine(rules, feedback, clock=lambda: now[0])
    feedback.engine = engine
    engine.status("l1", True)
    off_at = None
    for second in range(duration_minutes * 60 + 1):
        now[0] = float(second)
        if second % sample_seconds == 0:
            engine.reading("o1", "occupancy", second < empty_from_minute * 60)
        engine.tick()
        if off_at is None and engine.observed.get("l1") is False:
            off_at = second
    on_seconds = engine.runtime().get("l1", 0.0)
    return dict(on_minutes=round(on_seconds / 60, 2), off_at_minute=None if off_at is None else round(off_at / 60, 2),
                energy_wh=round(on_seconds / 3600 * LOAD_WATTS["l1"], 2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration-minutes", type=int, default=60)
    parser.add_argument("--empty-from-minute", type=int, default=35)
    args = parser.parse_args()
    baseline = replay(args.duration_minutes, args.empty_from_minute, automated=False)
    prototype = replay(args.duration_minutes, args.empty_from_minute, automated=True)
    print(json.dumps(dict(case="S01-COST", light_w=LOAD_WATTS["l1"], duration_minutes=args.duration_minutes,
                          empty_from_minute=args.empty_from_minute, baseline=baseline, prototype=prototype,
                          difference_minutes=round(baseline["on_minutes"] - prototype["on_minutes"], 2),
                          difference_wh=round(baseline["energy_wh"] - prototype["energy_wh"], 2)), indent=2))


if __name__ == "__main__":
    main()