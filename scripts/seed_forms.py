"""
seed_forms.py
Makes the two starter forms: "account_statement" and "balance_certificate".
Safe to run again: a form that already exists is left alone.
Run: python -m scripts.seed_forms
"""

import service
from form_store import form_exists

FORMS = {
    "balance_certificate": {
        "title": "Balance certificate",
        "inputs": ["customer", "date"],
        "query": "balance_on_date",
        "paragraphs": [
            "This is to certify that {{first_name}} {{surname}} is a customer of {{company_name}}.",
            "The account balance on {{as_of}} is {{balance}} AMD.",
            "This certificate is issued upon the customer's request.",
        ],
    },
    "account_statement": {
        "title": "Account statement",
        "inputs": ["customer", "dates", "filters"],
        "query": "tx_between",
        "info_lines": [
            "Customer: {{first_name}} {{surname}}",
            "Period: {{date_from}} - {{date_to}}",
        ],
        "columns": [
            {"field": "tx_date", "label": "Date", "type": "date", "width": 1},
            {"field": "tx_type", "label": "Type", "type": "text", "width": 1},
            {"field": "amount", "label": "Amount", "type": "money", "align": "right", "width": 1},
            {"field": "description", "label": "Description", "type": "text", "width": 3},
        ],
        "empty_text": "No transactions in this period.",
    },
}


def main():
    for name, definition in FORMS.items():
        if form_exists(name):
            print("'" + name + "' already exists, nothing done")
            continue
        version = service.save_new_form_version(name, definition, "seed")
        print("Saved '" + name + "' version " + str(version))


if __name__ == "__main__":
    main()
    