from devices.sensor import Sensor


class HumiditySensor(Sensor):
    """Relative humidity in percent (US-02)."""

    metric = "humidity"
    interval_seconds = 10

    def get_message(self) -> dict:
        return {**super().get_message(), "unit": "%"}
