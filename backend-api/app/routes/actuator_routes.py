from fastapi import APIRouter, Body, Query, Request
from fastapi.responses import JSONResponse

from app.entities.actuator import ActuatorError
from configurations.device_registry import ACTUATOR_IDS


def _error(status, code, message):
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


class ActuatorRoutes:
    """Actuator status and commands. Commands require an operator or the
    automation service (US-06); every attempt is audited without credentials."""

    def __init__(self, service, access=None, audit=None, alerts=None):
        self.service, self.access, self.audit, self.alerts = service, access, audit, alerts
        self.router = APIRouter(prefix="/api/v1")
        self.router.add_api_route("/actuators", self.actuators, methods=["GET"])
        self.router.add_api_route("/actuators/{device_id}/commands", self.command, methods=["POST"], status_code=202)
        self.router.add_api_route("/command-audit", self.command_audit, methods=["GET"])
        self.router.add_api_route("/alerts", self.alert_view, methods=["GET"])

    def actuators(self):
        return self.service.actuators()

    def command(self, device_id: str, request: Request, payload: object = Body(...)):
        if self.access is None:
            return self.service.command(device_id, payload)
        actor = self.access.resolve(request.headers.getlist("authorization"))
        rule = request.headers.get("x-automation-rule")
        rule = rule if rule and len(rule) <= 8 and rule.startswith("US-") else None
        value = payload.get("value") if isinstance(payload, dict) and type(payload.get("value")) is bool else None
        base = dict(device_id=device_id if device_id in ACTUATOR_IDS else "invalid", command="set_power",
                    value=value, rule_id=rule if actor and actor.role == "automation" else None,
                    source="automation" if actor and actor.role == "automation" else "manual")
        if actor is None:
            self.audit.record(actor_role="anonymous", actor_id=None, outcome="unauthenticated", http_status=401,
                              detail="Missing or unrecognised bearer credential", **base)
            return _error(401, "unauthenticated", "Sign in with an operator credential to send commands.")
        if not actor.may_command:
            # Denied before the service runs: actuator state cannot change.
            self.audit.record(actor_role=actor.role, actor_id=actor.actor_id, outcome="denied", http_status=403,
                              detail="Role may not send remote commands", **base)
            return _error(403, "forbidden", "Your role may view equipment but not send commands.")
        try:
            result = self.service.command(device_id, payload)
        except ActuatorError as exc:
            self.audit.record(actor_role=actor.role, actor_id=actor.actor_id, outcome="failed",
                              http_status=exc.status, detail=exc.code, **base)
            raise
        self.audit.record(actor_role=actor.role, actor_id=actor.actor_id, outcome="allowed", http_status=202,
                          command_id=result["command_id"], detail="Command published; awaiting status", **base)
        return result

    def command_audit(self, request: Request, limit: int = Query(50, ge=1, le=500),
                      after_id: int = Query(0, ge=0), source: str | None = Query(None, pattern="^(manual|automation)$")):
        actor = self.access.resolve(request.headers.getlist("authorization")) if self.access else None
        if self.access is not None and actor is None:
            return _error(401, "unauthenticated", "A viewer, operator or automation credential is required.")
        return {"items": self.audit.recent(limit, after_id, source)}

    def alert_view(self, limit: int = Query(20, ge=1, le=200)):
        if self.alerts is None:
            return {"active": [], "events": []}
        return {"active": self.alerts.evaluate(), "events": self.audit.recent_alerts(limit)}
