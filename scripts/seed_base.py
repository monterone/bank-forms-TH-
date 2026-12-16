"""
seed_base.py
Makes the ready-made base form "bank_base" (the bank's look: header, footer, table style).
Other forms follow it ("Base form" in the New form popup, or when importing an RTF).
Safe to run again: it does nothing if bank_base already exists.
Run: python -m scripts.seed_base
"""

import service
from form_store import form_exists

NAME = "bank_base"

DEFINITION = {
    "title": "Bank base form",
    "inputs": ["customer"],
    "query": "customer_get",
    "show_table": True,
    "header": {"right_lines": ["Date: {{current_date}}", "Place: Yerevan"]},
    "footer": {"signer": "Authorized signature"},
    "table_style": {"header_color": "#1F4E8C", "header_text_color": "#FFFFFF",
                    "font_size": 9, "zebra": True, "lines": "rows"},
    "paragraphs": ["Change the look of every form that follows this one by saving a new version of it."],
}

def main():
    if form_exists(NAME):
        print("'" + NAME + "' already exists, nothing done")
        return
    version = service.save_new_form_version(NAME, DEFINITION, "seed")
    print("Saved '" + NAME + "' version " + str(version))

if __name__ == "__main__":
    main()
