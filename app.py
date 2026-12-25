from datetime import date
from pathlib import Path
import json
import re
import time
import streamlit as st
import streamlit.components.v1 as components
from bankforms import core, exports, forms_zip, history, logic, sql_box
from bankforms.i18n import tr

st.set_page_config(page_title=tr("Ձևաթղթերի կառուցիչ"), layout="wide")
st.sidebar.radio("Language", ["Հայերեն", "English"], horizontal=True, key="lang", label_visibility="collapsed")
editor = components.declare_component("rich_text_editor", path=str(Path(__file__).parent / "components" / "rich_text_editor"))
ss = st.session_state
st.html("<style>.block-container{padding-top:4rem;padding-bottom:0}</style>")
KINDS = {"text": tr("Տեքստ"), "integer": tr("Ամբողջ թիվ"), "decimal": tr("Տասնորդական թիվ"), "date": tr("Ամսաթիվ"), "dropdown": tr("Ցանկ"),
         "checkbox": tr("Նշավանդակ"), "boolean": tr("Այո/Ոչ"), "multiline": tr("Բազմատող տեքստ"), "table": tr("Աղյուսակ")}

ss.setdefault("upload_n", 0)

def clear_files():
    ss.upload_n += 1   # new upload boxes = empty selection

def clear_data():
    storage = core.STORE.parent
    old = storage / "backup" / time.strftime("cleared_%Y%m%d_%H%M%S")
    old.mkdir(parents=True, exist_ok=True)
    for path in (sql_box.DB, forms_zip.INBOX, forms_zip.GROUPS, storage / "codes.json"):
        if path.exists():
            path.rename(old / path.name)
    ss.pop("added", None)
    ss.upload_n += 1
    ss.sure = False

def open_template(t):
    ss.t, ss.doc = t, ss.get("doc", 0) + 1

if "t" not in ss:
    open_template(core.Template(name="Նոր ձև", html="<p><br></p>", fields=[]))
t = ss.t

@st.cache_resource(max_entries=1)
def all_forms(stamp):
    """Every saved form, read from disk only when a file changed. Read-only: don't edit these objects."""
    forms = []
    for name, _ in stamp:
        try:
            forms.append(core.load(name))
        except ValueError:
            pass
    return forms

def saved_forms():
    return all_forms(tuple(sorted((p.stem, p.stat().st_mtime_ns) for p in core.STORE.glob("*.json"))))

def finder(key):
    """Pick table, columns and filter -> a ready SELECT."""
    a, b = st.columns(2)
    table = a.selectbox(tr("Աղյուսակ"), sql_box.tables(), key=key + "t")
    if not table:
        return ""
    cols = sql_box.columns(table)
    take = b.multiselect(tr("Ինչ վերցնել"), cols, key=key + "c" + table)
    a, b = st.columns(2)
    where = a.selectbox(tr("Զտել ըստ"), cols, index=None, key=key + "w" + table)
    sql = f"SELECT {', '.join(map(sql_box.quote, take)) or '*'} FROM {sql_box.quote(table)}"
    if where:
        names = ["{{" + f.name + "}}" for f in t.fields if f.kind != "table"]
        value = b.selectbox(tr("Արժեքը (գրեք կամ ընտրեք ինդեքս)"), names, index=None, accept_new_options=True, key=key + "v" + table)
        if value:
            literal = value if value in names else "'" + value.replace("'", "''") + "'"
            sql += f" WHERE {sql_box.quote(where)} = {literal}"
    return sql

@st.dialog(tr("Ինդեքս"), width="large")
def panel(f):
    f_name = st.text_input(tr("Անվանումը"), f.name)
    kind = f.kind if f.kind == "table" else st.selectbox(tr("Տեսակը"), list(KINDS)[:-1], list(KINDS).index(f.kind), format_func=KINDS.get)
    source = st.radio(tr("Որտեղից է արժեքը"), ["manual", "sql"], ["manual", "sql"].index(f.source), horizontal=True,
                      format_func={"manual": tr("Ձեռքով"), "sql": "SQL"}.get)
    default, options, sql, columns, rows = f.default, f.options, f.sql, f.columns, f.rows
    if source == "sql":
        key = "sql" + f.id
        ss.setdefault(key, sql)
        with st.expander(tr("Գտնել տվյալը")):
            built = finder("p" + f.id)
            st.button(tr("Օգտագործել այս հարցումը"), on_click=ss.__setitem__, args=(key, built))
        sql = st.text_area("SQL (SELECT)", key=key, height=140, placeholder="SELECT account FROM customers WHERE name = {{Անուն}}")
        st.caption(tr("Աղյուսակներ՝ customers, transactions։ {{ինդեքսի անունը}} = այդ ինդեքսի արժեքը։"))
        if sql.strip():
            try:
                cols, found = sql_box.run(sql, {x.name: x.default for x in t.fields})
                st.dataframe([dict(zip(cols, r)) for r in found])
                if kind != "table" and len(found) > 1:
                    choices = [str(r[0]) for r in found]
                    default = st.selectbox(tr("Ընտրեք արժեքը"), choices, choices.index(default) if default in choices else None) or ""
            except Exception as e:
                st.error(str(e))
    elif kind == "table":
        columns = [c.strip() for c in st.text_input(tr("Սյուները (ստորակետով)"), ", ".join(columns)).split(",") if c.strip()]
        data = [{c: (r[i] if i < len(r) else "") for i, c in enumerate(columns)} for r in rows] or [dict.fromkeys(columns, "")]
        edited = st.data_editor(data, num_rows="dynamic", key=f"rows{f.id}_{len(columns)}")
        rows = [["" if r.get(c) is None else str(r.get(c)) for c in columns] for r in edited]
    elif kind == "dropdown":
        options = [o.strip() for o in st.text_input(tr("Ցանկի արժեքները (ստորակետով)"), ", ".join(options)).split(",") if o.strip()]
        default = st.selectbox(tr("Արժեքը"), options, options.index(default) if default in options else None) or ""
    elif kind in ("checkbox", "boolean"):
        default = "Այո" if st.checkbox(tr("Այո"), default == "Այո") else "Ոչ"
    elif kind == "date":
        if st.checkbox(tr("Միշտ այսօրվա ամսաթիվը"), default == "today"):
            default = "today"
        else:
            try:
                start = date.fromisoformat(default)
            except ValueError:
                start = None
            picked = st.date_input(tr("Արժեքը"), start, format="DD.MM.YYYY")
            default = picked.isoformat() if picked else ""
    elif kind == "multiline":
        default = st.text_area(tr("Արժեքը"), default)
    else:
        default = st.text_input(tr("Արժեքը"), default)
    required = st.checkbox(tr("Պարտադիր"), f.required)
    a, b = st.columns(2)
    if a.button(tr("Պահպանել"), type="primary"):
        f.name, f.kind, f.source, f.required = f_name, kind, source, required
        f.default, f.options, f.sql, f.columns, f.rows = default, options, sql, columns, rows
        st.rerun()
    if b.button(tr("Ջնջել ինդեքսը")):
        t.fields.remove(f)
        for part in ("header", "html", "footer"):
            setattr(t, part, core.TOKEN.sub(lambda m: "" if m[1] == f.id else m[0], getattr(t, part)))
        ss.doc += 1
        st.rerun()

with st.sidebar:
    st.header(tr("Ձևեր"))
    saved = sorted(p.stem for p in core.STORE.glob("*.json"))
    pick = st.selectbox(tr("Պահված ձևանմուշներ"), saved)
    if st.button(tr("Բացել"), disabled=not saved, width="stretch"):
        open_template(core.load(pick))
        st.rerun()
    if st.button(tr("Նոր ստանդարտ ձև"), type="primary", width="stretch"):
        open_template(logic.standard_form())
        st.rerun()
    if st.button(tr("Նոր դատարկ"), width="stretch"):
        open_template(core.Template(name="Նոր ձև", html="<p><br></p>", fields=[]))
        st.rerun()
    with st.expander(tr("Հին ձևերի ներմուծում")):
        folder = st.file_uploader(tr("Ամբողջ թղթապանակ"), type=["zip", "rtf", "docx", "txt", "html", "htm"], accept_multiple_files="directory", key=f"side_folder{ss.upload_n}")
        files = st.file_uploader(tr("Ֆայլեր կամ ZIP"), type=["zip", "rtf", "docx", "txt", "html", "htm"], accept_multiple_files=True, key=f"side_files{ss.upload_n}")
        st.caption(tr("Մեկ ֆայլ՝ մինչև 50 ՄիԲ, ZIP՝ մինչև 200 ՄիԲ։"))
        if len(folder or []) + len(files or []) >= 3:
            st.button(tr("Մաքրել բոլոր ընտրված ֆայլերը"), on_click=clear_files, key="clear_side")
        if (folder or files) and st.button(tr("Բեռնել"), type="primary"):
            done, bad = 0, []
            for item in [*(folder or []), *(files or [])]:
                try:
                    count, failed = forms_zip.load(item.getvalue(), Path(item.name).name)
                    done, bad = done + count, bad + failed
                except Exception as exc:
                    bad.append(f"{item.name}: {type(exc).__name__}: {exc}")
            if done or not bad:
                st.success(tr("Բեռնվեց՝ {}").format(done))
            for problem in bad[:10]:
                st.warning(problem)
        search = st.text_input(tr("Փնտրել ZIP-ի ձևերում"))
        inbox = sorted(p for p in forms_zip.INBOX.glob("*.html") if search.lower() in p.stem.lower())
        folders = sorted({p.stem.rsplit("__", 1)[0] for p in inbox if "__" in p.stem})
        chosen = st.selectbox(tr("Թղթապանակ"), ["Բոլորը", *folders], format_func=lambda x, every=tr("Բոլորը"): every if x == "Բոլորը" else x.replace("__", " / "))
        if chosen != "Բոլորը":
            inbox = [p for p in inbox if p.stem.rsplit("__", 1)[0] == chosen]
        groups = forms_zip.counts()
        inbox.sort(key=lambda p: -len(groups.get(p.stem, [1])))
        st.caption(tr("{} ձև (ցուցադրվում է մինչև 30-ը)").format(len(inbox)))
        one = st.selectbox(tr("Ձևը"), inbox, format_func=lambda p: f'{p.stem.split("__")[-1]} ({len(groups.get(p.stem, [1]))})')
        auto = st.checkbox(tr("Ինդեքսները ստեղծել ավտոմատ"), True)
        if st.button(tr("Բացել որպես նոր ձև"), disabled=not inbox):
            body = one.read_text(encoding="utf-8")
            body, found = forms_zip.auto_index(body) if auto else (body, [])
            open_template(core.Template(name=one.stem, html=body, fields=found))
            st.rerun()
    with st.expander(tr("Կառավարում")):
        st.download_button("Export JSON", t.model_dump_json(indent=2), t.name + ".json", width="stretch")
        sure_delete = st.checkbox(tr("Հաստատում եմ ջնջումը"))
        if st.button(tr("Ջնջել ընտրված ձևանմուշը"), disabled=not (saved and sure_delete), width="stretch"):
            core.keep_copy(pick)
            (core.STORE / f"{pick}.json").unlink(missing_ok=True)
            st.rerun()

design, preview, data = st.tabs([tr("Կառուցում"), tr("Նախադիտում"), tr("Տվյալներ / SQL")])

with design:
    a, b = st.columns([3, 1], vertical_alignment="bottom")
    name = a.text_input(tr("Ձևանմուշի անվանումը"), t.name, key=f"name{ss.doc}")
    save = b.button(tr("Պահպանել"), type="primary", width="stretch")
    a, b = st.columns([3, 1], vertical_alignment="bottom")
    key = a.text_input(tr("Հաճախորդի ID"), placeholder=tr("օր. 1 (ամեն ինչ) կամ ՎԱ1 (միայն վարկը)"), key="person_id").strip().upper()
    if b.button(tr("Լրացնել ID-ով"), width="stretch", disabled=not key):
        person, differ = forms_zip.lookup(key)
        if not person:
            st.error(tr("ID {} չկա։").format(key))
        else:
            missing_here = []
            for f in t.fields:
                if f.kind != "table" and " #" not in f.name:   # "Name #2" stays on customer 2
                    what = f.name
                    value = person.get(what) or person.get(forms_zip.canon(what))
                    f.default, f.source = str(value or ""), "manual"   # never keep another person's value
                    if not value:
                        missing_here.append(f.name)
            st.success(tr("Լրացվեց՝ {}").format(person.get('Հաճախորդ', key)) + (tr("։ Չկա՝ {}").format(', '.join(missing_here)) if missing_here else ""))
    used_names = {f.name for f in t.fields}
    forms = saved_forms()
    others = {f.name: f.model_dump(exclude={"id"}) for form in forms for f in form.fields}   # one index per name
    for table in sql_box.tables():
        if table in ("customers", "transactions", "form_rows"):   # demo data and table lines
            continue
        for col in sql_box.columns(table):
            if col not in ("file", "id") and col not in others:
                others = {col: {"name": col, "kind": "text", "default": "", "source": "manual"}, **others}
    codes = logic.index_codes([*(f.name for f in t.fields), *others])
    uses = {}
    for form in forms:
        for index_name in {f.name for f in form.fields}:   # must not overwrite the form's name
            uses[index_name] = uses.get(index_name, 0) + 1
    def part(name, body, fields):
        return {"name": name, "html": body, "fields": {f.id: f.model_dump() for f in fields}}
    subforms = [part(o.name, o.html, o.fields) for o in forms if o.name != t.name]
    value = editor(lang=ss.lang, uses=uses, codes=codes, html=t.html, header=t.header, footer=t.footer, doc=ss.doc, fields={f.id: f.model_dump() for f in t.fields},
                   library=[v for k, v in others.items() if k not in used_names],
                   forms=subforms, key="editor", default=None)
    if value and value["doc"] == ss.doc:
        t.html, t.header, t.footer = (core.clean(value[k]) for k in ("html", "header", "footer"))
        ids = {f.id for f in t.fields}
        t.fields += [core.FieldDef(**x) for x in value["added"] if x["id"] not in ids]
        event = value.get("open")
        if event and event["n"] != ss.get("event"):
            ss.event = event["n"]
            field = next((f for f in t.fields if f.id == event["id"]), None)
            if field:
                panel(field)
    by_id = []

    def chip(m):
        name = m[1].strip()
        asked = re.fullmatch(r"(.+?)\s*:\s*(\D{0,2}\d+)", name)
        if asked:
            what, key = asked[1].strip(), asked[2].strip().upper()
            if what.isdigit():   # {{4:2}} = index number 4 of person 2
                numbers = json.loads((core.STORE.parent / "codes.json").read_text(encoding="utf-8"))
                what = next((k for k, v in numbers.items() if str(v) == what), what)
            person, differ = forms_zip.lookup(key)
            value = person.get(what) or person.get(forms_zip.canon(what))
            if not value:
                many = what in differ or forms_zip.canon(what) in differ
                st.toast(tr("{key}՝ «{what}» մի քանիսն է, գրեք տեսակը, օր. ՎԱ{key}" if many else "ID {key}՝ «{what}» չկա").format(key=key, what=what))
                return m[0]
            field = core.FieldDef(id=f"i{time.time_ns()}", name=f"{what} #{key}", kind="text", default=str(value))
            t.fields.append(field)
            by_id.append(field)
            return f'<span data-field="{field.id}">{field.name}</span>'
        if name.isdigit():
            return m[0]
        if name.lower() in ("header", "footer", "signature", "stamp", "title", "date", "recipient", "line"):
            return m[0]
        field = next((f for f in t.fields if f.name == name), None)
        if field is None:
            field = core.FieldDef(id=f"i{time.time_ns()}", name=name, kind="text")
            t.fields.append(field)
        return f'<span data-field="{field.id}">{field.name}</span>'
    for part in ("header", "html", "footer"):
        pieces = re.split(r"(<[^>]+>)", getattr(t, part))
        setattr(t, part, "".join(x if x.startswith("<") else re.sub(r"\{\{([^{}<>]+)\}\}", chip, x) for x in pieces))
    if by_id:
        ss.doc += 1   # reload the editor so the value shows
        st.rerun()
    if save:
        try:
            t = ss.t = core.Template(name=name.strip(), html=t.html, header=t.header, footer=t.footer, fields=t.fields)
            placed = core.used(t.header + t.html + t.footer)
            t.fields = [f for f in t.fields if f.id in placed or f.source == "sql"]
            mine = forms_zip.fingerprint(t.header + t.html + t.footer, t.fields)
            same = None
            for other in saved_forms():
                if other.name != t.name and mine and forms_zip.fingerprint(other.header + other.html + other.footer, other.fields) == mine:
                    same = other.name
            if same and ss.get("dup") != t.name:
                ss.dup = t.name
                st.warning(tr("Այս ձևն արդեն կա՝ «{}»։ Եթե հաստատ ուզում եք կրկնօրինակը, նորից սեղմեք «Պահպանել»։").format(same))
                raise LookupError
            core.save(t)
            st.success(tr("Պահպանվեց"))
        except LookupError:
            pass
        except ValueError:
            st.error(tr("Անվանման մեջ օգտագործեք միայն տառեր, թվեր, բացատ, - և _։"))

values, missing, errors, by_name = {}, [], [], {}
active = [f for f in t.fields if f.id in core.used(t.header + t.html + t.footer)]
for f in sorted(active, key=lambda f: f.source == "sql"):   # typed values first, SQL can use them
    try:
        v = logic.value_of(f, by_name)
    except Exception as e:
        errors.append(f"{f.name}: {e}")
        v = None
    values[f.id] = v
    by_name[f.name] = v.isoformat() if isinstance(v, date) else v if not isinstance(v, dict) else None
    if f.required and v in (None, ""):
        missing.append(f.name)
    elif f.pattern and v and not re.fullmatch(f.pattern, str(v)):
        missing.append(f.name + tr(" (սխալ ձևաչափ)"))

with preview:
    for error in errors:
        st.error(error)
    if missing:
        st.warning(tr("Լրացրեք՝ ") + ", ".join(missing))
    head, final, foot = (core.render(x, values) for x in (t.header, t.html, t.footer))
    page = "<hr>".join(x for x in (head, final, foot) if x)
    st.html(page.replace("<table>", '<table border="1" style="border-collapse:collapse;width:100%">'))
    if not missing:
        for col, (ext, make) in zip(st.columns(3), [("docx", exports.docx), ("rtf", exports.rtf), ("pdf", exports.pdf)]):
            # the file is built only when the button is clicked
            col.download_button(ext.upper(), lambda make=make: make(final, head, foot), f"{t.name}.{ext}", on_click="ignore")

    if st.button(tr("Թողարկել փաստաթուղթը"), type="primary", disabled=bool(missing or errors)):
        number = history.issue(t.name, ss.get("person_id", ""), head, final, foot)
        st.success(tr("Թողարկվեց՝ ") + number)

    st.subheader(tr("Թողարկված փաստաթղթեր"))
    issued = history.all_issued()
    if not issued:
        st.caption(tr("Դեռ ոչինչ չի թողարկվել"))
    else:
        st.dataframe([{tr("Համար"): r["number"], tr("Ամսաթիվ"): r["issued_at"], tr("Ձև"): r["form"], tr("Հաճախորդ"): r["customer"]} for r in issued], hide_index=True)
        number = st.selectbox(tr("Ընտրեք փաստաթուղթը"), [r["number"] for r in issued])
        for col, (ext, make) in zip(st.columns(3), [("docx", exports.docx), ("rtf", exports.rtf), ("pdf", exports.pdf)]):
            def build(make=make, number=number):
                doc = history.get(number)
                return make(doc["body"], doc["head"], doc["foot"])
            col.download_button(ext.upper(), build, f"{number}.{ext}", key=f"issued_{ext}", on_click="ignore")

with data:
    st.subheader(tr("Ավելացնել տվյալներ"))
    kinds = ["csv", "rtf", "docx", "txt", "html", "htm", "zip"]
    a, b = st.columns(2)
    in_folder = a.file_uploader(tr("Թղթապանակ"), type=kinds, accept_multiple_files="directory", key=f"data_folder{ss.upload_n}")
    in_files = b.file_uploader(tr("Ֆայլեր (CSV, RTF, ZIP…)"), type=kinds, accept_multiple_files=True, key=f"data_files{ss.upload_n}")
    st.caption(tr("Մեկ ֆայլ՝ մինչև 50 ՄիԲ, ZIP՝ մինչև 200 ՄիԲ։"))
    if len(in_folder or []) + len(in_files or []) >= 3:
        st.button(tr("Մաքրել բոլոր ընտրված ֆայլերը"), on_click=clear_files)
    if st.button(tr("Ավելացնել"), type="primary", disabled=not (in_folder or in_files)):
        ss.pop("added", None)
        try:
            ss.added = forms_zip.ingest([(x.name, x.getvalue()) for x in [*(in_folder or []), *(in_files or [])]])
        except Exception as exc:
            st.error(f"{tr('Չկարդացվեց՝ ')}{type(exc).__name__}: {exc}")
        else:
            st.rerun()
    if "added" in ss:
        new_tables, count, names, bad = ss.added
        # Results can outlive their tables in session state (e.g. after an older import).
        if new_tables:
            available = set(sql_box.tables())
            new_tables = [name for name in new_tables if name in available]
        if new_tables:
            st.success(tr("Ավելացվեց. ձևեր՝ {}, ինդեքսներ՝ {}").format(count, ', '.join(names) or '—'))
        for problem in bad[:10]:
            st.warning(problem)
        for name in dict.fromkeys(new_tables):
            cols, found = sql_box.run(f"SELECT * FROM {sql_box.quote(name)}")
            st.caption(tr("{}: {} տող").format(name, len(found)))
            st.dataframe([dict(zip(cols, r)) for r in found])
    st.subheader(tr("Լրացնել ձևը տվյալներով"))
    wanted = [f for f in t.fields if f.kind != "table" and f.id in core.used(t.header + t.html + t.footer)]
    if not wanted:
        st.info(tr("Նախ բացեք ձև, որտեղ կան ինդեքսներ։"))
    else:
        names = sql_box.tables()
        table = st.selectbox(tr("Աղյուսակ"), names, names.index("form_data") if "form_data" in names else 0, key="fill_table")
        cols, found = sql_box.run(f"SELECT * FROM {sql_box.quote(table)}")
        labels = [f"{i + 1}. " + " | ".join(str(v) for v in r[:4]) for i, r in enumerate(found)]
        picked = st.selectbox(tr("Տողը (ում համար)"), labels, key="fill_row" + table)
        n = labels.index(picked) if picked in labels else None
        same = [("name", "անուն", "հաճախորդ"), ("account", "հաշվեհամար", "հաշիվ"), ("tin", "հվհհ"), ("amount", "գումար"),
                ("date", "ամսաթիվ"), ("phone", "հեռախոս"), ("address", "հասցե"), ("company", "ընկերություն", "ընկերության անվանումը")]

        def guess(name):
            keys = next((g for g in same if name.casefold() in g), (name.casefold(),))
            return next((i for i, c in enumerate(cols) if c.casefold() in keys), None)

        matched = sum(guess(f.name) is not None for f in wanted)
        with st.expander(tr("Գտնվեց {}/{}։ Փոխել, թե որ սյունը ուր գնա").format(matched, len(wanted))):
            picks = {f.id: st.selectbox(f.name, cols, index=guess(f.name), key=f"map{ss.doc}{table}{f.id}") for f in wanted}
        if st.button(tr("Լրացնել ձևը"), type="primary", disabled=n is None):
            row = dict(zip(cols, found[n]))
            for f in wanted:
                if picks[f.id]:
                    f.default, f.source = str(row[picks[f.id]] or ""), "manual"
            st.toast(tr("Լրացվեց՝ տեսեք «Նախադիտում»-ը"))
            st.rerun()
    st.subheader(tr("Գտնել"))
    text = st.text_input(tr("Փնտրել բոլոր աղյուսակներում"), placeholder=tr("անուն, հաշվեհամար, ՀՎՀՀ…"))
    if text:
        hits = list(sql_box.search(text))
        for table, cols, found in hits:
            st.caption(f"{table}: {len(found)}")
            st.dataframe([dict(zip(cols, r)) for r in found])
        if not hits:
            st.info(tr("Ոչինչ չգտնվեց։"))
    st.subheader(tr("Կազմել SQL"))
    built = finder("data")
    if ss.get("built") != built:
        ss.built, ss.query = built, built
    query = st.text_area(tr("SQL (կարող եք փոխել)"), key="query", height=110)
    if query.strip():
        try:
            cols, found = sql_box.run(query, {x.name: x.default for x in t.fields})
            st.caption(tr("Նախադիտում՝ {} տող (առավելագույնը 200)").format(len(found)))
            st.dataframe([dict(zip(cols, r)) for r in found])
        except Exception as e:
            st.error(str(e))
        st.markdown(tr("**Այս SQL-ից ինդեքս սարքել**"))
        st.caption(tr("Գրեք անուն → «Ստեղծել ինդեքս»։ Այն կհայտնվի ձախ ցանկում, և կարող եք քաշել ձևի մեջ։ «Որպես աղյուսակ»՝ եթե ուզում եք բոլոր տողերը։"))
        a, b = st.columns([3, 1], vertical_alignment="bottom")
        new = a.text_input(tr("Նոր ինդեքսի անվանումը"))
        as_table = st.checkbox(tr("Որպես աղյուսակ"))
        if b.button(tr("Ստեղծել ինդեքս"), disabled=not new):
            t.fields.append(core.FieldDef(id=f"i{time.time_ns()}", name=new, kind="table" if as_table else "text", source="sql", sql=query))
            st.toast(tr("Ինդեքսը ձախ ցանկում է՝ քաշեք ձևի մեջ"))
            st.rerun()

    st.divider()
    sure = st.checkbox(tr("Այո, ուզում եմ ջնջել հավաքած տվյալները (պահված ձևանմուշները կմնան)"), key="sure")
    st.button(tr("Մաքրել տվյալների բազան"), disabled=not sure, on_click=clear_data)