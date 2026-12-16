"""Base forms ("extends"): the look follows the base, the form's own values win (no database)."""
import pytest

import form_store as fs

STORE = {}

@pytest.fixture(autouse=True)
def fake_store(monkeypatch):
    STORE.clear()
    monkeypatch.setattr(fs, "_load_raw", lambda name, version=None: STORE[name])
    monkeypatch.setattr(fs, "form_exists", lambda name: name in STORE)
    monkeypatch.setattr(fs, "fix", lambda x: x)

BASE = {"title": "Base", "inputs": ["customer"], "query": "customer_get",
        "header": {"company": "{{company_name}}", "slogan": "S", "right_lines": ["a"]},
        "footer": {"signer": "Base"}, "table_style": {"header_color": "#112233", "font_size": 10},
        "show_table": True}

def test_form_without_base_is_unchanged():
    STORE["a"] = dict(BASE)
    assert fs.load_form("a") == BASE

def test_child_gets_look_from_base_and_keeps_its_content():
    STORE["base"] = dict(BASE)
    STORE["kid"] = {"title": "Kid", "inputs": ["customer"], "query": "customer_get", "extends": "base",
                    "paragraphs": ["x"]}
    kid = fs.load_form("kid")
    assert kid["footer"] == {"signer": "Base"} and kid["title"] == "Kid" and kid["paragraphs"] == ["x"]
    assert kid["show_table"] is True

def test_child_values_win_and_dicts_merge_key_by_key():
    STORE["base"] = dict(BASE)
    STORE["kid"] = {"title": "K", "inputs": [], "query": "q", "extends": "base",
                    "footer": {"signer": "Mine"}, "table_style": {"font_size": 12}}
    kid = fs.load_form("kid")
    assert kid["footer"]["signer"] == "Mine"
    assert kid["table_style"] == {"header_color": "#112233", "font_size": 12}

def test_changing_the_base_changes_the_child():
    STORE["base"] = dict(BASE)
    STORE["kid"] = {"title": "K", "inputs": [], "query": "q", "extends": "base"}
    STORE["base"] = {**BASE, "footer": {"signer": "New"}}
    assert fs.load_form("kid")["footer"]["signer"] == "New"

def test_chain_of_bases():
    STORE["root"] = dict(BASE)
    STORE["mid"] = {"title": "M", "inputs": [], "query": "q", "extends": "root", "footer": {"signer": "Mid"}}
    STORE["leaf"] = {"title": "L", "inputs": [], "query": "q", "extends": "mid"}
    leaf = fs.load_form("leaf")
    assert leaf["footer"]["signer"] == "Mid" and leaf["header"]["slogan"] == "S"

def test_circle_is_an_error():
    STORE["a"] = {"title": "A", "inputs": [], "query": "q", "extends": "b"}
    STORE["b"] = {"title": "B", "inputs": [], "query": "q", "extends": "a"}
    with pytest.raises(ValueError, match="circle"):
        fs.load_form("a")

def test_check_base_errors():
    STORE["a"] = dict(BASE)
    with pytest.raises(ValueError, match="own base"):
        fs.check_base("a", "a")
    with pytest.raises(ValueError, match="No base form"):
        fs.check_base("a", "ghost")
    STORE["b"] = {"title": "B", "inputs": [], "query": "q", "extends": "a"}
    with pytest.raises(ValueError, match="circle"):
        fs.check_base("a", "b")

def test_without_inherited_keeps_only_differences():
    STORE["base"] = dict(BASE)
    full = {"title": "K", "inputs": [], "query": "q", "extends": "base", **{k: BASE[k] for k in fs.INHERITED_KEYS}}
    full["footer"] = {"signer": "Mine"}
    slim = fs.without_inherited(full)
    assert slim["footer"] == {"signer": "Mine"}
    assert not {"header", "table_style", "show_table"} & set(slim)

def test_without_inherited_on_plain_form_is_noop():
    d = dict(BASE)
    assert fs.without_inherited(d) is d
