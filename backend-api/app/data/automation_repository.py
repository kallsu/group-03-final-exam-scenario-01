"""PostgreSQL store for automation and schedule decisions (M3, US-03/US-05)."""
import os
import psycopg
from psycopg.rows import dict_row

COLUMNS = ("decided_at", "rule_id", "device_id", "room", "value", "outcome", "reason")


class AutomationRepository:
    def __init__(self, url=None):
        self.url = url or os.getenv("DATABASE_URL", "postgresql://postgres:postgres@postgres:5432/postgres")

    def _connection(self):
        return psycopg.connect(self.url, row_factory=dict_row, connect_timeout=5)

    def insert_many(self, decisions):
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.executemany(
                    f"INSERT INTO automation_decisions ({', '.join(COLUMNS)}) VALUES ({', '.join(['%s'] * len(COLUMNS))})",
                    [tuple(d[c] for c in COLUMNS) for d in decisions])
        return len(decisions)

    def recent(self, limit, rule_id=None):
        where, args = ("WHERE rule_id = %s", [rule_id]) if rule_id else ("", [])
        with self._connection() as connection:
            return connection.execute(
                f"SELECT decision_id, {', '.join(COLUMNS)}, recorded_at FROM automation_decisions {where} "
                "ORDER BY decided_at DESC, decision_id DESC LIMIT %s", [*args, limit]).fetchall()
