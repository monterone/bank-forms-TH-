SELECT t.name,
       count(*)                                   AS versions,
       bool_or(t.definition ? 'extends')          AS has_base,
       coalesce((SELECT count(*) FROM document_log d WHERE d.form_name = t.name), 0) AS issued,
       array_remove(array_agg(DISTINCT t.definition ->> 'extends'), NULL) AS bases
FROM document_templates t
GROUP BY t.name
ORDER BY t.name
