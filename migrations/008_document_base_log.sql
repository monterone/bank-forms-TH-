-- 008: an issued document also records which base form (and which version of it) it followed.
-- NULL = the form had no base (also all documents issued before this change).
ALTER TABLE document_log
    ADD COLUMN IF NOT EXISTS base_name    TEXT,
    ADD COLUMN IF NOT EXISTS base_version INTEGER;

-- keep created_at the last column (house rule); done here, before view 009 exists
SELECT move_column_last('document_log', 'created_at');
