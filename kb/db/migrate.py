"""Apply every ``migrations/*.sql`` file in order.

Migrations are written to be idempotent (``IF NOT EXISTS``), so this simply
runs all of them each time. Usage: ``python -m kb.db.migrate [--reset]``.
"""

import sys
from pathlib import Path

import psycopg

from kb.config import get_settings

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
TABLES = ("costs", "jobs", "cursors", "passages", "articles", "publications")


def migrate(reset: bool = False) -> None:
    with psycopg.connect(get_settings().database_url, autocommit=True) as conn:
        if reset:
            conn.execute(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE")
            print("truncated:", ", ".join(TABLES))
            return
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            conn.execute(path.read_text(encoding="utf-8"))  # type: ignore[arg-type]
            print(f"applied {path.name}")


if __name__ == "__main__":
    migrate(reset="--reset" in sys.argv)
