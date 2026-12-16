"""The real flow on a test database: money, document numbers, issuing, base forms saved."""
from datetime import date
from decimal import Decimal

import pytest

import db as dbmod
import form_store as fs
import service

pytestmark = pytest.mark.db

STATEMENT = {"title": "Statement", "inputs": ["customer", "dates", "filters"], "query": "tx_between",
             "info_lines": ["Customer: {{first_name}} {{surname}}", "Period: {{date_from}} - {{date_to}}"],
             "columns": [{"field": "tx_date", "label": "Date", "type": "date", "width": 1},
                         {"field": "amount", "label": "Amount", "type": "money", "align": "right", "width": 1}],
             "table_style": {"totals": ["amount"]}}
CERT = {"title": "Certificate", "inputs": ["customer", "date"], "query": "balance_on_date",
        "paragraphs": ["{{first_name}} {{surname}} of {{company_name}} has {{balance}} on {{as_of}}."]}
Q1 = {"customer_id": 1, "date_from": "2026-01-01", "date_to": "2026-03-01"}

def balance(customer_id, as_of):
    cols, rows = dbmod.run_query("balance_on_date", {"customer_id": customer_id, "as_of": as_of})
    return rows[0][0]

# ---- money ------------------------------------------------------------------

@pytest.mark.parametrize("as_of,expected", [
    ("2026-01-04", "0"), ("2026-01-05", "1000.10"), ("2026-01-10", "800.05"),
    ("2026-02-01", "750.05"), ("2026-02-15", "724.55"), ("2030-01-01", "724.55")])
def test_balance_over_time(bank, as_of, expected):
    assert balance(1, date.fromisoformat(as_of)) == Decimal(expected)

def test_balance_ignores_other_customers(bank):
    assert balance(2, date(2030, 1, 1)) == Decimal("999.00")

def test_database_refuses_bad_money_rows(bank):
    with pytest.raises(Exception):
        with bank() as conn:
            conn.execute("INSERT INTO transactions VALUES ('X', 1, 'deposit', -5, '', '2026-01-01')")
    with pytest.raises(Exception):
        with bank() as conn:
            conn.execute("INSERT INTO transactions VALUES ('Y', 1, 'gift', 5, '', '2026-01-01')")

def test_statement_query_filters(bank):
    base = {"customer_id": 1, "date_from": date(2026, 1, 1), "date_to": date(2026, 12, 31),
            "tx_types": None, "min_amount": None, "max_amount": None, "pattern": None}
    def count(**over):
        return len(dbmod.run_query("tx_between", {**base, **over})[1])
    assert count() == 4
    assert count(tx_types=["deposit"]) == 1
    assert count(min_amount=Decimal("100")) == 2
    assert count(max_amount=Decimal("50")) == 2
    assert count(pattern="%rent%") == 1
    assert count(date_to=date(2026, 1, 31)) == 2

# ---- issuing ----------------------------------------------------------------

def test_issue_statement_end_to_end(bank):
    service.save_new_form_version("statement", STATEMENT, "tester")
    doc_no, formats = service.issue("statement", None, Q1, "tester")
    assert doc_no.startswith("BF-" + str(date.today().year) + "-") and doc_no.endswith("000001")
    assert sorted(formats) == ["CSV", "DOCX", "PDF", "RTF"]
    files = dbmod.get_issued_files(doc_no)
    assert sorted(files) == ["CSV", "DOCX", "PDF", "RTF"] and files["PDF"][:4] == b"%PDF"
    assert b"1,000.10" in files["CSV"] and b"25.50" in files["CSV"]         # CSV = the table rows only
    with bank() as conn:
        assert conn.execute("SELECT issued_by, form_version, customer_id FROM document_log").fetchone() == ("tester", 1, 1)
        assert conn.execute("SELECT count(*) FROM audit_log WHERE action IN ('issue', 'edit_form')").fetchone()[0] == 2

def test_numbers_count_up_without_gaps(bank):
    service.save_new_form_version("statement", STATEMENT, "t")
    numbers = [service.issue("statement", None, Q1, "t")[0] for _ in range(3)]
    assert [n[-6:] for n in numbers] == ["000001", "000002", "000003"]

def test_failed_issue_gives_the_number_back(bank):
    def boom(no):
        raise RuntimeError("file maker broke")
    with pytest.raises(RuntimeError):
        dbmod.issue_document("statement", 1, {"customer_id": 1}, boom, "t")
    with bank() as conn:
        assert conn.execute("SELECT count(*) FROM doc_counter").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM document_log").fetchone()[0] == 0
    service.save_new_form_version("statement", STATEMENT, "t")
    assert service.issue("statement", None, Q1, "t")[0].endswith("000001")

def test_certificate_uses_balance_and_company(bank):
    service.save_new_form_version("cert", CERT, "t")
    doc_no, _ = service.issue("cert", None, {"customer_id": 1, "as_of": "2026-02-01"}, "t")
    assert doc_no.endswith("000001")
    form = fs.load_form("cert")
    values, params = service.resolve_inputs(form, {"customer_id": 1, "as_of": "2026-02-01"})
    assert values["company_name"] == "Ameriabank" and params["as_of"] == date(2026, 2, 1)

def test_issue_errors(bank):
    service.save_new_form_version("statement", STATEMENT, "t")
    with pytest.raises(ValueError, match="not found"):
        service.issue("ghost", None, Q1, "t")
    with pytest.raises(ValueError, match="no version"):
        service.issue("statement", 9, Q1, "t")
    with pytest.raises(ValueError, match="Customer 99 not found"):
        service.issue("statement", None, {**Q1, "customer_id": 99}, "t")
    with pytest.raises(ValueError, match="Missing input"):
        service.issue("statement", None, {"customer_id": 1}, "t")

def test_unfilled_placeholder_blocks_issuing_and_uses_no_number(bank):
    service.save_new_form_version("bad", {**CERT, "paragraphs": ["{{ghost}}"]}, "t")
    with pytest.raises(ValueError, match="ghost"):
        service.issue("bad", None, {"customer_id": 1, "as_of": "2026-02-01"}, "t")
    with bank() as conn:
        assert conn.execute("SELECT count(*) FROM doc_counter").fetchone()[0] == 0

def test_transaction_must_belong_to_customer(bank):
    with pytest.raises(ValueError, match="does not belong"):
        service.transaction_inputs("T5", 1)
    assert service.transaction_inputs("T1", 1)[0] == {"tx_id": "T1"}

# ---- forms in the database --------------------------------------------------

def test_versions_count_up_and_names_are_checked(bank):
    assert service.save_new_form_version("f", CERT, "t") == 1
    assert service.save_new_form_version("f", CERT, "t") == 2
    assert fs.list_versions("f") == [2, 1]
    with pytest.raises(ValueError, match="Form name"):
        service.save_new_form_version("Bad Name!", CERT, "t")

def test_base_form_saved_in_database_follows_base(bank):
    base = {**CERT, "footer": {"signer": "Base"}, "header": {"company": "X", "slogan": "S", "right_lines": []}}
    service.save_new_form_version("base", base, "t")
    kid = {**CERT, "title": "Kid", "extends": "base"}
    service.save_new_form_version("kid", kid, "t")
    assert fs.load_form("kid")["footer"]["signer"] == "Base"
    edited = fs.load_form("kid")                       # what the edit box sends back
    edited["footer"] = {"signer": "Mine"}
    service.save_new_form_version("kid", edited, "t")
    raw = fs._load_raw("kid")
    assert "header" not in raw and raw["footer"] == {"signer": "Mine"}
    service.save_new_form_version("base", {**base, "header": {"company": "Y", "slogan": "S", "right_lines": []}}, "t")
    assert fs.load_form("kid")["header"]["company"] == "Y"

def test_base_errors_are_rejected_on_save(bank):
    service.save_new_form_version("a", CERT, "t")
    with pytest.raises(ValueError, match="own base"):
        service.save_new_form_version("a", {**CERT, "extends": "a"}, "t")
    with pytest.raises(ValueError, match="No base form"):
        service.save_new_form_version("b", {**CERT, "extends": "ghost"}, "t")

def test_issued_document_keeps_the_exact_form_version(bank):
    service.save_new_form_version("cert", CERT, "t")
    service.save_new_form_version("cert", {**CERT, "title": "Certificate v2"}, "t")
    service.issue("cert", 1, {"customer_id": 1, "as_of": "2026-02-01"}, "t")
    with bank() as conn:
        assert conn.execute("SELECT form_version FROM document_log").fetchone()[0] == 1


# ---- base version in the log, views, cleanup ----
def test_issued_document_logs_the_base_version(bank):
    service.save_new_form_version("base", {**CERT, "footer": {"signer": "B"}}, "t")
    service.save_new_form_version("base", {**CERT, "footer": {"signer": "B2"}}, "t")
    service.save_new_form_version("kid", {**CERT, "extends": "base"}, "t")
    service.save_new_form_version("plain", CERT, "t")
    service.issue("kid", None, {"customer_id": 1, "as_of": "2026-02-01"}, "t")
    service.issue("plain", None, {"customer_id": 1, "as_of": "2026-02-01"}, "t")
    with bank() as conn:
        rows = conn.execute("SELECT form_name, base_name, base_version FROM document_log ORDER BY id").fetchall()
    assert rows == [("kid", "base", 2), ("plain", None, None)]

def test_search_issued_returns_the_base(bank):
    import db as dbmod
    service.save_new_form_version("base", CERT, "t")
    service.save_new_form_version("kid", {**CERT, "extends": "base"}, "t")
    service.issue("kid", None, {"customer_id": 1, "as_of": "2026-02-01"}, "t")
    row = dbmod.search_issued("")[0]
    assert row[6:8] == ("base", 1)

def test_views_show_forms_and_issued_documents(bank):
    service.save_new_form_version("base", CERT, "t")
    service.save_new_form_version("kid", {**CERT, "extends": "base"}, "t")
    service.issue("kid", None, {"customer_id": 1, "as_of": "2026-02-01"}, "t")
    with bank() as conn:
        forms = conn.execute("SELECT name, base_form, is_newest, issued_count FROM v_form_versions ORDER BY name").fetchall()
        docs = conn.execute("SELECT form_name, base_name, customer, company, formats FROM v_issued_documents").fetchall()
    assert forms == [("base", None, True, 0), ("kid", "base", True, 1)]
    assert docs[0][:4] == ("kid", "base", "Anna Petrosyan", "Ameriabank") and "PDF" in docs[0][4]

def test_cleanup_deletes_only_unused_practice_forms(bank):
    from scripts import cleanup_forms
    from queries import load
    service.save_new_form_version("keep_me", CERT, "t")
    service.save_new_form_version("old_base", CERT, "t")
    service.save_new_form_version("used", {**CERT, "extends": "old_base"}, "t")
    service.save_new_form_version("practice", CERT, "t")
    service.issue("used", None, {"customer_id": 1, "as_of": "2026-02-01"}, "t")
    with bank() as conn:
        rows = conn.execute(load("forms_overview")).fetchall()
    delete, stays = cleanup_forms.plan(rows, {"keep_me"})
    assert set(delete) == {"practice"}                       # used has documents, old_base is its base
    assert set(stays) == {"keep_me", "used", "old_base"}
