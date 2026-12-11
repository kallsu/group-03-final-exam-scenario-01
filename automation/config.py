"""Active S01 rules. Each story owner adds their rule here."""
from automation.rules import cooling_rule, ventilation_rule
from automation.time_rules import OccupancyTimeoutRule, ScheduleRule
from automation.energy_rules import load_shedding_rule

# US-05: opening and closing schedule per room (local time, Asia/Bangkok).
SCHEDULES = {
    "bedroom_1": {"open": "08:00", "close": "18:00", "on_open": {"l1": True}, "on_close": {"l1": False}},
    "bedroom_2": {"open": "08:00", "close": "18:00", "on_open": {"l2": True}, "on_close": {"l2": False}},
}


def build_rules():
    return [cooling_rule(), ventilation_rule(),
            OccupancyTimeoutRule({"bedroom_1": "l1", "bedroom_2": "l2"}),
            ScheduleRule(SCHEDULES), load_shedding_rule()]
