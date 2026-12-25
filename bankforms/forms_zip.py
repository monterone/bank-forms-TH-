"""A ZIP of old forms (RTF, DOCX, TXT, HTML) -> one HTML file each in storage/inbox."""
import html, io, json, re, zipfile
from pathlib import Path
from docx import Document
from docx.table import Table
from . import core, legacy_rtf, sql_box

INBOX = Path(__file__).parents[1] / "storage" / "inbox"


MIB = 1024 * 1024
MAX_DOCUMENT_BYTES = 50 * MIB
MAX_ARCHIVE_BYTES = 200 * MIB
MAX_ARCHIVE_EXPANDED_BYTES = 200 * MIB
MAX_ARCHIVE_ENTRIES = 3000
FORM_EXTENSIONS = {".rtf", ".docx", ".txt", ".html", ".htm"}


def _check_size(size: int, limit: int) -> None:
    if size > limit:
        raise ValueError(f"File size {size / MIB:.2f} MiB exceeds the {limit / MIB:g} MiB limit")


def upload_files(name: str, data: bytes, extensions: set[str], bad: list[str]):
    """Yield supported documents from one upload; report bad ZIP members individually."""
    ext = Path(name).suffix.lower()
    if ext != ".zip":
        try:
            if ext not in extensions:
                raise ValueError(f"Unsupported file type: {ext or '(none)'}")
            _check_size(len(data), MAX_DOCUMENT_BYTES)
        except ValueError as exc:
            bad.append(f"{name}: {exc}")
        else:
            yield name, data, name
        return

    try:
        _check_size(len(data), MAX_ARCHIVE_BYTES)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ARCHIVE_ENTRIES:
                bad.append(f"{name}: only the first {MAX_ARCHIVE_ENTRIES} ZIP entries will be processed")
            total, supported = 0, 0
            for info in entries[:MAX_ARCHIVE_ENTRIES]:
                if info.is_dir() or Path(info.filename).suffix.lower() not in extensions:
                    continue
                supported += 1
                label = f"{name} / {info.filename}"
                try:
                    _check_size(info.file_size, MAX_DOCUMENT_BYTES)
                    if total + info.file_size > MAX_ARCHIVE_EXPANDED_BYTES:
                        raise ValueError(f"ZIP expanded size exceeds the {MAX_ARCHIVE_EXPANDED_BYTES / MIB:g} MiB limit")
                    total += info.file_size
                    content = archive.read(info)
                    _check_size(len(content), MAX_DOCUMENT_BYTES)
                except Exception as exc:
                    bad.append(f"{label}: {type(exc).__name__}: {exc}")
                    continue
                yield info.filename, content, label
            if not supported:
                bad.append(f"{name}: no supported files found in ZIP")
    except Exception as exc:
        bad.append(f"{name}: {type(exc).__name__}: {exc}")


def docx_html(data: bytes) -> str:
    out = ""
    for block in Document(io.BytesIO(data)).iter_inner_content():
        if isinstance(block, Table):
            out += "<table><tbody>" + "".join("<tr>" + "".join(f"<td>{html.escape(legacy_rtf.fix_text(c.text))}</td>" for c in r.cells) + "</tr>" for r in block.rows) + "</tbody></table>"
        else:
            out += f"<p>{html.escape(legacy_rtf.fix_text(block.text))}</p>"
    return out

def to_html(name: str, data: bytes) -> str:
    ext = name.rsplit(".", 1)[-1].lower()
    if ext == "rtf":
        return legacy_rtf.to_html(data)
    if ext == "docx":
        return docx_html(data)
    text = data.decode("utf-8-sig", "replace")
    return text if ext in ("html", "htm") else "".join(f"<p>{html.escape(legacy_rtf.fix_text(l))}</p>" for l in text.splitlines())

def load(data: bytes, filename: str = "forms.zip") -> tuple[int, list[str]]:
    INBOX.mkdir(parents=True, exist_ok=True)
    done, bad, seen = 0, [], known_forms()
    for member_name, content, label in upload_files(filename, data, FORM_EXTENSIONS, bad):
        path = Path(member_name)
        try:
            name = re.sub(r"[^\w -]", "_", path.stem)[:80]
            n = 2
            while (INBOX / f"{name}.html").exists():
                name, n = f"{name.rsplit('_v', 1)[0]}_v{n}", n + 1
            done += keep(name, core.clean(to_html(path.name, content)), seen)
        except Exception as exc:
            bad.append(f"{label}: {type(exc).__name__}: {exc}")
    return done, bad

MARK = re.compile(r"\{\{([^{}]+)\}\}|\b(\d{2}\.\d{2}\.\d{4})\b|\b(\d{10,16})\b")
LABEL = re.compile(r"^([^:՝{}<>\d]{2,40}?)(\s*[:՝]\s*)([^{}<>]{1,80})$")

def auto_index(doc: str):
    """Turns {{names}}, 'Label: value' lines, dates, long numbers and tables into indexes."""
    fields = []

    def chip(name, default="", kind="text", **more):
        base, n = name, 2
        while True:
            old = next((f for f in fields if f.name == name), None)
            if old is None:
                old = core.FieldDef(id=f"a{len(fields)}", name=name, kind=kind, default=default, **more)
                fields.append(old)
            if old.kind == kind and (not default or old.default in ("", default)) and kind != "table":
                old.default = old.default or default
                break
            if kind == "table" and old.rows == more["rows"]:
                break
            name, n = f"{base} {n}", n + 1
        return f'<span data-field="{old.id}">{html.escape(old.name)}</span>'

    def table(m):
        rows = [[html.unescape(re.sub(r"<[^>]+>", "", c)) for c in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)]
                for r in re.findall(r"<tr[^>]*>(.*?)</tr>", m[0], re.S)]
        if not rows:
            return m[0]
        return "<p>" + chip("Աղյուսակ", kind="table", columns=rows[0], rows=rows[1:]) + "</p>"

    def mark(m):
        if m[1]:
            return chip(m[1].strip())
        if m[2]:
            day, month, year = m[2].split(".")
            return chip("Ամսաթիվ", f"{year}-{month}-{day}", "date")
        return chip("Համար", m[3])

    def paragraph(m):
        body = m[2]
        found = LABEL.match(html.unescape(body)) if "<" not in body else None
        if found and len(found[1].split()) <= 3:
            label, sep, value = found.groups()
            if re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", value):
                day, month, year = value.split(".")
                new = chip(label.strip(), f"{year}-{month}-{day}", "date")
            else:
                new = chip(label.strip(), value.strip())
            body = html.escape(label + sep) + new
        else:   # only the text between tags
            body = "".join(x if x.startswith("<") else MARK.sub(mark, x) for x in re.split(r"(<[^>]+>)", body))
        return f"<p{m[1]}>{body}</p>"

    doc = re.sub(r"<p([^>]*)>(.*?)</p>", paragraph, doc, flags=re.S)
    doc = re.sub(r"<table[^>]*>.*?</table>", table, doc, flags=re.S)
    return doc, fields

def ingest(files: list[tuple[str, bytes]]):
    """CSV -> its own table. RTF/DOCX/TXT/HTML -> indexes + one row in form_data. ZIPs are opened."""
    records, lines, tables, bad = [], [], [], []
    seen = known_forms()

    def one(name: str, data: bytes):
        path = Path(name)
        ext = path.suffix.lower()
        if ext == ".csv":
            tables.append(sql_box.add_csv(path.stem, data))
        elif ext in FORM_EXTENSIONS:
            stem = "__".join(re.sub(r"[^\w -]", "_", x) for x in path.with_suffix("").parts)[-80:]
            body = core.clean(to_html(path.name, data))
            keep(stem, body, seen)
            fields = auto_index(body)[1]
            records.append({"file": stem, **{f.name: f.default for f in fields if f.kind != "table"}})
            for f in fields:
                if f.kind == "table":
                    lines.extend({"file": stem, **{c or f"column {i + 1}": v for i, (c, v) in enumerate(zip(f.columns, r))}} for r in f.rows)

    for name, data in files:
        for member_name, content, label in upload_files(name, data, FORM_EXTENSIONS | {".csv"}, bad):
            try:
                one(member_name, content)
            except Exception as exc:
                bad.append(f"{label}: {type(exc).__name__}: {exc}")
    for table, rows in (("form_data", records), ("form_rows", lines)):
        if rows:
            sql_box.upsert(table, rows)
            tables.append(table)
    columns = {c for t in tables if t != "form_rows" for c in sql_box.columns(t)}   # CSV columns are indexes too
    names = sorted(columns - {"file", "id"})
    everyone = records + [{**row, "file": t} for t in dict.fromkeys(tables) if t not in ("form_data", "form_rows", "persons") for row in sql_box.read_all(t)]
    if everyone:
        changed = remember(everyone)
        # Forms without a customer ID, name or account can produce no person rows.
        # In that case upsert leaves the persons table absent on a fresh database.
        if "persons" in sql_box.tables():
            tables.insert(0, "persons")
        if changed:
            bad.append(f"persons: {changed} արժեք փոխվեց նորով (ստուգեք)")
    return tables, len(records), names, bad

# ---- one record per customer, under an ID ----
SAME = {"Հաճախորդ": ("name", "անուն", "հաճախորդ", "full_name"), "Հաշվեհամար": ("account", "հաշվեհամար"), "Հեռախոս": ("phone", "հեռախոս"),
        "Հասցե": ("address", "հասցե", "street_address"), "Գումար": ("amount", "գումար"), "Ամսաթիվ": ("date", "ամսաթիվ"), "ՀՎՀՀ": ("tin", "հվհհ")}

def canon(name: str) -> str:
    return next((main for main, others in SAME.items() if name.casefold() in others), name)

KINDS = (("ՎԱ", ("loan", "վարկ")), ("ՔԱ", ("card", "քարտ")), ("ՓՈ", ("transfer", "փոխանց")), ("ՀՇ", ("account", "statement", "հաշիվ", "հաշվ")))

def kind_of(source: str) -> str:
    """Two Armenian letters from the folder / file name: loans -> ՎԱ. Anything else: ՀՃ (customer)."""
    name = source.casefold().split("__")
    for part in reversed(name):   # the closest folder or file name wins
        for letters, words in KINDS:
            if any(w in part for w in words):
                return letters
    return "ՀՃ"

NO = "Հաճախորդ №"

def remember(records: list[dict]) -> int:
    """One number per customer (0000000001); every record is kind + that number (ՎԱ0000000001).
    Same customer = given ID, else same account, else same name.
    Returns how many old values were replaced by different ones."""
    people = {str(p["id"]): p for p in sql_box.read_all("persons")}
    changed = 0
    for raw in records:
        kind = kind_of(raw.get("file", ""))
        r = {canon(k): str(v).strip() for k, v in raw.items() if k != "file" and v not in (None, "")}
        full = f"{r.pop('first_name', '')} {r.pop('last_name', '')}".strip()
        if full:
            r.setdefault("Հաճախորդ", full)
        given = re.search(r"\d+", r.pop("id", "") or r.pop(NO, ""))
        number = f"{int(given[0]):010d}" if given else None
        for column in ("Հաշվեհամար", "Հաճախորդ"):
            if number is None and r.get(column):
                number = next((p[NO] for p in people.values() if p.get(NO) and p.get(column) == r[column]), None)
        if number is None:
            if not (r.get("Հաճախորդ") or r.get("Հաշվեհամար")):
                continue
            number = f"{max((int(p[NO]) for p in people.values() if p.get(NO)), default=0) + 1:010d}"
        person = people.setdefault(kind + number, {"id": kind + number, NO: number})
        changed += sum(1 for k, v in r.items() if person.get(k) not in (None, "", v))
        person.update(r)
    sql_box.upsert("persons", sorted(people.values(), key=lambda p: (str(p.get(NO)), p["id"])), key="id")
    return changed

def lookup(key: str) -> tuple[dict, set]:
    """'ՎԱ2' = that one record. '2' = everything of customer 2.
    Returns (values, names that differ between the customer's records)."""
    found = re.fullmatch(r"(\D{0,2})(\d+)", key.strip().upper())
    if not found:
        return {}, set()
    letters, number = found[1], f"{int(found[2]):010d}"
    values, differ = {}, set()
    for p in sql_box.read_all("persons"):
        if (p["id"] == letters + number) if letters else (p.get(NO) == number):
            for k, v in p.items():
                if v in (None, "") or k == "id":
                    continue
                if values.setdefault(k, v) != v:
                    differ.add(k)
    return {k: v for k, v in values.items() if k not in differ}, differ

# ---- duplicates: the same writing once the indexes are taken out = the same form ----
GROUPS = INBOX.parent / "groups.json"   # kept form -> all uploaded files that match it

def fingerprint(doc: str, fields) -> str:
    """The form's text without its values. Tables count by their column names."""
    by_id = {f.id: f for f in fields}
    def mark(m):
        f = by_id.get(m[1])
        return " ▦" + "|".join(f.columns) if f and f.kind == "table" else " § "
    text = re.sub(r"<[^>]+>", " ", core.TOKEN.sub(mark, doc))
    return "".join(html.unescape(text).split()).casefold()

def known_forms() -> dict:
    """fingerprint -> name, for every uploaded form already kept."""
    seen = {}
    for p in sorted(INBOX.glob("*.html")):
        seen.setdefault(fingerprint(*auto_index(p.read_text(encoding="utf-8"))), p.stem)
    return seen

def counts() -> dict:
    return json.loads(GROUPS.read_text(encoding="utf-8")) if GROUPS.exists() else {}

def keep(stem: str, body: str, seen: dict) -> bool:
    """Saves the form only if it is new. False = duplicate, only counted."""
    groups = counts()
    mark = fingerprint(*auto_index(body))
    first = seen.setdefault(mark, stem) if mark else stem
    INBOX.mkdir(parents=True, exist_ok=True)
    if first == stem:
        (INBOX / f"{stem}.html").write_text(body, encoding="utf-8")
    groups[first] = sorted({*groups.get(first, [first]), stem})
    GROUPS.write_text(json.dumps(groups, ensure_ascii=False), encoding="utf-8")
    return first == stem
