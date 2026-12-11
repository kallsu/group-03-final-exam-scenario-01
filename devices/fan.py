from devices.actuator import Actuator


class Fan(Actuator):
    """A provisioned fan: f1/f2 in the kitchen, f3 for Room B ventilation (US-02)."""

    def __init__(self, id, **kwargs):
        if id not in ("f1", "f2", "f3"):
            raise ValueError("Unknown fan device_id")
        super().__init__(id, **kwargs)
