from devices.actuator import Actuator


class Load(Actuator):
    """Switchable plug load in Room B: e2 essential (250 W), d2 discretionary (200 W) (US-04)."""

    def __init__(self, id, **kwargs):
        if id not in ("e2", "d2"):
            raise ValueError("Unknown load device_id")
        super().__init__(id, **kwargs)