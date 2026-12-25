"""Reads a database's structure, maps its columns to our index names, fetches one customer.
   python3 -m bankforms.oracle.mapping demo     make a fake "Oracle" database
   python3 -m bankforms.oracle.mapping map      build storage/mapping.json automatically
   python3 -m bankforms.oracle.mapping get 1    everything about customer 1
For real Oracle set ORACLE_DSN, ORACLE_USER, ORACLE_PASSWORD (and ORACLE_OWNER)."""
import json, os, re, sqlite3, sys
from pathlib import Path

from ..armenian_encoding import fix   # old Armenian font text -> Unicode

STORE = Path(__file__).parents[2] / "storage"
FAKE, MAP = STORE / "fake_oracle.db", STORE / "mapping.json"
ORACLE = os.environ.get("ORACLE_DSN")

# words inside a column name -> our index name. Add the bank's own words here.
WORDS = {"Հաճախորդ": {"FIO", "NAME", "FULLNAME"}, "Հաշվեհամար": {"ACC", "ACCOUNT", "IBAN"},
         "Գումար": {"SUM", "AMT", "AMOUNT"}, "Հեռախոս": {"PHONE", "TEL", "MOBILE"},
         "Հասցե": {"ADDR", "ADDRESS"}, "ՀՎՀՀ": {"INN", "TIN", "HVHH"}, "Ամսաթիվ": {"DATE", "DT"}}

def connect():
    if ORACLE:
        import oracledb
        return oracledb.connect(user=os.environ["ORACLE_USER"], password=os.environ["ORACLE_PASSWORD"], dsn=ORACLE)
    if not FAKE.exists():
        raise SystemExit("First run: python3 -m bankforms.oracle.mapping demo")
    return sqlite3.connect(FAKE)

def metadata(conn) -> dict:
    """{table: [columns]}"""
    cur = conn.cursor()
    if ORACLE:
        owner = os.environ.get("ORACLE_OWNER", os.environ["ORACLE_USER"]).upper()
        cur.execute("SELECT table_name, column_name FROM all_tab_columns WHERE owner = :1 ORDER BY table_name, column_id", [owner])
    else:
        cur.execute("SELECT m.name, p.name FROM sqlite_master m, pragma_table_info(m.name) p WHERE m.type = 'table'")
    tables = {}
    for table, column in cur.fetchall():
        tables.setdefault(table, []).append(column)
    return tables

def is_customer_id(column: str) -> bool:
    words = set(column.upper().split("_"))
    return bool(words & {"CUST", "CLIENT", "CUSTOMER"}) and bool(words & {"ID", "NO", "NUM", "CODE"})

# a NAME / ADDRESS / PHONE of these things is not the customer's
NOT_CUSTOMER = {"BRANCH", "BR", "BANK", "PRODUCT", "PROD", "USER", "EMP", "CURRENCY", "FILE"}

# words a column comment may contain
COMMENT_WORDS = {"Հաճախորդ": ("customer name", "client name", "фио", "անուն"),
                 "Հաշվեհամար": ("account", "счет", "հաշվեհամար"), "Գումար": ("amount", "сумма", "գումար"),
                 "Հեռախոս": ("phone", "телефон", "հեռախոս"), "Հասցե": ("address", "адрес", "հասցե"),
                 "ՀՎՀՀ": ("tax code", "инн", "հվհհ"), "Ամսաթիվ": ("date", "дата", "ամսաթիվ")}

# what the values themselves look like
SHAPES = {"Հաշվեհամար": r"\d{16}", "Հեռախոս": r"(\+374|0)\d{8}", "ՀՎՀՀ": r"\d{8}",
          "Ամսաթիվ": r"\d{4}-\d\d-\d\d( [\d:]+)?", "Հաճախորդ": r"[Ա-Ֆ][ա-ևև]+( [Ա-Ֆ][ա-ևև]+){1,2}"}

def guess(column: str, comment: str = "", samples=()):
    """(index name or None, how sure). Sure = two different clues agree."""
    words = set(column.upper().split("_"))
    if words & NOT_CUSTOMER:
        return None, ""
    by_name = next((i for i, known in WORDS.items() if words & known), None)
    by_comment = next((i for i, known in COMMENT_WORDS.items() if any(w in comment.lower() for w in known)), None)
    by_value = next((i for i, shape in SHAPES.items()
                     if samples and all(re.fullmatch(shape, v) for v in samples)), None)
    clues = [c for c in (by_name, by_comment, by_value) if c]
    if not clues or len(set(clues)) > 1:        # no clue, or the clues disagree
        return None, ""
    return clues[0], "sure" if len(clues) > 1 else "check"

def owner_prefix() -> str:
    return os.environ.get("ORACLE_OWNER", os.environ.get("ORACLE_USER", "")).upper() + "." if ORACLE else ""

def comments(conn) -> dict:
    """{(table, column): comment}. SQLite has no column comments."""
    if not ORACLE:
        return {}
    cur = conn.cursor()
    cur.execute("SELECT table_name, column_name, comments FROM all_col_comments WHERE owner = :1",
                [owner_prefix().rstrip(".")])
    return {(t, c): text or "" for t, c, text in cur.fetchall()}

def sample(conn, table: str, column: str) -> list:
    """Up to 20 values, only to see their shape. They are never printed or saved."""
    cur = conn.cursor()
    limit = "AND ROWNUM <= 20" if ORACLE else "LIMIT 20"
    cur.execute(f'SELECT "{column}" FROM {owner_prefix()}"{table}" WHERE "{column}" IS NOT NULL {limit}')
    return [fix(str(row[0]).strip()) for row in cur.fetchall()]

def build_map():
    conn = connect()
    old = json.loads(MAP.read_text(encoding="utf-8")) if MAP.exists() else {}
    notes = comments(conn)
    result = {}
    for table, columns in metadata(conn).items():
        key = next((c for c in columns if is_customer_id(c)), None)
        if key is None:
            print(f"SKIPPED {table}: no customer number column")
            continue
        kept = {c: i for c, i in old.get(table, {}).get("columns", {}).items() if i is not None}
        found = {}
        for column in columns:
            if column == key:
                continue
            if column in kept:                  # your corrections stay ("" = ignore this column)
                found[column], sure = kept[column], "kept"
            else:
                found[column], sure = guess(column, notes.get((table, column), ""), sample(conn, table, column))
            print(f"{table}.{column} -> {found[column] or '???'} {sure}")
        result[table] = {"id": old.get(table, {}).get("id", key), "columns": found}
    STORE.mkdir(exist_ok=True)
    MAP.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Saved", MAP, "- check the lines marked 'check' and '???'")

def fetch(key: str):
    """(values, conflicts). A conflict = two places disagree, so nothing is picked."""
    conn = connect()
    real = metadata(conn)
    found = {}
    owner = owner_prefix()
    for table, info in json.loads(MAP.read_text(encoding="utf-8")).items():
        columns = {c: i for c, i in info["columns"].items() if i and c in real.get(table, [])}
        if not columns or info["id"] not in real.get(table, []):   # only names the database really has
            continue
        names = ", ".join(f'"{c}"' for c in columns)
        cur = conn.cursor()
        cur.execute(f'SELECT {names} FROM {owner}"{table}" WHERE "{info["id"]}" = {":1" if ORACLE else "?"}', [key])
        for row in cur.fetchall():
            for column, value in zip(columns, row):
                if value is not None:
                    found.setdefault(columns[column], {})[fix(str(value))] = f"{table}.{column}"
    values = {i: next(iter(v)) for i, v in found.items() if len(v) == 1}
    return values, {i: v for i, v in found.items() if len(v) > 1}

def demo():
    STORE.mkdir(exist_ok=True)
    FAKE.unlink(missing_ok=True)
    with sqlite3.connect(FAKE) as c:
        c.executescript("""
        CREATE TABLE CUST_MAIN(CUST_ID INTEGER, CUST_FIO TEXT, ACC_NUM TEXT, BR_CODE TEXT);
        CREATE TABLE LN_DOG(CLIENT_NO INTEGER, SUM_AMT INTEGER, OPEN_DT TEXT);
        INSERT INTO CUST_MAIN VALUES (1,'Կարեն Փորձյան','9999000011112222','01'),(2,'Մարիա Օրինակյան','9999000033334444','02');
        INSERT INTO LN_DOG VALUES (2,750000,'2026-12-01');
        """)
    print("Made", FAKE)

if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "demo":
        demo()
    elif command == "map":
        build_map()
    elif command == "get" and len(sys.argv) > 2:
        values, conflicts = fetch(sys.argv[2])
        print(json.dumps({"values": values, "conflicts": conflicts}, ensure_ascii=False, indent=2))
    else:
        print(__doc__)