from devices.sensor import Sensor


class PowerMeter(Sensor):
    """Room aggregate power draw in watts (US-04, US-08)."""

    metric = "power"
    interval_seconds = 5

    def get_message(self) -> dict:
        return {**super().get_message(), "unit": "W"}