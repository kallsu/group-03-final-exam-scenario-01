"""US-06 (M4): role-based permission for remote actuator commands.

Roles come from bearer tokens. The tokens below are PUBLIC SYNTHETIC DEMO
credentials (like the Lesson 11 personal-access demo actors): only their SHA-256
digests are kept, and raw tokens are never stored or logged. A deployment would
replace this table with real identity; COMMAND_TOKEN_DIGESTS can override it as
"digest:role:actor,..." without changing code.

    demo-operator-token    -> operator   (may command)
    demo-viewer-token      -> viewer     (read only; commands denied)
    demo-automation-token  -> automation (may command and record decisions)
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import os

COMMAND_ROLES = frozenset(("operator", "automation"))

_DEFAULT = {
    sha256(b"demo-operator-token").hexdigest(): ("operator", "operator-1"),
    sha256(b"demo-viewer-token").hexdigest(): ("viewer", "viewer-1"),
    sha256(b"demo-automation-token").hexdigest(): ("automation", "automation-service"),
}


@dataclass(frozen=True)
class Actor:
    role: str
    actor_id: str

    @property
    def may_command(self) -> bool:
        return self.role in COMMAND_ROLES


def _table():
    configured = os.getenv("COMMAND_TOKEN_DIGESTS", "").strip()
    if not configured:
        return dict(_DEFAULT)
    table = {}
    for item in configured.split(","):
        digest, role, actor = item.strip().split(":")
        table[digest] = (role, actor)
    return table


class CommandAccess:
    def __init__(self, table=None):
        self._table = table if table is not None else _table()

    def resolve(self, authorization_headers) -> Actor | None:
        # Duplicate headers or malformed values never select an actor.
        if len(authorization_headers) != 1:
            return None
        parts = authorization_headers[0].split()
        if len(parts) != 2 or parts[0].lower() != "bearer" or not 0 < len(parts[1]) <= 256:
            return None
        entry = self._table.get(sha256(parts[1].encode("utf-8")).hexdigest())
        return Actor(*entry) if entry else None
