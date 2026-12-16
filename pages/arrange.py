"""
pages/arrange.py
Arrange page (admin only): drag the lines, {{fields}}, the table and its columns
of a form into a new order. Saving adds a new version; old versions stay.
Needs streamlit-sortables.
"""

# ============================================================
# 1. IMPORTS AND CONSTANTS
# ============================================================

import streamlit as st
from streamlit_sortables import sort_items

from form_store import find_forms, list_versions, load_form
from service import save_new_form_version
from ui import require_login, show_error

# fields that can be dragged onto a page; the form's query must return them
FIELDS = ["first_name", "surname", "company_name", "current_date",
          "birth_date", "phone", "email", "address"]
TABLE = "{{table}}"

# ============================================================
# 2. BLOCKS (label shown on screen -> the real line or column)
# ============================================================

def page_blocks(form):
    """The lines of the page, numbered so that two equal lines stay different."""
    lines = list(form.get("paragraphs", []))
    if form.get("columns") and TABLE not in lines:
        lines.append(TABLE)                     # without the marker the table is below the text
    return {str(i + 1) + ". " + line: line for i, line in enumerate(lines)}

def field_blocks():
    return {"+ {{" + name + "}}": "{{" + name + "}}" for name in FIELDS}

def column_blocks(form):
    return {str(i + 1) + ". " + c["label"]: c for i, c in enumerate(form.get("columns", []))}

# ============================================================
# 3. PAGE
# ============================================================

def arrange(user, name):
    version = list_versions(name)[0]
    form = load_form(name, version)
    tag = name + "_" + str(version)

    page = page_blocks(form)
    fields = field_blocks()
    blocks = {**page, **fields}

    st.markdown("**Text, fields and table** – drag up and down, or drag a field onto the page")
    result = sort_items([{"header": "Page (top to bottom)", "items": list(page)},
                         {"header": "Not on the page", "items": list(fields)}],
                        multi_containers=True, direction="vertical", key="page_" + tag)
    new_lines = [blocks[label] for label in result[0]["items"]]

    columns = column_blocks(form)
    new_columns = []
    if columns:
        st.markdown("**Table columns** – drag left and right")
        order = sort_items(list(columns), key="cols_" + tag)
        new_columns = [columns[label] for label in order]

    if st.button("Save as new version"):
        new_def = dict(form)
        new_def["paragraphs"] = new_lines
        if columns:
            new_def["columns"] = new_columns
        new_version = save_new_form_version(name, new_def, user["name"])
        st.session_state["arranged_msg"] = "Saved " + name + " as version " + str(new_version)
        st.rerun()

def main():
    st.set_page_config(page_title="Arrange", page_icon="📄")
    user = require_login()
    st.title("Arrange a form")
    if user["role"] != "admin":
        st.info("Only admins can change forms.")
        return
    msg = st.session_state.pop("arranged_msg", None)
    if msg:
        st.success(msg)
    try:
        name = st.selectbox("Form", find_forms("", 5000), index=None,
                            placeholder="Type a form name")
        if name:
            arrange(user, name)
    except ValueError as e:
        st.warning(str(e))
    except Exception as e:
        show_error("Could not arrange the form.", e)

main()