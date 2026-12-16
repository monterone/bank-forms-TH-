"""Input rules, form validation, passwords, Armenian text, RTF import (no database)."""
from datetime import date
from decimal import Decimal

import pytest

import auth
import service
from armenian_encoding import fix
from rtf_import import decide

# ---- inputs -----------------------------------------------------------------

def test_amount_or_none():
    assert service.amount_or_none("") is None and service.amount_or_none(0) is None
    assert service.amount_or_none("12.30") == Decimal("12.30")
    with pytest.raises(ValueError):
        service.amount_or_none("abc")

def test_dates_must_be_in_order():
    with pytest.raises(ValueError, match="before"):
        service.date_range_inputs(date(2026, 2, 1), date(2026, 1, 1))

def test_filter_rejects_unknown_type_and_builds_text():
    with pytest.raises(ValueError, match="Unknown type"):
        service.filter_inputs(["gift"])
    values, params = service.filter_inputs(["deposit"], 10, None, "rent")
    assert "deposit" in values["filter_line"] and params["min_amount"] == Decimal("10")
    assert service.filter_inputs() [0]["filter_line"] == ""

def test_to_date():
    assert service.to_date("2026-11-18") == date(2026, 11, 18)

# ---- form validation --------------------------------------------------------

GOOD = {"title": "T", "inputs": ["customer"], "query": "customer_get"}

def test_validate_accepts_good_form():
    service.validate_definition(GOOD)

@pytest.mark.parametrize("change,msg", [
    ({"title": None}, "Missing"),
    ({"inputs": ["alien"]}, "Unknown input"),
    ({"query": "../secret"}, "No sql file"),
    ({"query": "does_not_exist"}, "No sql file"),
    ({"columns": [{"field": "", "label": "x"}]}, "field and a label"),
    ({"columns": [{"field": "a", "label": "A", "type": "color"}]}, "type must be"),
    ({"table_style": {"font_size": 1}}, "font_size"),
])
def test_validate_rejects_bad_forms(change, msg):
    bad = {**GOOD, **change}
    if change.get("title", 1) is None:
        del bad["title"]
    with pytest.raises(ValueError, match=msg):
        service.validate_definition(bad)

def test_columns_from_rows_defaults_and_errors():
    cols = service.columns_from_rows([{"field": "amount", "label": None, "type": "money", "align": None, "width": None},
                                      {"field": "", "label": "dropped"}])
    assert cols == [{"field": "amount", "label": "amount", "type": "money", "align": "left", "width": 1.0}]
    with pytest.raises(ValueError):
        service.columns_from_rows([{"field": "a", "type": "color"}])
    with pytest.raises(ValueError):
        service.columns_from_rows([{"field": "a", "align": "middle"}])

# ---- passwords --------------------------------------------------------------

def test_password_hash_round_trip():
    h = auth.hash_password("correct horse")
    assert auth.check_password("correct horse", h)
    assert not auth.check_password("wrong", h)

def test_same_password_gets_different_hashes():
    assert auth.hash_password("x" * 8) != auth.hash_password("x" * 8)

# ---- Armenian text ----------------------------------------------------------

def test_fix_leaves_normal_text_alone_everywhere():
    data = {"a": ["Hello", ("Բարև", 5)], "b": None, "c": 3}
    assert fix(data) == data

# ---- RTF import: what is this file? -----------------------------------------

def test_file_with_placeholders_is_a_form():
    r = decide(["Certificate", "Dear {{first_name}}"], [])
    assert r["kind"] == "form" and r["options"]["form"]["placeholders"] == ["first_name"]

def test_grid_is_a_table():
    r = decide([], [[["Name", "Age"], ["Ann", "30"], ["Bob", "31"]]])
    assert r["kind"] == "table" and r["options"]["table"]["headings"] == ["Name", "Age"]

def test_label_value_lines_are_a_row():
    r = decide(["Name: Ann", "Phone: 123", "City: Yerevan"], [])
    assert r["kind"] == "row" and r["options"]["row"]["rows"] == [["Ann", "123", "Yerevan"]]

def test_plain_text_is_a_form_and_first_short_line_is_the_title():
    r = decide(["Reference letter", "This is to confirm something."], [])
    assert r["kind"] == "form" and r["options"]["form"]["title"] == "Reference letter"

def test_empty_file_is_an_error():
    with pytest.raises(ValueError, match="Nothing usable"):
        decide([], [])
