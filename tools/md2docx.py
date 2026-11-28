"""Chuyển Markdown (tập con dùng trong tài liệu MOMO) sang .docx bằng python-docx.

Hỗ trợ: tiêu đề #..####, đoạn văn, **đậm**, `code`, [link](url), danh sách -, 1., - [ ],
trích dẫn >, bảng |, khối code ``` (mermaid ghi chú là sơ đồ), đường kẻ ---.
"""

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")


def shade(cell_or_par, hex_fill):
    el = cell_or_par._tc if hasattr(cell_or_par, "_tc") else cell_or_par._p
    pr = el.get_or_add_tcPr() if hasattr(cell_or_par, "_tc") else el.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    pr.append(shd)


def add_inline(par, text, bold=False, italic=False):
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            r = par.add_run(part[2:-2])
            r.bold = True
        elif part.startswith("`") and part.endswith("`"):
            r = par.add_run(part[1:-1])
            r.font.name = "Consolas"
            r.font.color.rgb = RGBColor(0xA3, 0x1F, 0x34)
        elif part.startswith("[") and re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", part):
            m = re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", part)
            r = par.add_run(m.group(1))
            r.font.color.rgb = RGBColor(0x1F, 0x4E, 0x99)
            r.underline = True
        else:
            r = par.add_run(part)
            r.bold = r.bold or bold
        if italic:
            r.italic = True


def split_row(line):
    line = line.strip().strip("|")
    cells, buf, in_code = [], "", False
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "`":
            in_code = not in_code
        if ch == "\\" and i + 1 < len(line) and line[i + 1] == "|":
            buf += "|"
            i += 2
            continue
        if ch == "|" and not in_code:
            cells.append(buf.strip())
            buf = ""
        else:
            buf += ch
        i += 1
    cells.append(buf.strip())
    return cells


def convert(src: Path, dst: Path):
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(10.5)
    lines = src.read_text(encoding="utf-8").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if s.startswith("```"):
            lang = s[3:].strip()
            i += 1
            code = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            if lang == "mermaid":
                p = doc.add_paragraph()
                r = p.add_run("[Sơ đồ Mermaid — mở bản .md trong VS Code/GitHub để xem hình. Mã nguồn sơ đồ:]")
                r.italic = True
                r.font.color.rgb = RGBColor(0x66, 0x66, 0x66)
            p = doc.add_paragraph()
            shade(p, "F2F2F2")
            r = p.add_run("\n".join(code))
            r.font.name = "Consolas"
            r.font.size = Pt(8.5)
            continue
        if s.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-{3}", lines[i + 1]):
            header = split_row(s)
            rows = []
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(split_row(lines[i]))
                i += 1
            t = doc.add_table(rows=1 + len(rows), cols=len(header))
            t.style = "Table Grid"
            for j, h in enumerate(header):
                c = t.rows[0].cells[j]
                c.text = ""
                add_inline(c.paragraphs[0], h, bold=True)
                shade(c, "DCE6F1")
            for ri, row in enumerate(rows, 1):
                for j in range(len(header)):
                    c = t.rows[ri].cells[j]
                    c.text = ""
                    add_inline(c.paragraphs[0], row[j] if j < len(row) else "")
                    for r in c.paragraphs[0].runs:
                        r.font.size = Pt(9)
            doc.add_paragraph()
            continue
        m = re.match(r"^(#{1,4})\s+(.*)", s)
        if m:
            doc.add_heading(re.sub(r"[*`]", "", m.group(2)), level=len(m.group(1)) - (0 if len(m.group(1)) > 1 else 0))
            i += 1
            continue
        if s in ("---", "***"):
            i += 1
            continue
        if s.startswith(">"):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Pt(18)
            shade(p, "FFF8E1")
            add_inline(p, s.lstrip("> ").strip(), italic=False)
            i += 1
            continue
        m = re.match(r"^(\s*)[-*]\s+\[( |x)\]\s+(.*)", line)
        if m:
            p = doc.add_paragraph(style="List Bullet")
            add_inline(p, ("☑ " if m.group(2) == "x" else "☐ ") + m.group(3))
            i += 1
            continue
        m = re.match(r"^(\s*)[-*]\s+(.*)", line)
        if m:
            p = doc.add_paragraph(style="List Bullet 2" if len(m.group(1)) >= 2 else "List Bullet")
            add_inline(p, m.group(2))
            i += 1
            continue
        m = re.match(r"^(\s*)\d+\.\s+(.*)", line)
        if m:
            p = doc.add_paragraph(style="List Number")
            add_inline(p, m.group(2))
            i += 1
            continue
        if not s:
            i += 1
            continue
        p = doc.add_paragraph()
        add_inline(p, s)
        i += 1
    dst.parent.mkdir(parents=True, exist_ok=True)
    doc.save(dst)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    for f in sys.argv[2:]:
        src = Path(f)
        convert(src, out / (src.stem + ".docx"))
        print("→", out / (src.stem + ".docx"))
