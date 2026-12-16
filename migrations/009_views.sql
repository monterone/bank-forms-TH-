-- 009: two read-only views for looking at the data in pgAdmin (no app code uses them).
-- Right-click a view > View/Edit Data > All Rows.

-- Every saved form version: which base it follows, and how many documents were issued with it.
CREATE OR REPLACE VIEW v_form_versions AS
SELECT t.name,
       t.version,
       t.version = max(t.version) OVER (PARTITION BY t.name) AS is_newest,
       t.definition ->> 'title'   AS title,
       t.definition ->> 'extends' AS base_form,
       t.definition ->> 'query'   AS query,
       (SELECT count(*) FROM document_log d
         WHERE d.form_name = t.name AND d.form_version = t.version) AS issued_count
FROM document_templates t;

-- Every issued document with its customer, company, form, base and the formats that were saved.
CREATE OR REPLACE VIEW v_issued_documents AS
SELECT d.doc_no,
       d.created_at,
       d.form_name,
       d.form_version,
       d.base_name,
       d.base_version,
       c.first_name || ' ' || c.surname AS customer,
       co.name                          AS company,
       d.issued_by,
       (SELECT string_agg(f.fmt, ', ' ORDER BY f.fmt)
          FROM document_files f WHERE f.doc_no = d.doc_no) AS formats
FROM document_log d
LEFT JOIN customers c  ON c.customer_id = d.customer_id
LEFT JOIN companies co ON co.company_id = c.company_id;

