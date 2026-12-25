"""Read-only SQL. Local SQLite for now; set SQL_DATABASE_URL later to use Postgres."""
import os, re, sqlite3, csv, io
from . import history
from pathlib import Path

DB = Path(__file__).parents[1] / "storage" / "data.db"
PARAM = re.compile(r"'?\{\{(.+?)\}\}'?")   # {{index name}} inside a query

def setup():
    if DB.exists():
        return
    DB.parent.mkdir(exist_ok=True)
    with sqlite3.connect(DB) as c:
        c.executescript("""
        CREATE TABLE customers(id INTEGER PRIMARY KEY, name TEXT, account TEXT, tin TEXT);
        CREATE TABLE transactions(id INTEGER PRIMARY KEY, customer_id INT, amount REAL, description TEXT, date TEXT);
        INSERT INTO customers VALUES (1,'Արամ Պետրոսյան','1570000000001','00000001'),(2,'Անի Սարգսյան','1570000000002','00000002');
        INSERT INTO transactions VALUES (1,1,50000,'Փոխանցում','2026-12-01'),(2,1,12500,'Վճարում','2026-12-10'),(3,2,90000,'Մուտք','2026-12-15');
        """)

def add_csv(name: str, data: bytes) -> str:
    """A CSV file becomes a table (first row = column names)."""
    setup()
    table = re.sub(r"\W", "_", name) or "data"
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:   # old Armenian font files are not UTF-8
        text = data.decode("latin-1")
    first = text.split("\n", 1)[0]
    rows = list(csv.reader(io.StringIO(text), delimiter=";" if first.count(";") > first.count(",") else ","))
    cols = ", ".join('"' + h.replace('"', "") + '"' for h in rows[0])
    from . import legacy_rtf
    rows = [[legacy_rtf.fix_text(v) for v in r] for r in rows]   # old font -> Unicode
    cols = ", ".join('"' + h.replace('"', "") + '"' for h in rows[0])
    with sqlite3.connect(DB) as c:
        c.execute(f'DROP TABLE IF EXISTS "{table}"')
        c.execute(f'CREATE TABLE "{table}" ({cols})')
        marks = ",".join("?" * len(rows[0]))
        c.executemany(f'INSERT INTO "{table}" VALUES ({marks})', [r for r in rows[1:] if len(r) == len(rows[0])])
    return table

def run(query: str, values: dict | None = None) -> tuple[list[str], list[tuple]]:
    """One SELECT, max 200 rows. {{name}} is passed as a safe parameter."""
    values, args = values or {}, []
    url = os.environ.get("SQL_DATABASE_URL")
    def mark(m):
        args.append(values.get(m[1]))
        return "%s" if url else "?"
    query = PARAM.sub(mark, query.replace("%", "%%") if url else query)
    if url:
        import psycopg
        with psycopg.connect(url) as conn:
            conn.read_only = True
            conn.execute("SET LOCAL statement_timeout = 5000")
            cur = conn.execute(query, args, prepare=True)
            out = [c.name for c in cur.description or []], cur.fetchmany(200) if cur.description else []
            conn.rollback()
            return out
    setup()
    conn = sqlite3.connect(f"{DB.as_uri()}?mode=ro", uri=True)
    try:
        history.attach(conn)
        ok = (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION)
        conn.create_function("lower", 1, lambda s: None if s is None else str(s).casefold())
        conn.set_authorizer(lambda a, *_: sqlite3.SQLITE_OK if a in ok else sqlite3.SQLITE_DENY)
        steps = iter(range(5000))
        conn.set_progress_handler(lambda: next(steps, None) is None, 1000)
        cur = conn.execute(query, args)
        return [d[0] for d in cur.description or []], cur.fetchmany(200)
    finally:
        conn.close()

def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'

def tables() -> list[str]:
    if os.environ.get("SQL_DATABASE_URL"):
        query = "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY 1"
    else:
        query = "SELECT name FROM sqlite_master WHERE type = 'table' UNION SELECT name FROM h.sqlite_master WHERE type = 'table' ORDER BY 1"
    return [r[0] for r in run(query)[1]]

def columns(table: str) -> list[str]:
    return run(f"SELECT * FROM {quote(table)} LIMIT 0")[0]

def search(text: str):
    """Rows containing the text, table by table: (table, columns, rows)."""
    for table in tables():
        where = " OR ".join(f"lower(CAST({quote(c)} AS TEXT)) LIKE {{{{q}}}}" for c in columns(table))
        cols, rows = run(f"SELECT * FROM {quote(table)} WHERE {where} LIMIT 50", {"q": f"%{text.casefold()}%"})
        if rows:
            yield table, cols, rows

def upsert(table: str, records: list[dict], key: str = "file") -> None:
    """Adds rows; new names become new columns; the same file replaces its old rows."""
    setup()
    if not records:
        return
    with sqlite3.connect(DB) as c:
        old = []
        if c.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone():
            cur = c.execute(f"SELECT * FROM {quote(table)}")
            names = [d[0] for d in cur.description]
            old = [dict(zip(names, r)) for r in cur]
        new = {r[key] for r in records}
        rows = [r for r in old if r.get(key) not in new] + records
        cols = {}
        for r in rows:
            for name in r:
                cols.setdefault(name.lower(), name)
        c.execute(f"DROP TABLE IF EXISTS {quote(table)}")
        c.execute(f"CREATE TABLE {quote(table)} ({', '.join(map(quote, cols.values()))})")
        marks = ",".join("?" * len(cols))
        c.executemany(f"INSERT INTO {quote(table)} VALUES ({marks})",
                      [[{k.lower(): v for k, v in r.items()}.get(col) for col in cols] for r in rows])

def read_all(table: str) -> list[dict]:
    """Every row of a table (run() stops at 200)."""
    setup()
    with sqlite3.connect(DB) as c:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone():
            return []
        cur = c.execute(f"SELECT * FROM {quote(table)}")
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur]