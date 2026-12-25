import io
import re
from html.parser import HTMLParser
from pathlib import Path
from docx import Document
from fpdf import FPDF

FONTS = Path(__file__).parents[1] / "fonts"

class Blocks(HTMLParser):
    """Turns editor HTML into paragraphs: (tag, align, [(text, styles)], table row)."""
    def __init__(self):
        super().__init__()
        self.out, self.style, self.row, self.lst = [], [], None, "ul"
        self.new()
    def new(self, tag="p", align="left"):
        self.cur = [tag, align, [], self.row]
        self.out.append(self.cur)
    def handle_starttag(self, tag, attrs):
        m = re.search(r"text-align:\s*(\w+)", dict(attrs).get("style") or "")
        if tag == "tr":
            self.row = object()
        elif tag in ("ul", "ol"):
            self.lst = tag
        elif tag in ("p", "div", "h1", "h2", "li", "td"):
            self.new(self.lst if tag == "li" else tag, m[1] if m else "left")
        elif tag == "br":
            self.cur[2].append(("\n", set()))
        else:
            self.style.append({"strong": "b", "em": "i"}.get(tag, tag))
    def handle_endtag(self, tag):
        if tag == "tr":
            self.row = None
        elif tag in ("b", "strong", "i", "em", "u") and self.style:
            self.style.pop()
        elif tag in ("p", "div", "h1", "h2", "li", "table"):
            self.new()
    def handle_data(self, data):
        self.cur[2].append((data, set(self.style)))

def blocks(doc: str) -> list:
    p = Blocks()
    p.feed(doc)
    return [b for b in p.out if b[3] or any(t.strip() for t, _ in b[2])]

def docx(doc: str, header: str = "", footer: str = "") -> bytes:
    d, rows, table = Document(), {}, None
    for part, box in ((header, d.sections[0].header), (footer, d.sections[0].footer)):
        for n, (tag, align, runs, row) in enumerate(blocks(part)):
            p = box.paragraphs[0] if n == 0 else box.add_paragraph()
            p.alignment = {"left": 0, "center": 1, "right": 2, "justify": 3}[align]
            for text, s in runs:
                r = p.add_run(text)
                r.bold, r.italic, r.underline = "b" in s or None, "i" in s or None, "u" in s or None
    names = {"h1": "Heading 1", "h2": "Heading 2", "ul": "List Bullet", "ol": "List Number"}
    parsed = blocks(doc)   # parse once: rows are compared by identity
    for tag, align, runs, row in parsed:
        if row:
            if row not in rows:
                width = sum(1 for b in parsed if b[3] is row)
                if table is None or len(table.columns) != width:
                    table, rows = d.add_table(rows=0, cols=width), {}
                    table.style = "Table Grid"
                rows[row] = iter(table.add_row().cells)
            p = next(rows[row]).paragraphs[0]
        else:
            table, p = None, d.add_paragraph(style=names.get(tag))
        p.alignment = {"left": 0, "center": 1, "right": 2, "justify": 3}[align]
        for text, s in runs:
            r = p.add_run(text)
            r.bold, r.italic, r.underline = "b" in s or None, "i" in s or None, "u" in s or None
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()

def esc(text: str) -> str:
    out = []
    for c in text:
        if c == "\n":
            out.append("\\line ")
        elif c in "\\{}":
            out.append("\\" + c)
        elif ord(c) < 128:
            out.append(c)
        else:
            raw = c.encode("utf-16-le")
            out += [f"\\u{int.from_bytes(raw[i:i+2], 'little', signed=True)}?" for i in range(0, len(raw), 2)]
    return "".join(out)

def paragraphs(doc: str) -> list[str]:
    body, parsed, cells = [], blocks(doc), []
    for i, (tag, align, runs, row) in enumerate(parsed):
        text = "".join("{" + "".join("\\" + ("ul" if k == "u" else k) + " " for k in s if k in "biu") + esc(t) + "}" for t, s in runs)
        size = {"h1": "\\fs36\\b ", "h2": "\\fs30\\b "}.get(tag, "\\fs24 ")
        bullet = "\\bullet  " if tag in ("ul", "ol") else ""
        content = "\\q" + align[0] + " {" + size + bullet + text + "}"
        if not row:
            body.append("\\pard" + content + "\\par")
            continue
        cells.append("\\pard\\intbl" + content + "\\cell")
        if i + 1 == len(parsed) or parsed[i + 1][3] is not row:   # last cell of the row
            line = "\\brdrs\\brdrw10"
            border = f"\\clbrdrt{line}\\clbrdrl{line}\\clbrdrb{line}\\clbrdrr{line}"
            edges = "".join(f"{border}\\cellx{9000 * (n + 1) // len(cells)}" for n in range(len(cells)))
            body.append("\\trowd" + edges + "".join(cells) + "\\row\\pard")
            cells = []
    return body

def rtf(doc: str, header: str = "", footer: str = "") -> bytes:
    body = paragraphs(doc)
    for word, part in (("header", header), ("footer", footer)):
        if part:
            body.insert(0, "{\\" + word + " " + "".join(paragraphs(part)) + "}")
    return ("{\\rtf1\\ansi\\uc1{\\fonttbl{\\f0 Sylfaen;}}\\f0 " + "\n".join(body) + "}").encode("ascii")

class Page(FPDF):
    top = bottom = ""
    def lines(self, part):
        for tag, align, runs, row in blocks(part):
            self.set_font("dv", size=10)
            self.multi_cell(0, 5, "".join(t for t, _ in runs), align=align[0].upper(), new_x="LMARGIN", new_y="NEXT")
    def header(self):
        self.lines(self.top)
        self.set_font("dv", size=12)
    def footer(self):
        self.set_y(-10 - 5 * len(blocks(self.bottom)))
        self.lines(self.bottom)

def pdf(doc: str, header: str = "", footer: str = "") -> bytes:
    p = Page()
    p.top, p.bottom = header, footer
    p.set_auto_page_break(True, 15 + 5 * len(blocks(footer)))
    for style, name in (("", "DejaVuSans"), ("I", "DejaVuSans"), ("B", "DejaVuSans-Bold"), ("BI", "DejaVuSans-Bold")):
        p.add_font("dv", style, FONTS / f"{name}.ttf")
    p.add_page()
    p.set_font("dv", size=12)
    doc = re.sub(r' style="text-align:\s*(\w+);?"', r' align="\1"', doc)
    p.write_html(doc.replace("<table>", '<table border="1" width="100%">'), font_family="dv")
    return bytes(p.output())