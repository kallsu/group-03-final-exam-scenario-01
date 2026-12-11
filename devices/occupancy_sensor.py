from devices.sensor import Sensor


class OccupancySensor(Sensor):
    """Boolean room occupancy: true while someone is present (US-03)."""

    metric = "occupancy"
    interval_seconds = 5
