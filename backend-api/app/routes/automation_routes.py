"""Automation decision log and live state for the dashboard (M3)."""
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Body, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from configurations.device_registry import ACTUATOR_IDS


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decided_at: datetime
    rule_id: str = Field(pattern=r"^US-0[1-9]$")
    device_id: str = Field(min_length=1, max_length=16)
    room: str | None = Field(default=None, max_length=32)
    value: StrictBool
    outcome: Literal["sent", "send_failed", "unchanged", "overridden"]
    reason: str = Field(min_length=1, max_length=240)


class DecisionBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decisions: list[DecisionIn] = Field(min_length=1, max_length=100)


class AutomationRoutes:
    def __init__(self, repository, access=None):
        self.repository, self.access = repository, access
        self.state = None
        self.router = APIRouter(prefix="/api/v1/automation")
        self.router.add_api_route("/decisions", self.record, methods=["POST"], status_code=201)
        self.router.add_api_route("/decisions", self.decisions, methods=["GET"])
        self.router.add_api_route("/state", self.put_state, methods=["PUT"])
        self.router.add_api_route("/state", self.get_state, methods=["GET"])

    def _automation_only(self, request):
        """US-06: only the automation service may write decisions or state."""
        if self.access is None:
            return None
        actor = self.access.resolve(request.headers.getlist("authorization"))
        if actor is None or actor.role != "automation":
            return JSONResponse(status_code=403, content={"error": {
                "code": "forbidden", "message": "Only the automation service may record automation data."}})
        return None

    def record(self, batch: DecisionBatch, request: Request):
        if (denied := self._automation_only(request)) is not None:
            return denied
        rows = [d.model_dump() for d in batch.decisions]
        for row in rows:
            if row["device_id"] not in ACTUATOR_IDS:
                raise ValueError("Unknown actuator in decision")
            if row["decided_at"].tzinfo is None:
                raise ValueError("decided_at needs a UTC offset")
        return {"recorded": self.repository.insert_many(rows)}

    def decisions(self, limit: int = Query(50, ge=1, le=500), rule_id: str | None = Query(None, pattern=r"^US-0[1-9]$")):
        return {"items": self.repository.recent(limit, rule_id)}

    def put_state(self, request: Request, state: dict = Body(...)):
        if (denied := self._automation_only(request)) is not None:
            return denied
        # Live, non-persistent snapshot (clock, timers, runtime); bounded size.
        if len(str(state)) > 20000:
            raise ValueError("State snapshot too large")
        self.state = state
        return {"result": "state_saved"}

    def get_state(self):
        return {"state": self.state}
