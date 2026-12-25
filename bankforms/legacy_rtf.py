"""Old RTF reader taken from bank-forms: old Armenian font codes become Unicode."""
import html
import re
from .armenian_encoding import FONITECH_MAP, fix, fonitech_to_unicode, looks_fonitech

def fix_text(text):
    """Old Armenian -> Unicode, word by word, so one line can hold Armenian and Latin words."""
    # join the two halves of rare characters (emoji etc.) that RTF stores separately
    text = text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    old_font = any(looks_fonitech(w) for w in text.split())

    def convert(m):
        word = m.group()
        if old_font and all(c in FONITECH_MAP for c in word.rstrip(",.:;()")):
            return fonitech_to_unicode(word)
        return fix(word)

    return re.sub(r"\S+", convert, text)

def _parse_rtf_direct(text):
    """Pure-Python fallback parser for RTF tables and paragraphs (handles nested control codes)."""
    skip_dest = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "object",
                 "header", "footer", "headerl", "headerr", "headerf",
                 "footerl", "footerr", "footerf", "themedata", "colorschememapping", "generator"}
    skip_stack = [False]
    in_cell = False
    blocks = []
    current_table, current_row, cell_buf, para_buf = [], [], [], []

    def flush_para():
        t = "".join(para_buf).strip()
        para_buf.clear()
        if t:
            flush_table()
            blocks.append(t)

    def flush_table():
        if current_table:
            blocks.append(list(current_table))
            current_table.clear()

    control_word = re.compile(r"([a-zA-Z]+)(-?\d+)? ?")
    i, n = 0, len(text)
    uc_skip = 1

    while i < n:
        ch = text[i]
        if ch == "{":
            skip_stack.append(skip_stack[-1])
            i += 1
        elif ch == "}":
            if len(skip_stack) > 1:
                skip_stack.pop()
            i += 1
        elif ch == "\\":
            i += 1
            if i >= n:
                break
            next_ch = text[i]
            if next_ch in ("\\", "{", "}"):
                if not skip_stack[-1]:
                    (cell_buf if in_cell else para_buf).append(next_ch)
                i += 1
            elif next_ch == "'":
                hex_digits = text[i + 1:i + 3]
                if len(hex_digits) == 2 and all(c in "0123456789abcdefABCDEF" for c in hex_digits):
                    if not skip_stack[-1]:
                        (cell_buf if in_cell else para_buf).append(chr(int(hex_digits, 16)))
                    i += 3
                else:
                    i += 1
            elif next_ch == "*":
                skip_stack[-1] = True
                i += 1
            else:
                m = control_word.match(text, i)
                if m:
                    word, arg = m.group(1), m.group(2)
                    i = m.end()
                    if word in skip_dest:
                        skip_stack[-1] = True
                    elif not skip_stack[-1]:
                        if word == "uc":
                            uc_skip = int(arg) if arg else 1
                        elif word == "u":
                            val = int(arg) if arg else 0
                            if val < 0:
                                val += 65536
                            (cell_buf if in_cell else para_buf).append(chr(val))
                            for _ in range(uc_skip):      # a \'xx fallback is 4 characters, but counts as 1
                                i += 4 if text.startswith("\\'", i) else 1
                        elif word in ("par", "line"):
                            if in_cell:
                                cell_buf.append("\n")
                            else:
                                flush_para()
                        elif word == "cell":
                            current_row.append("".join(cell_buf).strip())
                            cell_buf.clear()
                            in_cell = True
                        elif word == "row":
                            in_cell = False
                            if current_row:
                                current_table.append(list(current_row))
                                current_row.clear()
                        elif word in ("trowd", "intbl"):
                            flush_para()
                            in_cell = True
                        elif word == "tab":
                            (cell_buf if in_cell else para_buf).append(" ")
                else:
                    if next_ch == "~" and not skip_stack[-1]:
                        (cell_buf if in_cell else para_buf).append(" ")
                    i += 1
        else:
            if not skip_stack[-1] and ch not in ("\r", "\n"):
                (cell_buf if in_cell else para_buf).append(ch)
            i += 1

    flush_para()
    if current_row:
        current_table.append(list(current_row))
    flush_table()
    return blocks

def to_html(data: bytes) -> str:
    cell = lambda c: html.escape(fix_text(str(c)))
    out = ""
    for block in _parse_rtf_direct(data.decode("latin-1")):
        if isinstance(block, str):
            out += f"<p>{cell(block)}</p>"
        else:
            out += "<table><tbody>" + "".join("<tr>" + "".join(f"<td>{cell(c)}</td>" for c in r) + "</tr>" for r in block) + "</tbody></table>"
    return out
