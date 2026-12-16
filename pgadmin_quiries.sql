-- pgAdmin queries for the bank_forms database. Plain SQL, no parameters:
-- open Query Tool, paste ONE query, press F5. (Read-only: nothing here changes data.)

-- 1. Row count of every table
SELECT relname AS table_name, n_live_tup AS approx_rows
FROM pg_stat_user_tables
ORDER BY relname;

-- 2. All forms and versions: which base each follows, how many documents each issued
SELECT * FROM v_form_versions ORDER BY name, version DESC;

-- 3. Newest version of every form (the one the app uses)
SELECT name, version, title, base_form, issued_count
FROM v_form_versions
WHERE is_newest
ORDER BY name;

-- 4. Issued documents, newest first (customer, company, form + version, base + version, saved formats)
SELECT * FROM v_issued_documents ORDER BY created_at DESC LIMIT 50;

-- 5. Documents issued per form
SELECT form_name, count(*) AS documents, max(created_at) AS last_issued
FROM document_log
GROUP BY form_name
ORDER BY documents DESC;

-- 6. Companies: customers, transactions and total amount
SELECT co.name AS company,
       count(DISTINCT c.customer_id) AS customers,
       count(t.tx_id)                AS transactions,
       coalesce(sum(t.amount), 0)    AS total_amount
FROM companies co
LEFT JOIN customers c    ON c.company_id = co.company_id
LEFT JOIN transactions t ON t.customer_id = c.customer_id
GROUP BY co.company_id, co.name, co.sort_order
ORDER BY co.sort_order, co.name;

-- 7. Balance of every customer (deposit = credit, everything else = debit)
SELECT c.customer_id,
       c.first_name || ' ' || c.surname AS customer,
       co.name AS company,
       coalesce(sum(CASE WHEN t.tx_type = 'deposit' THEN t.amount ELSE -t.amount END), 0) AS balance
FROM customers c
LEFT JOIN companies co   ON co.company_id = c.company_id
LEFT JOIN transactions t ON t.customer_id = c.customer_id
GROUP BY c.customer_id, c.first_name, c.surname, co.name
ORDER BY balance DESC;

-- 8. Audit log: who did what (newest first)
SELECT created_at, username, action, customer_id, detail
FROM audit_log
ORDER BY id DESC
LIMIT 100;

-- 9. Document numbers have no gaps (a row here would mean a gap in the document log)
SELECT n AS missing_number
FROM generate_series(1, (SELECT count(*) FROM document_log)::int) AS n
WHERE NOT EXISTS (
    SELECT 1 FROM document_log d WHERE right(d.doc_no, 6)::int = n
);

-- 10. Tables made by users on the Tables page, and original RTF files kept
SELECT t.name, t.title, (SELECT count(*) FROM custom_rows r WHERE r.table_id = t.table_id) AS rows
FROM custom_tables t
ORDER BY t.name;
SELECT import_id, filename, kind, target, created_by, created_at
FROM rtf_imports
ORDER BY import_id DESC;
    