import html, re
from datetime import date, datetime
from pathlib import Path
from typing import Literal
import nh3
from .armenian_encoding import fix
from pydantic import BaseModel, Field as F, field_validator

Kind = Literal["text", "integer", "decimal", "date", "dropdown", "checkbox", "boolean", "multiline", "table"]
STORE = Path(__file__).parents[1] / "storage" / "templates"
TOKEN = re.compile(r'<span data-field="(\w+)"[^>]*>.*?</span>', re.S)
BLOCKS = {"p", "div", "h1", "h2", "li"}

class FieldDef(BaseModel):
    id: str = F(pattern=r"^\w+$")
    name: str
    kind: Kind = "text"
    required: bool = True
    options: list[str] = []
    default: str = ""
    pattern: str = ""
    source: Literal["manual", "sql"] = "manual"
    sql: str = ""
    columns: list[str] = []
    rows: list[list[str]] = []

def company_fields() -> list[FieldDef]:
    names = [("Ընկերության անվանումը", "text"), ("ՀՎՀՀ", "text"), ("Հաշվեհամար", "text"),
             ("Գումար", "decimal"), ("Ամսաթիվ", "date")]
    return [FieldDef(id=f"input{i}", name=n, kind=k) for i, (n, k) in enumerate(names, 1)]

class Template(BaseModel):
    name: str = F(pattern=r"^[\w -]+$")
    html: str = "<h2>Տեղեկանք</h2><p>Ընկերության անվանումը՝</p><p>Հաշվեհամարը՝</p>"
    header: str = ""
    footer: str = ""
    fields: list[FieldDef] = F(default_factory=lambda: company_fields())

    @field_validator("html", "header", "footer")
    @classmethod
    def safe(cls, v: str) -> str:
        return clean(v)

def clean(raw: str) -> str:
    raw = re.sub(r">([^<]+)<", lambda m: ">" + fix(m[1]) + "<", raw)
    attrs = {tag: {"style"} for tag in BLOCKS} | {"span": {"data-field"}}
    return nh3.clean(raw, tags=BLOCKS | {"span", "b", "strong", "i", "em", "u", "br", "ul", "ol", "table", "tbody", "tr", "td"},
                     attributes=attrs, filter_style_properties={"text-align"})

def used(doc: str) -> set[str]:
    return set(TOKEN.findall(doc))

def render(doc: str, values: dict) -> str:
    def show(m: re.Match) -> str:
        v = values.get(m[1])
        if isinstance(v, dict):   # a table index
            head = "".join(f"<td><b>{html.escape(str(c))}</b></td>" for c in v["columns"])
            body = "".join("<tr>" + "".join(f"<td>{html.escape(fix('' if c is None else str(c)))}</td>" for c in r) + "</tr>" for r in v["rows"])
            return f"</p><table><tbody><tr>{head}</tr>{body}</tbody></table><p>" if head else ""
        if v is None or v == "":
            return "__________"
        if isinstance(v, bool):
            v = "Այո" if v else "Ոչ"
        elif isinstance(v, date):
            v = v.strftime("%d.%m.%Y")
        return html.escape(fix(str(v))).replace("\n", "<br>")
    return TOKEN.sub(show, clean(doc)).replace("<p></p>", "")

def keep_copy(name: str) -> None:
    """Copy the saved form to storage/backup before it is overwritten or deleted."""
    path = STORE / f"{name}.json"
    if path.exists():
        backup = STORE.parent / "backup" / "forms"
        backup.mkdir(parents=True, exist_ok=True)
        (backup / f"{name}_{datetime.now():%Y%m%d_%H%M%S_%f}.json").write_bytes(path.read_bytes())

def save(t: Template) -> None:
    STORE.mkdir(parents=True, exist_ok=True)
    keep_copy(t.name)
    (STORE / f"{t.name}.json").write_text(t.model_dump_json(indent=2), encoding="utf-8")

def load(name: str) -> Template:
    return Template.model_validate_json((STORE / f"{name}.json").read_text(encoding="utf-8"))