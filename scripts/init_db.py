"""
scripts/init_db.py
Builds an EMPTY database from sql/schema.sql (all tables, functions, indexes) and marks every file
in migrations/ as applied, so scripts/migrate.py has nothing left to do on it.
Refuses to touch a database that already has tables. Used for tests and for a fresh install.
Uses the same database as the app (your .env). Run from the project root (venv active):
    python scripts/init_db.py
Then load the demo data: python -m scripts.seed_demo, python -m scripts.seed_forms, ...
"""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from db import new_connection

ROOT = Path(__file__).resolve().parent.parent

def main():
    with new_connection() as conn:
        name = conn.execute("SELECT current_database()").fetchone()[0]
        tables = conn.execute("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'").fetchone()[0]
    if tables:
        sys.exit("Database " + name + " already has " + str(tables) + " tables. Not touching it. "
                 "Use an empty database (createdb).")
    with new_connection() as conn:
        conn.execute((ROOT / "sql" / "schema.sql").read_text(encoding="utf-8"))
    with new_connection() as conn:
        for path in sorted((ROOT / "migrations").glob("*.sql")):
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.name,))
    print("Built", name, "from sql/schema.sql;", len(list((ROOT / "migrations").glob("*.sql"))), "migrations marked as applied.")

if __name__ == "__main__":
    main()
