"""Layout and money formatting (no database)."""
from decimal import Decimal

import pytest

import form0
from form0 import build_doc, fill, format_cell, generate, table_style, total_row, unfilled_placeholders, Money

COLS = [{"field": "tx_date", "label": "Date", "type": "date", "width": 1},
        {"field": "amount", "label": "Amount", "type": "money", "align": "right", "width": 1}]
NAMES = ["tx_date", "amount"]

def doc_for(form_extra=None, rows=None):
    form = {"title": "T", "columns": COLS, **(form_extra or {})}
    return build_doc(form, {"first_name": "A"}, NAMES, rows if rows is not None else [], "BF-1")

def test_fill_adds_default_currency_to_money():
    assert fill("Balance {{b}}", {"b": Money("1,000.00")}) == "Balance 1,000.00 AMD"

def test_fill_keeps_currency_the_author_wrote():
    assert fill("{{b}} USD", {"b": Money("5.00")}) == "5.00 USD"
    assert fill("USD {{b}}", {"b": Money("5.00")}) == "USD 5.00"

def test_fill_leaves_unknown_placeholder():
    assert fill("Hi {{nope}}", {}) == "Hi {{nope}}"

def test_money_is_two_decimals_with_thousands():
    assert format_cell(Decimal("1234.5"), "money") == "1,234.50"
    assert format_cell(None, "money") == ""

def test_number_whole_stays_whole():
    assert format_cell(Decimal("3"), "number") == "3"
    assert format_cell(1234, "number") == "1,234"

def test_not_a_number_is_shown_as_it_is():
    assert format_cell("abc", "money") == "abc"

def test_totals_are_exact():
    index = {"amount": 0}
    rows = [(Decimal("0.1"),), (Decimal("0.2"),), (None,)]
    cells = total_row([{"field": "amount", "type": "money"}], rows, index, ["amount"])
    assert cells == ["0.30"]

def test_totals_unknown_column():
    with pytest.raises(ValueError, match="not in the table"):
        total_row(COLS, [], {"tx_date": 0, "amount": 1}, ["nope"])

def test_totals_not_a_number():
    with pytest.raises(ValueError, match="not a number"):
        total_row([{"field": "d", "type": "text"}], [("x",)], {"d": 0}, ["d"])

def test_totals_row_gets_total_label():
    cells = total_row(COLS, [("2026-01-01", Decimal("5"))], {"tx_date": 0, "amount": 1}, ["amount"])
    assert cells == ["Total", "5.00"]

@pytest.mark.parametrize("bad", [{"header_color": "red"}, {"font_size": 99}, {"font_size": "x"}, {"lines": "zigzag"}])
def test_table_style_rejects_bad_values(bad):
    with pytest.raises(ValueError):
        table_style({"table_style": bad})

def test_build_doc_splits_text_around_table():
    d = doc_for({"paragraphs": ["above", "{{table}}", "below"]})
    assert d["paragraphs"] == ["above"] and d["paragraphs_after"] == ["below"]

def test_build_doc_money_column_label_gets_currency():
    assert doc_for()["columns"][1]["label"] == "Amount (AMD)"

def test_build_doc_unknown_column_is_an_error():
    with pytest.raises(ValueError, match="not in the query result"):
        build_doc({"title": "T", "columns": [{"field": "zzz", "label": "Z", "type": "text"}]}, {}, NAMES, [])

def test_build_doc_row_numbers_and_count():
    import datetime
    rows = [(datetime.date(2026, 1, 1), Decimal("5")), (datetime.date(2026, 1, 2), Decimal("6"))]
    d = doc_for({"table_style": {"row_numbers": True}, "info_lines": ["n={{count}}"]}, rows)
    assert [r[0] for r in d["table"]] == ["1", "2"] and d["info_lines"] == ["n=2"]

def test_build_doc_without_table_uses_first_row_as_placeholders():
    d = build_doc({"title": "T", "paragraphs": ["Balance {{balance}}"]}, {}, ["balance"], [(Decimal("12.5"),)])
    assert d["paragraphs"] == ["Balance 12.50 AMD"]

def test_unfilled_placeholders_found():
    d = doc_for({"paragraphs": ["{{ghost}}"]})
    assert unfilled_placeholders(d) == ["ghost"]

def test_all_file_formats_are_real_files():
    d = doc_for({"paragraphs": ["hi"]}, [])
    assert generate(d, "PDF")[:4] == b"%PDF"
    assert generate(d, "DOCX")[:2] == b"PK"
    assert generate(d, "RTF")[:5] == b"{\\rtf"
    assert b"Date" in generate(d, "CSV")

def test_html_escapes_header_text():
    d = doc_for({"header": {"company": "<script>x</script>", "slogan": "", "right_lines": []}})
    assert "<script>" not in generate(d, "HTML")
