-- 010: one official name per piece of information, plus the other names old forms use for it.

CREATE TABLE form_fields (
    name         TEXT PRIMARY KEY,
    query_column TEXT,               -- NULL = not connected to data yet
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE form_field_aliases (
    alias      TEXT PRIMARY KEY,     -- one alias can mean only one field
    field_name TEXT NOT NULL REFERENCES form_fields (name),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);