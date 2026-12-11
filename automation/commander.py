"""Send automation Decisions through the backend command API (M2)."""
from __future__ import annotations

import json
import logging
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)


class HttpCommander:
    """POST /api/v1/actuators/{id}/commands with the rule ID as metadata.

    The backend, not this client, decides whether the automation identity
    may command equipment (US-06). The token is a synthetic demo credential
    read from the environment; it is never logged.
    """

    def __init__(self, base_url=None, token=None, opener=urlopen):
        self.base_url = (base_url or os.getenv("BACKEND_API_URL", "http://backend:8000")).rstrip("/")
        self.token = token if token is not None else os.getenv("AUTOMATION_TOKEN", "")
        self.opener = opener

    def send(self, decision) -> bool:
        body = json.dumps({"command": "set_power", "value": decision.value}).encode("utf-8")
        headers = {"Content-Type": "application/json", "X-Automation-Rule": decision.rule_id}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        request = Request(f"{self.base_url}/api/v1/actuators/{decision.device_id}/commands",
                          data=body, headers=headers, method="POST")
        try:
            with self.opener(request, timeout=3) as response:
                return 200 <= response.status < 300
        except HTTPError as exc:
            logger.warning("Command %s for %s refused: HTTP %s", decision.rule_id, decision.device_id, exc.code)
        except (URLError, OSError) as exc:
            logger.warning("Command %s for %s failed: %s", decision.rule_id, decision.device_id, type(exc).__name__)
        return False
