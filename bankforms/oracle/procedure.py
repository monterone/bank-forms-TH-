"""Calls a bank report procedure and shows which of its columns match our indexes.
Runs on your side only: nothing is sent or saved.

    pip install oracledb
    put the report list in reports.json (project folder)
    set ORACLE_DSN and ORACLE_USER (ORACLE_OWNER if the packages belong to another user)
    python3 -m bankforms.oracle.procedure account 1234567      <- report key from the JSON, then the input
"""
import getpass, json, os, sys
from pathlib import Path

import oracledb

from .mapping import guess   # same column-name guessing as for tables

def signature(cur, owner: str, package: str, name: str) -> list:
    """[(position, direction, type)]. Position 0 = the return value of a function."""
    cur.execute("""SELECT position, in_out, data_type, NVL(overload, '0') FROM all_arguments
                   WHERE owner = :1 AND package_name = :2 AND object_name = :3 AND data_level = 0
                   ORDER BY position""", [owner, package, name])
    rows = cur.fetchall()
    if not rows:
        raise SystemExit(f"{owner}.{package}.{name} not found. Check ORACLE_OWNER and your rights.")
    if len({r[3] for r in rows}) > 1:
        raise SystemExit(f"{package}.{name} exists in several versions (overloads), pick one by hand: {rows}")
    return [r[:3] for r in rows]

def call(conn, report: dict, value: str, owner: str):
    """(column names, rows) returned by the report's procedure."""
    package, name = report["procedure"].upper().split(".")
    cur = conn.cursor()
    args = signature(cur, owner, package, name)
    inputs = [a for a in args if a[1] == "IN"]
    outputs = [a for a in args if a[1] != "IN"]
    if len(inputs) != 1 or len(outputs) != 1 or outputs[0][1] != "OUT" or outputs[0][2] != "REF CURSOR":
        raise SystemExit(f"Unexpected shape (position, direction, type): {args}")
    value = int(value) if report["input_type"] == "integer" else value
    full = f"{owner}.{package}.{name}"       # names are confirmed by all_arguments above
    if outputs[0][0] == 0:                   # function that returns the cursor
        result = cur.callfunc(full, oracledb.DB_TYPE_CURSOR, [value])
    else:                                    # procedure with an OUT cursor
        out = cur.var(oracledb.DB_TYPE_CURSOR)
        cur.callproc(full, [out if a[1] == "OUT" else value for a in args])
        result = out.getvalue()
    return [d[0] for d in result.description], result.fetchmany(200)

def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    reports = json.loads(Path(__file__).parents[2].joinpath("reports.json").read_text(encoding="utf-8"))
    report = reports.get(sys.argv[1])
    if not report:
        raise SystemExit("Unknown report. Available: " + ", ".join(reports))
    user = os.environ["ORACLE_USER"]
    owner = os.environ.get("ORACLE_OWNER", user).upper()
    with oracledb.connect(user=user, password=getpass.getpass("Oracle password: "),
                          dsn=os.environ["ORACLE_DSN"]) as conn:
        columns, rows = call(conn, report, sys.argv[2], owner)
        conn.rollback()                      # keep nothing the procedure may have changed
    print(f"{len(rows)} row(s)")
    for column in columns:
        print(f"  {column} -> {guess(column)[0] or '???'}")

if __name__ == "__main__":
    main()