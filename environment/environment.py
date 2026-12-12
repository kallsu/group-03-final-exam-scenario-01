"""Calculate sensor readings from room layout, actuator state, and time.

The fixed room layout loads at startup independently of registration. Sensors
ask this service for readings. A reading changes only after enough time
has passed for one or more simulation "ticks"; no background timer is needed.
"""

from __future__ import annotations

import time
from threading import Lock

from configurations.device_registry import DEVICE_REGISTRY, LOAD_WATTS
from configurations.room_layout import ROOM_LAYOUT, DEVICE_ROOMS


# Starting value per metric. Humidity (US-02) starts at 60 %.
# Occupancy (US-03) starts occupied; scenarios inject departures.
SENSOR_DEFAULTS = {"temperature": 30.0, "pm25": 30, "humidity": 60.0, "occupancy": True}
# Metrics whose readings drift over time with actuator state.
DRIFTING_METRICS = ("temperature", "pm25", "humidity")


class Environment:
    """Keep the current readings and a runtime copy of the room layout.

    ``clock`` normally measures elapsed seconds. Tests can supply a fake
    clock to check a 30-second tick without waiting 30 real seconds.
    """

    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock

        # The HTTP server handles requests on several threads. A lock keeps a
        # read from seeing a partly completed room or actuator update.
        self._lock = Lock()

        # A room lists its devices; the reverse lookup finds a device's room.
        self._rooms = dict(ROOM_LAYOUT)
        self._device_room = dict(DEVICE_ROOMS)

        # Delivery workers add only applied actuator states. An absent entry
        # means unknown; Environment never applies requested commands.
        self._states: dict[str, bool] = {}

        # Starting values leave room for cooling. PM2.5 stays an integer, and
        # the two alarm sensors have no simulated smoke or gas-leak event.
        self._defaults = {
            device_id: SENSOR_DEFAULTS.get(spec.metric, False)
            for device_id, spec in DEVICE_REGISTRY.items() if spec.kind == "sensor"
        }

        # Keep the starting value separate so a switched-off actuator can
        # gradually restore a reading instead of resetting it immediately.
        self._values = dict(self._defaults)

        # US-04: a power meter reports the sum of the switched-on loads in its
        # room, unless a scenario injected a reading; any actuator change in
        # that room ends the injected reading and returns to the computed sum.
        self._power_override: set[str] = set()

        # Each sensor has its own time for the last completed tick.
        self._updated = {device_id: self._clock() for device_id in self._values}

    def set_disposition(self, rooms: object) -> None:
        """Accept an idempotent copy of the complete fixed room mapping.

        A device must appear in exactly one room. Rejecting incomplete or
        duplicate mappings prevents a command affecting the wrong sensor.
        """

        if not isinstance(rooms, dict) or not rooms:
            raise ValueError("Expected a nonempty rooms object")

        device_room: dict[str, str] = {}
        clean_rooms: dict[str, tuple[str, ...]] = {}

        for room, devices in rooms.items():
            if not isinstance(room, str) or not room or not isinstance(devices, list) or not devices:
                raise ValueError("Each room needs a name and a nonempty device list")

            for device_id in devices:
                if not isinstance(device_id, str) or device_id not in DEVICE_REGISTRY or device_id in device_room:
                    raise ValueError(f"Unknown or duplicate device: {device_id}")

                device_room[device_id] = room

            # A tuple is an ordered sequence that this code will not modify.
            clean_rooms[room] = tuple(devices)

        if set(device_room) != set(DEVICE_REGISTRY):
            raise ValueError("Disposition must include every supported device exactly once")

        with self._lock:
            # Accept the same mapping again, but never move devices between
            # rooms while readings and actuator states are already in use.
            if self._rooms and self._rooms != clean_rooms:
                raise ValueError("Disposition cannot change while Environment is running")

            self._rooms = clean_rooms
            self._device_room = device_room

    def _profile(self, room: str, metric: str) -> tuple[int, float, float] | None:
        """Choose (seconds per tick, change per tick, final limit).

        A negative change lowers a reading. If no actuator state is known for
        this room, return None and leave the sensor at its current value.
        """

        devices = self._rooms[room]
        if metric == "humidity":
            return self._humidity_profile(devices)
        ac = [device for device in devices if device.startswith("ac")]
        fans = [device for device in devices if device.startswith("f")]
        default = 30.0 if metric == "temperature" else 30

        if ac:
            # One powered-on AC cools the sensors in its own room. A reported
            # off state lets those readings move back toward their defaults.
            if any(self._states.get(device) is True for device in ac):
                return (30, -0.3, 20.0) if metric == "temperature" else (60, -2, 0)

            if any(device in self._states for device in ac):
                return (30, 0.3, default) if metric == "temperature" else (60, 2, default)

        if fans:
            # The kitchen has two fans. It follows the on profile while at
            # least one is on. With no known on fan, a reported off state
            # selects the recovery profile.
            if any(self._states.get(device) is True for device in fans):
                return (120, -0.3, 25.0) if metric == "temperature" else (120, 2, 40)

            if any(device in self._states for device in fans):
                return (60, 0.3, default) if metric == "temperature" else (60, -2, default)

        # A room without an actuator has a steady temperature and PM2.5 value.
        return None

    def _humidity_profile(self, devices) -> tuple[int, float, float] | None:
        """US-02: a running fan lowers humidity 2 % per 30 s to 45 %; when the
        fan is reported off, humidity drifts back towards 60 %."""
        fans = [device for device in devices if device.startswith("f")]
        if any(self._states.get(device) is True for device in fans):
            return (30, -2.0, 45.0)
        if any(device in self._states for device in fans):
            return (30, 1.0, SENSOR_DEFAULTS["humidity"])
        return None

    def set_scenario_value(self, device_id: str, value: object) -> None:
        """Inject a synthetic reading for a scenario case (e.g. Room A at 31 °C).

        The value then evolves from here under the normal room physics, so a
        test can observe the actuator response. Types follow the S01 contract.
        """
        spec = DEVICE_REGISTRY.get(device_id) if type(device_id) is str else None
        if spec is None or spec.kind != "sensor":
            raise ValueError("Unknown sensor")
        if spec.metric in ("smoke", "leak", "occupancy"):
            if type(value) is not bool:
                raise ValueError("Expected a JSON boolean")
        elif type(value) not in (int, float) or isinstance(value, bool):
            raise ValueError("Expected a number")
        with self._lock:
            self._values[device_id] = value
            self._updated[device_id] = self._clock()
            if spec.metric == "power":
                self._power_override.add(device_id)

    def _advance(self, device_id: str, now: float) -> None:
        """Apply all completed ticks since this sensor was last advanced.

        This method is called while the lock is held. It changes stored values
        only when a reading or actuator update needs the current result.
        """

        metric = DEVICE_REGISTRY[device_id].metric

        # Smoke and gas-leak readings are fixed booleans in this example.
        if metric not in DRIFTING_METRICS:
            return

        profile = self._profile(self._device_room[device_id], metric)

        if profile is None:
            self._updated[device_id] = now
            return

        interval, step, target = profile

        # // counts complete intervals only: at 29 seconds a 30-second tick
        # has not happened; at 65 seconds, two ticks have happened.
        ticks = int(max(0, now - self._updated[device_id]) // interval)

        if not ticks:
            return

        value = self._values[device_id]

        # The limit prevents an AC cooling below 20 C or a fan cooling below
        # 25 C. It also prevents recovery from passing the starting value.
        # A reading already past the limit (e.g. an injected scenario value)
        # stays where it is instead of jumping to the limit.
        if step < 0:
            value = value if value <= target else max(target, value + ticks * step)
        else:
            value = value if value >= target else min(target, value + ticks * step)

        # Temperature keeps one decimal place; PM2.5 keeps whole numbers.
        self._values[device_id] = int(value) if metric == "pm25" else round(value, 1)

        # Keep any unfinished fraction of a tick for the next request.
        self._updated[device_id] += ticks * interval

    def set_actuator_state(self, device_id: str, value: object) -> None:
        """Record applied state received from an actuator delivery worker.

        Advance its room using the *old* state first. Otherwise elapsed time
        before a switch would incorrectly count toward the new behaviour.
        """

        if type(device_id) is not str or device_id not in DEVICE_REGISTRY or DEVICE_REGISTRY[device_id].kind != "actuator":
            raise ValueError("Unknown actuator")

        # Python treats bool as a kind of int, so an exact type check rejects
        # the JSON number 1 when the API requires JSON true or false.
        if type(value) is not bool:
            raise ValueError("Actuator state must be a JSON boolean")

        with self._lock:
            if device_id not in self._device_room:
                raise ValueError("Disposition has not been set")

            # MQTT can deliver repeated statuses. Repeating the same value
            # must not restart the time interval for a pending tick.
            if self._states.get(device_id) is value:
                return

            now = self._clock()
            room = self._device_room[device_id]
            previous = {}
            for sensor_id in self._rooms[room]:
                if DEVICE_REGISTRY[sensor_id].kind == "sensor":
                    previous[sensor_id] = self._profile(room, DEVICE_REGISTRY[sensor_id].metric)
                    self._advance(sensor_id, now)

            self._states[device_id] = value
            self._power_override.difference_update(self._rooms[room])
            for sensor_id, profile in previous.items():
                if profile != self._profile(room, DEVICE_REGISTRY[sensor_id].metric):
                    self._updated[sensor_id] = now

    def get_telemetry_value(self, device_id: str) -> float | int | bool:
        """Return one sensor's latest calculated value for the HTTP route."""

        with self._lock:
            if device_id not in self._values:
                raise ValueError("Unknown sensor")

            if device_id not in self._device_room:
                raise ValueError("Disposition has not been set")

            if DEVICE_REGISTRY[device_id].metric == "power" and device_id not in self._power_override:
                return self._room_power(self._device_room[device_id])

            self._advance(device_id, self._clock())
            return self._values[device_id]

    def _room_power(self, room: str) -> int:
        """Sum of the rated draw of every load reported ON in the room (W)."""
        return sum(LOAD_WATTS.get(device, 0) for device in self._rooms[room] if self._states.get(device) is True)
