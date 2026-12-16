"""
tests/conftest.py
Run from the project root:   pytest
Pure tests need no database. Database tests (marked "db") only run when PGDATABASE ends in
"_test" (an empty database built with scripts/init_db.py), because they DELETE all rows first:
    createdb bank_forms_test    (or: docker exec sales_lab_db createdb -U <user> bank_forms_test)
    PGDATABASE=bank_forms_test python scripts/init_db.py
    PGDATABASE=bank_forms_test pytest
"""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DATA_TABLES = ["audit_log", "custom_rows", "custom_tables", "document_files", "document_log",
               "doc_counter", "rtf_imports", "transactions", "customers", "customers_v2",
               "companies", "users", "document_templates"]

def pytest_collection_modifyitems(config, items):
    if os.environ.get("PGDATABASE", "").endswith("_test"):
        return
    skip = pytest.mark.skip(reason="needs PGDATABASE ending in _test (see tests/conftest.py)")
    for item in items:
        if "db" in item.keywords:
            item.add_marker(skip)

@pytest.fixture
def db():
    """An empty test database for one test (never runs on a database not ending in _test)."""
    from db import get_connection
    assert os.environ["PGDATABASE"].endswith("_test")
    with get_connection() as conn:
        conn.execute("TRUNCATE " + ", ".join(DATA_TABLES) + " RESTART IDENTITY CASCADE")
    return get_connection

@pytest.fixture
def bank(db):
    """A company, two customers and some transactions."""
    with db() as conn:
        conn.execute("INSERT INTO companies (company_id, name) VALUES (1, 'Ameriabank')")
        conn.execute("INSERT INTO customers (customer_id, first_name, surname, company_id) "
                     "VALUES (1, 'Anna', 'Petrosyan', 1), (2, 'Ben', 'Smith', NULL)")
        conn.execute("""INSERT INTO transactions (tx_id, customer_id, tx_type, amount, description, tx_date) VALUES
            ('T1', 1, 'deposit',    1000.10, 'salary',  '2026-01-05'),
            ('T2', 1, 'withdrawal',  200.05, 'atm',     '2026-01-10'),
            ('T3', 1, 'payment',      50.00, 'rent',    '2026-02-01'),
            ('T4', 1, 'transfer',     25.50, 'to Ben',  '2026-02-15'),
            ('T5', 2, 'deposit',     999.00, 'other',   '2026-01-06')""")
    return db
