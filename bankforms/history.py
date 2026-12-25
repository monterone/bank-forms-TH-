"""Issued documents: numbered, kept as they were, never edited."""
import sqlite3
from contextlib import closing
from datetime import datetime
from . import core

COLUMNS = ("number", "issued_at", "form", "customer", "head", "body", "foot")

def path():
    return core.STORE.parent / "history.db"

def _db():
    file = path()
    file.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(file, isolation_level=None)
    c.execute(f"CREATE TABLE IF NOT EXISTS issued ({', '.join(COLUMNS)}, UNIQUE(number))")
    return c

def issue(form: str, customer: str, head: str, body: str, foot: str) -> str:
    """Give the next number of this year and store the document."""
    now = datetime.now()
    prefix = f"BF-{now.year}-"
    with closing(_db()) as c:
        c.execute("BEGIN IMMEDIATE")   # two people can never get the same number
        last = c.execute("SELECT max(number) FROM issued WHERE number LIKE ?", (prefix + "%",)).fetchone()[0]
        number = f"{prefix}{int(last[-6:]) + 1 if last else 1:06d}"
        head = f'<p style="text-align: right">№ {number}</p>' + head
        c.execute("INSERT INTO issued VALUES (?,?,?,?,?,?,?)",
                  (number, now.strftime("%Y-%m-%d %H:%M"), form, customer, head, body, foot))
        c.execute("COMMIT")
    return number

def all_issued() -> list[dict]:
    """The list only, without the document texts, so it stays fast."""
    with closing(_db()) as c:
        return [dict(zip(COLUMNS[:4], row)) for row in c.execute("SELECT number, issued_at, form, customer FROM issued ORDER BY rowid DESC")]

def get(number: str) -> dict:
    with closing(_db()) as c:
        return dict(zip(COLUMNS, c.execute("SELECT * FROM issued WHERE number = ?", (number,)).fetchone()))

def attach(conn) -> None:
    """Lets the SQL tab read the table "issued", read-only."""
    _db().close()
    conn.execute("ATTACH DATABASE ? AS h", (f"{path().as_uri()}?mode=ro",))