"""Form logic with no screen code."""
import json
from datetime import date
from . import core, sql_box

def standard_form():
    """The usual bank layout: header, addressee, title, text, signature, stamp, footer."""
    fields = []
    def ix(name, default="", kind="text"):
        fields.append(core.FieldDef(id=f"s{len(fields)}", name=name, kind=kind, default=default, required=False))
        return f'<span data-field="{fields[-1].id}">{name}</span>'
    def p(text, align=""):
        return f'<p style="text-align:{align}">{text}</p>' if align else f"<p>{text}</p>"
    header = p("<b>" + ix("Բանկ", "«Բանկ» ՓԲԸ") + "</b>", "right") + p(ix("Ամսաթիվ", "today", "date"), "right")
    body = (p("Ում՝ " + ix("Հասցեատեր"), "right") + '<h2 style="text-align:center">Տեղեկանք</h2>'
            + p("Տրվում է " + ix("Հաճախորդ") + "-ին այն մասին, որ նրա հաշվեհամարն է " + ix("Հաշվեհամար") + "։")
            + p("<br>") + p(ix("Պաշտոն", "Տնօրեն") + " ______________ " + ix("Ստորագրող")) + p("Կ.Տ.", "right"))
    footer = p(ix("Հասցե", "ք. Երևան") + " · " + ix("Հեռախոս"), "center")
    return core.Template(name="Նոր տեղեկանք", header=header, html=body, footer=footer, fields=fields)

def value_of(f, by_name):
    if f.source == "sql":
        cols, found = sql_box.run(f.sql, by_name)
        if f.kind == "table":
            return {"columns": cols, "rows": found}
        choices = [str(r[0]) for r in found if r[0] is not None]
        return choices[0] if len(choices) == 1 else f.default if f.default in choices else ""
    if f.kind == "table":
        return {"columns": f.columns, "rows": f.rows}
    if f.kind == "date" and f.default:
        try:
            return date.today() if f.default == "today" else date.fromisoformat(f.default)
        except ValueError:
            return f.default
    return f.default

def index_codes(names: list[str]) -> dict[str, int]:
    """Every index name gets a number once and keeps it."""
    path = core.STORE.parent / "codes.json"
    codes = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    fresh = [n for n in dict.fromkeys(names) if n not in codes]
    if fresh:
        for n in fresh:
            codes[n] = max(codes.values(), default=0) + 1
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(codes, ensure_ascii=False), encoding="utf-8")
    return codes