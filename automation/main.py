"""Run the S01 automation service: Application MQTT in, backend commands out.

Subscribes to the Gateway's application output topic (telemetry and actuator
status), feeds readings to the AutomationEngine, evaluates time-based rules once
per second and publishes decisions and state to the backend. A small internal
HTTP endpoint (port 8082, not published) controls the simulated clock:
    GET  /state                          engine state (timers, runtime, clock)
    POST /clock {"set_local": "2026-12-15T17:59:00"} | {"advance_seconds": 60} | {"reset": true}
"""
from __future__ import annotations

from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import signal
from threading import Event, Thread

from configurations import logging_configuration  # noqa: F401
from configurations.constants import APPLICATION_OUT, PUBLIC_RUN_ID
from configurations.room_layout import ROOM_LABELS
from mqtt_connection import MqttConnection
from automation.clock import ScenarioClock
from automation.commander import HttpCommander
from automation.config import build_rules
from automation.engine import AutomationEngine
from automation.recorder import HttpRecorder, ManualCommandFeed
from automation.time_rules import OccupancyTimeoutRule, ScheduleRule

logger = logging.getLogger(__name__)


class AutomationService:
    def __init__(self, engine, connection_factory=MqttConnection):
        self.engine = engine
        client_id = f"{PUBLIC_RUN_ID}-automation" if PUBLIC_RUN_ID else "s01-automation"
        self.connection = connection_factory(client_id, self._on_connect, self._on_message,
                                             host=os.getenv("PUBLIC_MQTT_HOST", "public-broker"),
                                             port=int(os.getenv("PUBLIC_MQTT_PORT", "1883")))

    def _on_connect(self, client):
        client.subscribe(APPLICATION_OUT, qos=1)

    def _on_message(self, client, message):
        if message.topic != APPLICATION_OUT:
            return
        try:
            payload = json.loads(message.payload)
        except (ValueError, UnicodeDecodeError):
            return
        self.handle(payload)

    def handle(self, payload):
        if type(payload) is not dict:
            return
        kind = payload.get("type")
        try:
            if kind == "telemetry":
                self.engine.reading(payload["device_id"], payload["metric"], payload["value"])
            elif kind == "status":
                self.engine.status(payload["device_id"], payload["value"])
            elif kind == "status_snapshot" and type(payload.get("values")) is dict:
                for device_id, value in payload["values"].items():
                    self.engine.status(device_id, value)
        except (KeyError, TypeError, ValueError) as exc:
            logger.warning("Ignored application message: %s", type(exc).__name__)


def snapshot(engine, clock):
    """Dashboard view of time-based automation (US-03, US-05)."""
    now = clock.now()
    occupancy = next((r for r in engine.rules if isinstance(r, OccupancyTimeoutRule)), None)
    schedule = next((r for r in engine.rules if isinstance(r, ScheduleRule)), None)
    rooms = {}
    for room, label in ROOM_LABELS.items():
        rooms[room] = dict(label=label,
                           schedule=schedule.phase(room, now) if schedule and room in schedule.schedules else None,
                           occupancy_timer=(occupancy.timers(now).get(room) if occupancy else None))
    return dict(clock=dict(local=clock.local().isoformat(), timezone=clock.tz.key,
                           utc=datetime.fromtimestamp(now, timezone.utc).isoformat(),
                           offset_seconds=round(clock.offset, 1)),
                rooms=rooms, runtime_seconds=engine.runtime(),
                schedule_decisions=list(schedule.last_decisions) if schedule else [],
                rules=[r.rule_id for r in engine.rules])


def control_server(engine, clock, port):
    class Handler(BaseHTTPRequestHandler):
        def _json(self, status, body):
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path != "/state":
                return self._json(404, {"error": "Use GET /state"})
            self._json(200, snapshot(engine, clock))

        def do_POST(self):
            if self.path != "/clock":
                return self._json(404, {"error": "Use POST /clock"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length)) if 0 < length <= 1024 else None
                if not isinstance(body, dict) or len(body) != 1:
                    raise ValueError("Expected one of set_local, advance_seconds, reset")
                if "set_local" in body:
                    clock.set_local(str(body["set_local"]))
                elif "advance_seconds" in body:
                    clock.advance(float(body["advance_seconds"]))
                elif body.get("reset") is True:
                    clock.reset()
                else:
                    raise ValueError("Expected one of set_local, advance_seconds, reset")
            except (ValueError, TypeError, json.JSONDecodeError) as exc:
                return self._json(400, {"error": str(exc)})
            engine.tick()
            self._json(200, snapshot(engine, clock)["clock"])

        def log_message(self, format, *args):
            logger.debug("control %s", format % args)

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    return server


def main():
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    clock = ScenarioClock()
    recorder = HttpRecorder()
    engine = AutomationEngine(build_rules(), HttpCommander(), clock=clock, sink=recorder)
    service = AutomationService(engine)
    manual_feed = ManualCommandFeed(recorder, engine)
    server = control_server(engine, clock, int(os.getenv("CONTROL_PORT", "8082")))
    service.connection.start()
    logger.info("Automation started with rules: %s", ", ".join(r.rule_id for r in engine.rules))
    stop, ticks = Event(), 0
    try:
        while not stop.wait(1.0):
            engine.tick()
            recorder.flush()
            ticks += 1
            if ticks % 2 == 0:
                recorder.push_state(snapshot(engine, clock))
                manual_feed.poll()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        service.connection.stop()


if __name__ == "__main__":
    main()
