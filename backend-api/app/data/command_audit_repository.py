"""Command audit log (US-06, M4): who asked for what, and what happened.

Stores role, actor label, device, requested value, outcome, HTTP status and
correlation IDs only. Never stores tokens, headers or request bodies.
"""
from collections import deque
from datetime import datetime, timezone
from itertools import count
import os
from threading import Lock

import psycopg
from psycopg.rows import dict_row

FIELDS = ("actor_role", "actor_id", "device_id", "command", "value", "source", "rule_id",
          "outcome", "http_status", "command_id", "detail")


class CommandAuditRepository:
    def __init__(self, url=None):
        self.url = url or os.getenv("DATABASE_URL", "postgresql://postgres:postgres@postgres:5432/postgres")

    def _connection(self):
        return psycopg.connect(self.url, row_factory=dict_row, connect_timeout=5)

    def record(self, **row):
        with self._connection() as connection:
            return connection.execute(
                f"INSERT INTO command_audit ({', '.join(FIELDS)}) VALUES ({', '.join(['%s'] * len(FIELDS))}) "
                "RETURNING audit_id", [row.get(f) for f in FIELDS]).fetchone()["audit_id"]

    def record_alert(self, event, device_id, kind, detail):
        with self._connection() as connection:
            connection.execute("INSERT INTO alert_events (event, device_id, kind, detail) VALUES (%s, %s, %s, %s)",
                               [event, device_id, kind, detail])

    def recent_alerts(self, limit):
        with self._connection() as connection:
            return connection.execute("SELECT alert_event_id, occurred_at, event, device_id, kind, detail "
                                      "FROM alert_events ORDER BY alert_event_id DESC LIMIT %s", [limit]).fetchall()

    def recent(self, limit, after_id=0, source=None):
        where, args = ["audit_id > %s"], [after_id]
        if source:
            where.append("source = %s")
            args.append(source)
        with self._connection() as connection:
            return connection.execute(
                f"SELECT audit_id, occurred_at, {', '.join(FIELDS)} FROM command_audit WHERE {' AND '.join(where)} "
                "ORDER BY audit_id DESC LIMIT %s", [*args, limit]).fetchall()


class MemoryCommandAudit:
    """Used when the API is composed without PostgreSQL (unit tests)."""

    def __init__(self):
        self.rows, self._ids, self._lock = deque(maxlen=1000), count(1), Lock()
        self.alerts = deque(maxlen=1000)

    def record_alert(self, event, device_id, kind, detail):
        with self._lock:
            self.alerts.append(dict(alert_event_id=len(self.alerts) + 1, occurred_at=datetime.now(timezone.utc),
                                    event=event, device_id=device_id, kind=kind, detail=detail))

    def recent_alerts(self, limit):
        with self._lock:
            return list(reversed(self.alerts))[:limit]

    def record(self, **row):
        with self._lock:
            audit_id = next(self._ids)
            self.rows.append(dict(audit_id=audit_id, occurred_at=datetime.now(timezone.utc),
                                  **{f: row.get(f) for f in FIELDS}))
            return audit_id

    def recent(self, limit, after_id=0, source=None):
        with self._lock:
            rows = [r for r in self.rows if r["audit_id"] > after_id and (source is None or r["source"] == source)]
        return list(reversed(rows))[:limit]
