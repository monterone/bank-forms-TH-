"""
cleanup_forms.py
Removes practice forms (all their versions) so the database only holds the real forms.
It never deletes a form that has issued documents, or that another form you keep still extends.
By default it only SHOWS what it would delete. Add --yes to really delete.

    python -m scripts.cleanup_forms                  # look
    python -m scripts.cleanup_forms --yes            # delete
    python -m scripts.cleanup_forms --keep a,b --yes # also keep forms a and b
"""

import argparse

from db import get_connection
from queries import load

KEEP = {"balance_certificate", "account_statement", "bank_base"}

def plan(rows, keep):
    """rows = (name, versions, has_base, issued, bases). Returns (delete, kept) as {name: reason}.
    A form stays if it is in keep, has issued documents, or is the base of a form that stays."""
    bases = {r[0]: [b for b in r[4]] for r in rows}
    stays = {}
    for name, _versions, _has_base, issued, _b in rows:
        if name in keep:
            stays[name] = "in the keep list"
        elif issued:
            stays[name] = str(issued) + " issued document(s)"
    changed = True
    while changed:                                   # a base of a form that stays, stays too
        changed = False
        for name in list(stays):
            for b in bases.get(name, []):
                if b not in stays and b in bases:
                    stays[b] = "base of '" + name + "'"
                    changed = True
    delete = {r[0]: str(r[1]) + " version(s)" for r in rows if r[0] not in stays}
    return delete, stays

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--yes", action="store_true", help="really delete (default: only show)")
    ap.add_argument("--keep", default="", help="more form names to keep, comma separated")
    args = ap.parse_args()
    keep = KEEP | {k.strip() for k in args.keep.split(",") if k.strip()}

    with get_connection() as conn:
        rows = conn.execute(load("forms_overview")).fetchall()
    delete, stays = plan(rows, keep)

    print("Staying:")
    for name, why in sorted(stays.items()):
        print("  " + name + "  (" + why + ")")
    print("To delete:" if args.yes else "Would delete (run with --yes to do it):")
    for name, what in sorted(delete.items()):
        print("  " + name + "  (" + what + ")")
    if not delete:
        print("  nothing")
    if args.yes and delete:
        with get_connection() as conn:           # one transaction: all or nothing
            for name in delete:
                conn.execute(load("form_delete"), {"name": name})
        print("Deleted " + str(len(delete)) + " form(s).")

if __name__ == "__main__":
    main()
