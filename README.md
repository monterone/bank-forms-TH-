# bank-forms

```
bank-forms/
├── app.py                  the screen (start here)
├── bankforms/              the logic
│   ├── core.py             what a form is: saving, opening, showing
│   ├── forms_zip.py        importing old forms, customer lookup
│   ├── legacy_rtf.py       reading RTF files
│   ├── armenian_encoding.py   old Armenian fonts -> Unicode
│   ├── exports.py          making DOCX, RTF and PDF
│   ├── sql_box.py          the data and read-only SQL
│   ├── i18n.py             Armenian / English screen text
│   └── oracle/             bank database tools (not connected to the screen yet)
│       ├── mapping.py      matches table columns to form fields
│       └── procedure.py    calls a report procedure
├── components/
│   └── rich_text_editor/   the drag-and-drop editor
├── fonts/                  fonts for PDF
├── tests/                  automatic checks
├── reports.example.json    sample list of Oracle reports
├── pyproject.toml          needed packages
└── uv.lock                 their exact versions
```

`storage/` appears on first run. It holds your forms and data and is never put in git.

Author: Tig, 2026

## Start
    pip install uv
    uv run streamlit run app.py

The first run installs everything.

## Use
Import old RTF/DOCX forms, place fields, fill them, export to DOCX, RTF or PDF.
Switch Armenian / English at the top of the sidebar.

## Tests
    uv run pytest

## Oracle (optional)
    cp reports.example.json reports.json      # then fill in the real reports
    uv run --with oracledb python -m bankforms.oracle.procedure

Set `ORACLE_DSN` and `ORACLE_USER` first. Use a read-only login on a test database.
`reports.json` stays out of git.