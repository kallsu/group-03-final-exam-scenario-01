from devices.actuator import Actuator


class Light(Actuator):
    """Room lighting circuit: l1 in Room A, l2 in Room B (US-03, US-05)."""

    def __init__(self, id, **kwargs):
        if id not in ("l1", "l2"):
            raise ValueError("Unknown light device_id")
        super().__init__(id, **kwargs)
