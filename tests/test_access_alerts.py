"""US-06 authorised remote control and US-07 alerts/recovery (M4).

Fixture cases S01-ACCESS and S01-ALERT from fixtures/scenario-cases.yml.
"""
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend-api"))

from fastapi.testclient import TestClient
from app.application import Application
from app.data.command_audit_repository import MemoryCommandAudit
from app.services.actuator_service import ActuatorService
from app.services.alert_service import AlertService, NO_STATUS_GRACE_SECONDS

OPERATOR = {"Authorization": "Bearer demo-operator-token"}
VIEWER = {"Authorization": "Bearer demo-viewer-token"}
AUTOMATION = {"Authorization": "Bearer demo-automation-token"}
ON = {"command": "set_power", "value": True}


class Transport:
    connected = True

    def __init__(self):
        self.published = []

    def start(self, status, reconnect):
        self.status, self.reconnect = status, reconnect

    def stop(self):
        pass

    def publish(self, payload, timeout):
        self.published.append(payload)
        return True


class Harness(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.registration = Mock()
        self.registration.registrations.side_effect = lambda: {"registrations": [
            {"device_id": "l1", "kind": "actuator", "activation": "active"}]}
        self.transport = Transport()
        self.service = ActuatorService(self.registration, self.transport, clock=lambda: self.now,
                                       utcnow=lambda: datetime(2026, 12, 15, tzinfo=timezone.utc))
        self.audit = MemoryCommandAudit()
        self.app = Application(repository=Mock(), registration_service=self.registration,
                               actuator_service=self.service, command_audit=self.audit)
        self.app.alert_service.clock = lambda: self.now
        self.client = TestClient(self.app.app)
        self.session = str(uuid4())
        self.sequence = 0

    def report(self, value, command_id=None):
        self.sequence += 1
        self.service.receive(dict(type="status", device_id="l1", value=value, sequence=self.sequence,
                                  report_id=str(uuid4()), session_id=self.session, command_id=command_id,
                                  environment_sync="synced"))


class AccessTests(Harness):
    def test_ac06_viewer_denied_without_change_then_operator_allowed(self):
        # Given Room A light is off
        self.report(False)
        # When the viewer sends the command: denied, recorded, state unchanged
        denied = self.client.post("/api/v1/actuators/l1/commands", json=ON, headers=VIEWER)
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.transport.published, [])
        self.assertIs(self.client.get("/api/v1/actuators").json()["actuators"][0]["observed"]["value"], False)
        # When the operator sends the same command: allowed and recorded
        allowed = self.client.post("/api/v1/actuators/l1/commands", json=ON, headers=OPERATOR)
        self.assertEqual(allowed.status_code, 202)
        self.assertEqual(self.transport.published[0]["device_id"], "l1")
        self.report(True, allowed.json()["command_id"])
        self.assertEqual(self.client.get("/api/v1/actuators").json()["actuators"][0]["command"]["state"], "observed")
        rows = self.client.get("/api/v1/command-audit", headers=VIEWER).json()["items"]
        self.assertEqual([(r["actor_role"], r["outcome"], r["http_status"]) for r in rows],
                         [("operator", "allowed", 202), ("viewer", "denied", 403)])

    def test_audit_and_logs_never_contain_credentials(self):
        with self.assertLogs(level=logging.DEBUG) as logs:
            logging.getLogger().debug("probe")
            self.client.post("/api/v1/actuators/l1/commands", json=ON, headers=VIEWER)
            self.client.post("/api/v1/actuators/l1/commands", json=ON, headers={"Authorization": "Bearer guessed"})
        text = json.dumps([dict(r) for r in self.audit.rows], default=str) + "\n".join(logs.output)
        for secret in ("demo-viewer-token", "guessed", "Bearer"):
            self.assertNotIn(secret, text)

    def test_missing_or_duplicate_credentials_are_unauthenticated(self):
        self.assertEqual(self.client.post("/api/v1/actuators/l1/commands", json=ON).status_code, 401)
        response = self.client.post("/api/v1/actuators/l1/commands", json=ON,
                                    headers=[("Authorization", "Bearer demo-operator-token")] * 2)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.transport.published, [])
        self.assertEqual(self.client.get("/api/v1/command-audit").status_code, 401)

    def test_automation_role_commands_with_rule_id_and_viewer_cannot_write_decisions(self):
        response = self.client.post("/api/v1/actuators/l1/commands", json=ON,
                                    headers={**AUTOMATION, "X-Automation-Rule": "US-05"})
        self.assertEqual(response.status_code, 202)
        row = self.audit.recent(1)[0]
        self.assertEqual((row["source"], row["rule_id"]), ("automation", "US-05"))
        self.assertEqual(self.client.put("/api/v1/automation/state", json={}, headers=OPERATOR).status_code, 403)


class AlertTests(Harness):
    def test_ac07_stale_device_raises_alert_keeps_command_unconfirmed_and_recovers(self):
        # Given a monitored actuator is online
        self.report(False)
        self.assertEqual(self.client.get("/api/v1/alerts").json()["active"], [])
        command = self.client.post("/api/v1/actuators/l1/commands", json=ON, headers=OPERATOR).json()
        # When it disconnects: no acknowledgement and status goes stale
        self.now += 20
        view = self.client.get("/api/v1/alerts").json()
        self.assertEqual({a["kind"] for a in view["active"]}, {"device_stale", "command_unconfirmed"})
        state = self.client.get("/api/v1/actuators").json()["actuators"][0]
        self.assertEqual((state["observed"]["state"], state["command"]["state"]), ("stale", "timed_out"))
        self.assertIs(state["observed"]["value"], False)  # no false success
        # Then on reconnection fresh status clears the stale alert
        self.report(True, command["command_id"])
        view = self.client.get("/api/v1/alerts").json()
        self.assertNotIn("device_stale", {a["kind"] for a in view["active"]})
        events = [(e["event"], e["kind"]) for e in view["events"]]
        self.assertIn(("recovered", "device_stale"), events)
        self.assertIn(("raised", "device_stale"), events)
        # A later confirmed command clears the unconfirmed alert
        later = self.client.post("/api/v1/actuators/l1/commands", json={"command": "set_power", "value": False},
                                 headers=OPERATOR).json()
        self.report(False, later["command_id"])
        self.assertEqual(self.client.get("/api/v1/alerts").json()["active"], [])

    def test_registered_actuator_without_status_alerts_after_grace(self):
        alerts = AlertService(self.service, self.audit, clock=lambda: self.now)
        self.assertEqual(alerts.evaluate(), [])
        self.now += NO_STATUS_GRACE_SECONDS
        self.assertEqual([a["kind"] for a in alerts.evaluate()], ["no_status"])


if __name__ == "__main__":
    unittest.main()


class ManualFeedTests(unittest.TestCase):
    def test_allowed_manual_commands_become_overrides_after_start(self):
        from automation.recorder import HttpRecorder, ManualCommandFeed
        batches = [[{"audit_id": 4, "outcome": "allowed", "device_id": "l1", "value": True}],
                   [{"audit_id": 6, "outcome": "allowed", "device_id": "l2", "value": False},
                    {"audit_id": 5, "outcome": "denied", "device_id": "l1", "value": False}]]

        class Response:
            def __init__(self, items):
                self.body = json.dumps({"items": items}).encode()

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, *args):
                return self.body

        engine = Mock()
        feed = ManualCommandFeed(HttpRecorder("http://backend", "t", opener=lambda req, timeout: Response(batches.pop(0))), engine)
        feed.poll()   # history before start: no override
        engine.manual.assert_not_called()
        feed.poll()
        engine.manual.assert_called_once_with("l2", False)
        self.assertEqual(feed.after_id, 6)
