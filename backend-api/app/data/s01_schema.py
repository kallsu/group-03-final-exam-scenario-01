"""Apply database/s01.sql, the idempotent S01 schema additions (M1 contract)."""
import os
from pathlib import Path
import psycopg


class S01Schema:
    def __init__(self, url=None):
        self.url = url or os.getenv("DATABASE_URL", "postgresql://postgres:postgres@postgres:5432/postgres")

    @staticmethod
    def sql():
        # Source checkout and packaged backend both carry the same SQL file.
        roots = (Path(__file__).resolve().parents[2], Path(__file__).resolve().parents[3])
        path = next(root / "database/s01.sql" for root in roots if (root / "database/s01.sql").is_file())
        return path.read_text(encoding="utf-8")

    def ensure_schema(self):
        with psycopg.connect(self.url, connect_timeout=5) as connection:
            connection.execute(self.sql())
