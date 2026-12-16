-- bank-forms: full schema of an empty database (made with pg_dump --schema-only --no-owner on 2026-12-14).
-- Used by scripts/init_db.py to build a database from scratch (for tests or a fresh install).
-- It already contains everything the files in migrations/ do, so init_db.py marks them as applied.
-- After you add a migration, run scripts/migrate.py on your real database as before; to refresh
-- this file, run pg_dump --schema-only --no-owner again and delete the \restrict, \unrestrict
-- and "SET transaction_timeout" lines.
--
-- PostgreSQL database dump
--


-- Dumped from database version 17.11 (Debian 17.11-1.pgdg13+2)
-- Dumped by pg_dump version 17.11 (Debian 17.11-1.pgdg13+2)

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: pg_trgm; Type: EXTENSION; Schema: -; Owner: -
--

CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA public;


--
-- Name: EXTENSION pg_trgm; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON EXTENSION pg_trgm IS 'text similarity measurement and index searching based on trigrams';


--
-- Name: create_form_version(text, jsonb); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.create_form_version(p_name text, p_definition jsonb) RETURNS integer
    LANGUAGE plpgsql
    AS $_$
DECLARE
    v_version INTEGER;
BEGIN
    IF p_name !~ '^[a-z0-9_]+$' THEN
        RAISE EXCEPTION 'Form name: only a-z, 0-9 and _';
    END IF;
    IF NOT (p_definition ? 'title' AND p_definition ? 'inputs' AND p_definition ? 'query') THEN
        RAISE EXCEPTION 'A form needs title, inputs and query';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtext(p_name));
    SELECT coalesce(max(version), 0) + 1 INTO v_version
    FROM document_templates WHERE name = p_name;
    INSERT INTO document_templates (name, version, definition)
    VALUES (p_name, v_version, p_definition);
    RETURN v_version;
END;
$_$;


--
-- Name: fix_dates_last(text[]); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.fix_dates_last(p_names text[] DEFAULT ARRAY['created_at'::text, 'tx_date'::text, 'applied_at'::text]) RETURNS integer
    LANGUAGE plpgsql
    AS $$
DECLARE
    r RECORD; v_moved INTEGER := 0;
BEGIN
    FOR r IN
        SELECT c.relname AS tbl, a.attname AS col
          FROM pg_class c
          JOIN pg_namespace n ON n.oid = c.relnamespace
          JOIN pg_attribute a ON a.attrelid = c.oid
         WHERE n.nspname = 'public' AND c.relkind = 'r'
           AND a.attname = ANY(p_names) AND a.attnum > 0 AND NOT a.attisdropped
    LOOP
        IF move_column_last(r.tbl, r.col) THEN v_moved := v_moved + 1; END IF;
    END LOOP;
    RETURN v_moved;
END;
$$;


--
-- Name: move_column_last(text, text); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.move_column_last(p_table text, p_column text) RETURNS boolean
    LANGUAGE plpgsql
    AS $$
DECLARE
    v_oid OID; v_type TEXT; v_default TEXT; v_notnull BOOLEAN; v_pos INTEGER; v_last INTEGER;
    v_stmt TEXT; v_keep TEXT[] := '{}';
BEGIN
    v_oid := to_regclass(quote_ident(p_table));
    IF v_oid IS NULL THEN RETURN FALSE; END IF;
    SELECT format_type(a.atttypid, a.atttypmod), pg_get_expr(d.adbin, d.adrelid), a.attnotnull, a.attnum
      INTO v_type, v_default, v_notnull, v_pos
      FROM pg_attribute a
      LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
     WHERE a.attrelid = v_oid AND a.attname = p_column AND NOT a.attisdropped;
    IF v_pos IS NULL THEN RETURN FALSE; END IF;
    SELECT max(attnum) INTO v_last FROM pg_attribute
     WHERE attrelid = v_oid AND attnum > 0 AND NOT attisdropped;
    IF v_pos = v_last THEN RETURN FALSE; END IF;                          -- already last
    IF EXISTS (SELECT 1 FROM pg_constraint
                WHERE conrelid = v_oid AND contype IN ('p', 'f') AND v_pos = ANY(conkey)) THEN
        RETURN FALSE;                                                      -- key columns stay
    END IF;

    -- remember what uses the column, so it can be created again afterwards
    FOR v_stmt IN
        SELECT format('ALTER TABLE %s ADD CONSTRAINT %I %s', v_oid::regclass, conname, pg_get_constraintdef(oid))
          FROM pg_constraint WHERE conrelid = v_oid AND contype IN ('c', 'u') AND v_pos = ANY(conkey)
    LOOP v_keep := v_keep || v_stmt; END LOOP;
    FOR v_stmt IN
        SELECT pg_get_indexdef(i.indexrelid) FROM pg_index i
         WHERE i.indrelid = v_oid AND v_pos = ANY(i.indkey::int2[]) AND NOT i.indisprimary
           AND NOT EXISTS (SELECT 1 FROM pg_constraint k WHERE k.conindid = i.indexrelid)
    LOOP v_keep := v_keep || v_stmt; END LOOP;

    EXECUTE format('ALTER TABLE %I ADD COLUMN %I %s', p_table, p_column || '__new', v_type);
    EXECUTE format('UPDATE %I SET %I = %I', p_table, p_column || '__new', p_column);
    EXECUTE format('ALTER TABLE %I DROP COLUMN %I', p_table, p_column);
    EXECUTE format('ALTER TABLE %I RENAME COLUMN %I TO %I', p_table, p_column || '__new', p_column);
    IF v_default IS NOT NULL THEN
        EXECUTE format('ALTER TABLE %I ALTER COLUMN %I SET DEFAULT %s', p_table, p_column, v_default);
    END IF;
    IF v_notnull THEN
        EXECUTE format('ALTER TABLE %I ALTER COLUMN %I SET NOT NULL', p_table, p_column);
    END IF;
    FOREACH v_stmt IN ARRAY v_keep LOOP EXECUTE v_stmt; END LOOP;
    RETURN TRUE;
END;
$$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: audit_log; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_log (
    id bigint NOT NULL,
    username text NOT NULL,
    action text NOT NULL,
    customer_id integer,
    detail text,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: audit_log_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.audit_log_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: audit_log_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.audit_log_id_seq OWNED BY public.audit_log.id;


--
-- Name: companies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.companies (
    company_id integer NOT NULL,
    name text NOT NULL,
    logo text,
    sort_order integer DEFAULT 100 NOT NULL,
    logo_data bytea
);


--
-- Name: companies_company_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.companies_company_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: companies_company_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.companies_company_id_seq OWNED BY public.companies.company_id;


--
-- Name: custom_rows; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.custom_rows (
    row_id bigint NOT NULL,
    table_id integer NOT NULL,
    data jsonb NOT NULL,
    created_by text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: custom_rows_row_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.custom_rows_row_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: custom_rows_row_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.custom_rows_row_id_seq OWNED BY public.custom_rows.row_id;


--
-- Name: custom_tables; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.custom_tables (
    table_id integer NOT NULL,
    name text NOT NULL,
    title text NOT NULL,
    description text,
    columns jsonb NOT NULL,
    created_by text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT custom_tables_name_check CHECK ((name ~ '^[a-z0-9_]+$'::text))
);


--
-- Name: custom_tables_table_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.custom_tables_table_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: custom_tables_table_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.custom_tables_table_id_seq OWNED BY public.custom_tables.table_id;


--
-- Name: customers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.customers (
    customer_id integer NOT NULL,
    first_name text NOT NULL,
    surname text NOT NULL,
    company_id integer
);


--
-- Name: customers_v2; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.customers_v2 (
    customer_id integer NOT NULL,
    first_name text NOT NULL,
    surname text NOT NULL,
    phone text,
    email text,
    passport_no text,
    birth_date date,
    address text,
    created_at timestamp without time zone DEFAULT now()
);


--
-- Name: customers_v2_customer_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.customers_v2_customer_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: customers_v2_customer_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.customers_v2_customer_id_seq OWNED BY public.customers_v2.customer_id;


--
-- Name: doc_counter; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.doc_counter (
    year integer NOT NULL,
    last integer NOT NULL
);


--
-- Name: doc_no_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.doc_no_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: document_files; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.document_files (
    doc_no text NOT NULL,
    fmt text NOT NULL,
    data bytea NOT NULL
);


--
-- Name: document_log; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.document_log (
    id integer NOT NULL,
    doc_no text NOT NULL,
    form_name text NOT NULL,
    customer_id integer,
    params jsonb,
    form_version integer,
    issued_by text,
    base_name text,
    base_version integer,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: document_log_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.document_log_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: document_log_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.document_log_id_seq OWNED BY public.document_log.id;


--
-- Name: document_templates; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.document_templates (
    name text NOT NULL,
    version integer NOT NULL,
    definition jsonb NOT NULL,
    CONSTRAINT name_format CHECK (((name ~ '^[a-z0-9_]+$'::text) AND (version > 0)))
);


--
-- Name: rtf_imports; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.rtf_imports (
    import_id bigint NOT NULL,
    filename text NOT NULL,
    kind text NOT NULL,
    target text NOT NULL,
    data bytea NOT NULL,
    created_by text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT rtf_imports_kind_check CHECK ((kind = ANY (ARRAY['table'::text, 'row'::text, 'form'::text])))
);


--
-- Name: rtf_imports_import_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.rtf_imports_import_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: rtf_imports_import_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.rtf_imports_import_id_seq OWNED BY public.rtf_imports.import_id;


--
-- Name: schema_migrations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.schema_migrations (
    name text NOT NULL,
    applied_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: transactions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.transactions (
    tx_id text NOT NULL,
    customer_id integer NOT NULL,
    tx_type text NOT NULL,
    amount numeric(20,2) NOT NULL,
    description text,
    tx_date date NOT NULL,
    CONSTRAINT chk_tx_amount CHECK ((amount >= (0)::numeric)),
    CONSTRAINT chk_tx_type CHECK ((tx_type = ANY (ARRAY['deposit'::text, 'withdrawal'::text, 'transfer'::text, 'payment'::text])))
);


--
-- Name: users; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.users (
    user_id integer NOT NULL,
    username text NOT NULL,
    password_hash text NOT NULL,
    role text NOT NULL,
    CONSTRAINT users_role_check CHECK ((role = ANY (ARRAY['clerk'::text, 'admin'::text])))
);


--
-- Name: users1; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.users1 (
    id integer NOT NULL,
    name character varying(100) NOT NULL,
    created_at timestamp without time zone DEFAULT CURRENT_TIMESTAMP
);


--
-- Name: users1_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.users1_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: users1_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.users1_id_seq OWNED BY public.users1.id;


--
-- Name: users_user_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.users_user_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: users_user_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.users_user_id_seq OWNED BY public.users.user_id;


--
-- Name: audit_log id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_log ALTER COLUMN id SET DEFAULT nextval('public.audit_log_id_seq'::regclass);


--
-- Name: companies company_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.companies ALTER COLUMN company_id SET DEFAULT nextval('public.companies_company_id_seq'::regclass);


--
-- Name: custom_rows row_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_rows ALTER COLUMN row_id SET DEFAULT nextval('public.custom_rows_row_id_seq'::regclass);


--
-- Name: custom_tables table_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_tables ALTER COLUMN table_id SET DEFAULT nextval('public.custom_tables_table_id_seq'::regclass);


--
-- Name: customers_v2 customer_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.customers_v2 ALTER COLUMN customer_id SET DEFAULT nextval('public.customers_v2_customer_id_seq'::regclass);


--
-- Name: document_log id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_log ALTER COLUMN id SET DEFAULT nextval('public.document_log_id_seq'::regclass);


--
-- Name: rtf_imports import_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rtf_imports ALTER COLUMN import_id SET DEFAULT nextval('public.rtf_imports_import_id_seq'::regclass);


--
-- Name: users user_id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users ALTER COLUMN user_id SET DEFAULT nextval('public.users_user_id_seq'::regclass);


--
-- Name: users1 id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users1 ALTER COLUMN id SET DEFAULT nextval('public.users1_id_seq'::regclass);


--
-- Name: audit_log audit_log_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_log
    ADD CONSTRAINT audit_log_pkey PRIMARY KEY (id);


--
-- Name: companies companies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.companies
    ADD CONSTRAINT companies_pkey PRIMARY KEY (company_id);


--
-- Name: custom_rows custom_rows_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_rows
    ADD CONSTRAINT custom_rows_pkey PRIMARY KEY (row_id);


--
-- Name: custom_tables custom_tables_name_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_tables
    ADD CONSTRAINT custom_tables_name_key UNIQUE (name);


--
-- Name: custom_tables custom_tables_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_tables
    ADD CONSTRAINT custom_tables_pkey PRIMARY KEY (table_id);


--
-- Name: customers customers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.customers
    ADD CONSTRAINT customers_pkey PRIMARY KEY (customer_id);


--
-- Name: customers_v2 customers_v2_passport_no_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.customers_v2
    ADD CONSTRAINT customers_v2_passport_no_key UNIQUE (passport_no);


--
-- Name: customers_v2 customers_v2_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.customers_v2
    ADD CONSTRAINT customers_v2_pkey PRIMARY KEY (customer_id);


--
-- Name: doc_counter doc_counter_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.doc_counter
    ADD CONSTRAINT doc_counter_pkey PRIMARY KEY (year);


--
-- Name: document_files document_files_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_files
    ADD CONSTRAINT document_files_pkey PRIMARY KEY (doc_no, fmt);


--
-- Name: document_log document_log_doc_no_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_log
    ADD CONSTRAINT document_log_doc_no_key UNIQUE (doc_no);


--
-- Name: document_log document_log_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_log
    ADD CONSTRAINT document_log_pkey PRIMARY KEY (id);


--
-- Name: document_templates document_templates_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_templates
    ADD CONSTRAINT document_templates_pkey PRIMARY KEY (name, version);


--
-- Name: rtf_imports rtf_imports_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.rtf_imports
    ADD CONSTRAINT rtf_imports_pkey PRIMARY KEY (import_id);


--
-- Name: schema_migrations schema_migrations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.schema_migrations
    ADD CONSTRAINT schema_migrations_pkey PRIMARY KEY (name);


--
-- Name: transactions transactions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_pkey PRIMARY KEY (tx_id);


--
-- Name: users1 users1_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users1
    ADD CONSTRAINT users1_pkey PRIMARY KEY (id);


--
-- Name: users users_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (user_id);


--
-- Name: users users_username_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_username_key UNIQUE (username);


--
-- Name: idx_audit_customer; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_audit_customer ON public.audit_log USING btree (customer_id);


--
-- Name: idx_custom_rows_table; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_custom_rows_table ON public.custom_rows USING btree (table_id, row_id);


--
-- Name: idx_customers_company; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_customers_company ON public.customers USING btree (company_id, customer_id);


--
-- Name: idx_customers_fullname_trgm; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_customers_fullname_trgm ON public.customers USING gin ((((first_name || ' '::text) || surname)) public.gin_trgm_ops);


--
-- Name: idx_document_log_customer; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_document_log_customer ON public.document_log USING btree (customer_id);


--
-- Name: idx_rtf_imports_target; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_rtf_imports_target ON public.rtf_imports USING btree (target, import_id);


--
-- Name: idx_transactions_customer; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_transactions_customer ON public.transactions USING btree (customer_id, tx_date);


--
-- Name: custom_rows custom_rows_table_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.custom_rows
    ADD CONSTRAINT custom_rows_table_id_fkey FOREIGN KEY (table_id) REFERENCES public.custom_tables(table_id) ON DELETE CASCADE;


--
-- Name: customers customers_company_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.customers
    ADD CONSTRAINT customers_company_id_fkey FOREIGN KEY (company_id) REFERENCES public.companies(company_id);


--
-- Name: document_files document_files_doc_no_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_files
    ADD CONSTRAINT document_files_doc_no_fkey FOREIGN KEY (doc_no) REFERENCES public.document_log(doc_no);


--
-- Name: document_log fk_document_log_customer; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_log
    ADD CONSTRAINT fk_document_log_customer FOREIGN KEY (customer_id) REFERENCES public.customers(customer_id) NOT VALID;


--
-- Name: document_log fk_document_log_form; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_log
    ADD CONSTRAINT fk_document_log_form FOREIGN KEY (form_name, form_version) REFERENCES public.document_templates(name, version) NOT VALID;


--
-- Name: transactions transactions_customer_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES public.customers(customer_id);


--
-- Views (migration 009)
--

-- Every saved form version: which base it follows, and how many documents were issued with it.
CREATE OR REPLACE VIEW public.v_form_versions AS
SELECT t.name,
       t.version,
       t.version = max(t.version) OVER (PARTITION BY t.name) AS is_newest,
       t.definition ->> 'title'   AS title,
       t.definition ->> 'extends' AS base_form,
       t.definition ->> 'query'   AS query,
       (SELECT count(*) FROM public.document_log d
         WHERE d.form_name = t.name AND d.form_version = t.version) AS issued_count
FROM public.document_templates t;

-- Every issued document with its customer, company, form, base and the formats that were saved.
CREATE OR REPLACE VIEW public.v_issued_documents AS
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
          FROM public.document_files f WHERE f.doc_no = d.doc_no) AS formats
FROM public.document_log d
LEFT JOIN public.customers c  ON c.customer_id = d.customer_id
LEFT JOIN public.companies co ON co.company_id = c.company_id;


--
-- PostgreSQL database dump complete
--


