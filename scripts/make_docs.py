#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Генератор документации в docx из docs/ДОКУМЕНТАЦИЯ.md.

Запуск: python3 scripts/make_docs.py
Требуется пакет python-docx (pip install python-docx).

Другой документ (например шпаргалку) можно собрать так:
    python3 scripts/make_docs.py docs/ШПАРГАЛКА.md Шпаргалка.docx --compact --no-header
--compact — без разрыва страницы перед каждым разделом, плотнее интервалы;
--no-header — без колонтитула с названием (номер страницы остаётся).

Поддерживается тот Markdown, который реально есть в документе:
заголовки #/##/###, абзацы, списки * и 1., таблицы, блоки ```кода```,
**жирный**, *курсив*, `код`, ссылки [текст](url).
"""

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Mm, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
FLAGS = {a for a in sys.argv[1:] if a.startswith("--")}
COMPACT = "--compact" in FLAGS

SRC = ROOT / "docs" / "ДОКУМЕНТАЦИЯ.md"
OUT = ROOT / "Документация_ОС_Rust.docx"
if len(ARGS) >= 2:
    SRC, OUT = Path(ARGS[0]), Path(ARGS[1])

BODY_FONT = "Times New Roman"
CODE_FONT = "Consolas"
BODY_SIZE = 12

doc = Document()

# --- страница A4 ---
sec = doc.sections[0]
sec.page_width, sec.page_height = Mm(210), Mm(297)
sec.top_margin = sec.bottom_margin = Cm(2)
sec.left_margin = Cm(2.5)
sec.right_margin = Cm(1.5)

# --- базовый стиль ---
normal = doc.styles["Normal"]
normal.font.name = BODY_FONT
normal.font.size = Pt(BODY_SIZE)
normal.paragraph_format.line_spacing = 1.15
normal.paragraph_format.space_after = Pt(3 if COMPACT else 6)
normal.paragraph_format.alignment = (
    WD_ALIGN_PARAGRAPH.LEFT if COMPACT else WD_ALIGN_PARAGRAPH.JUSTIFY
)

# --- заголовки ---
for name, size, before in (
    ("Heading 1", 15 if COMPACT else 18, 10 if COMPACT else 0),
    ("Heading 2", 13 if COMPACT else 15, 12 if COMPACT else 14),
    ("Heading 3", 12 if COMPACT else 13, 8 if COMPACT else 10),
):
    st = doc.styles[name]
    st.font.name = BODY_FONT
    st.font.size = Pt(size)
    st.font.bold = True
    st.font.italic = False
    st.font.color.rgb = RGBColor(0, 0, 0)
    st.paragraph_format.space_before = Pt(before)
    st.paragraph_format.space_after = Pt(6)
    st.paragraph_format.keep_with_next = True
    st.paragraph_format.line_spacing = 1.0


def shade(paragraph, fill="F2F2F2"):
    pPr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    shd.set(qn("w:val"), "clear")
    pPr.append(shd)


def plain(text):
    """Markdown → обычный текст (для заголовков и ячеек)."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = text.replace("**", "").replace("`", "")
    return text.replace("*", "")


# `код` первым: внутри него ** и * не считаются разметкой
TOKEN = re.compile(r"`([^`]+)`|\*\*([^*]+)\*\*|\*([^*\n]+)\*")
LINK = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def _emit(p, text, size, bold, italic=False):
    """Участок без разметки: только ссылки [текст](url)."""
    pos = 0
    for m in LINK.finditer(text):
        if m.start() > pos:
            r = p.add_run(text[pos : m.start()])
            r.bold, r.italic = bold, italic
            if size:
                r.font.size = Pt(size)
        r = p.add_run(m.group(1))
        r.italic = True
        r2 = p.add_run(f" ({m.group(2)})")
        r2.font.size = Pt((size or BODY_SIZE) - 2)
        pos = m.end()
    if pos < len(text):
        r = p.add_run(text[pos:])
        r.bold, r.italic = bold, italic
        if size:
            r.font.size = Pt(size)


def _add_code(p, text, size, bold, italic=False):
    r = p.add_run(text)
    r.font.name = CODE_FONT
    r.font.size = Pt((size or BODY_SIZE) - 1.5)
    r.bold, r.italic = bold, italic


def add_inline(p, text, size=None, bold=False, italic=False):
    """Добавить в абзац текст с inline-разметкой (**жирный**, `код`, *курсив*, ссылки)."""
    pos = 0
    for m in TOKEN.finditer(text):
        _emit(p, text[pos : m.start()], size, bold, italic)
        if m.group(1) is not None:
            _add_code(p, m.group(1), size, bold, italic)
        elif m.group(2) is not None:
            add_inline(p, m.group(2), size, True, italic)
        else:
            add_inline(p, m.group(3), size, bold, True)
        pos = m.end()
    _emit(p, text[pos:], size, bold, italic)


def add_code(lines):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    pf = p.paragraph_format
    pf.left_indent = Cm(0.3)
    pf.space_before = Pt(4)
    pf.space_after = Pt(8)
    pf.line_spacing = 1.0
    for i, line in enumerate(lines):
        r = p.add_run(line if line else " ")
        r.font.name = CODE_FONT
        r.font.size = Pt(8.5)
        if i < len(lines) - 1:
            r.add_break()
    shade(p)


def add_bullet(text, level=1):
    style = "List Bullet" if level == 1 else "List Bullet 2"
    try:
        p = doc.add_paragraph(style=style)
    except KeyError:
        p = doc.add_paragraph(style="List Bullet")
        p.paragraph_format.left_indent = Cm(1.0)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.space_after = Pt(3)
    add_inline(p, text)


def add_numbered(text):
    m = re.match(r"(\d+)\.\s+(.*)", text)
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.left_indent = Cm(0.7)
    pf.first_line_indent = Cm(-0.7)
    pf.space_after = Pt(3)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    if m:
        r = p.add_run(m.group(1) + ". ")
        r.bold = True
        add_inline(p, m.group(2))
    else:
        add_inline(p, text)


def add_paragraph(text):
    p = doc.add_paragraph()
    add_inline(p, text)


def add_table(rows):
    cells = [[c.strip() for c in row.strip().strip("|").split("|")] for row in rows]
    if len(cells) < 2:
        return
    header, body = cells[0], cells[2:]  # cells[1] — разделитель |---|---|
    cols = max(len(r) for r in cells)
    table = doc.add_table(rows=1, cols=cols)
    if COMPACT:
        table.autofit = False
    try:
        table.style = "Table Grid"
    except KeyError:
        pass
    # шапка повторяется, если таблица переходит на следующую страницу
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for i in range(cols):
        cell = table.rows[0].cells[i]
        cell.text = ""
        cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.LEFT
        add_inline(
            cell.paragraphs[0], header[i] if i < len(header) else "", size=10, bold=True
        )
    for row in body:
        row_cells = table.add_row().cells
        for i in range(cols):
            row_cells[i].text = ""
            row_cells[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.LEFT
            add_inline(
                row_cells[i].paragraphs[0], row[i] if i < len(row) else "", size=10
            )
    if COMPACT:
        if cols == 2:
            widths = [4.3, 12.2]
        else:
            widths = [3.3] + [(16.5 - 3.3) / (cols - 1)] * (cols - 1)
        for i, w in enumerate(widths):
            table.columns[i].width = Cm(w)
        for row in table.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
        # без фиксированной ширины таблицы LibreOffice/Word пересчитывают колонки поровну
        tbl_w = table._tbl.tblPr.find(qn("w:tblW"))
        tbl_w.set(qn("w:type"), "dxa")
        tbl_w.set(qn("w:w"), str(int(16.5 * 567)))
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def add_footer():
    footer = sec.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(end)
    run.font.size = Pt(10)
    run.font.name = BODY_FONT


def add_header():
    header = sec.header
    p = header.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r = p.add_run("Операционная система на Rust — документация")
    r.font.size = Pt(9)
    r.font.name = BODY_FONT
    r.font.color.rgb = RGBColor(0x66, 0x66, 0x66)


lines = SRC.read_text(encoding="utf-8").split("\n")
if "--no-header" not in FLAGS:
    add_header()
add_footer()

i = 0
first_heading = True
while i < len(lines):
    line = lines[i]

    # блок кода
    if line.startswith("```"):
        i += 1
        block = []
        while i < len(lines) and not lines[i].startswith("```"):
            block.append(lines[i])
            i += 1
        i += 1
        add_code(block)
        continue

    # горизонтальная линия — не нужна: разделы и так начинаются с новой страницы
    if line.strip() == "---":
        i += 1
        continue

    # заголовки
    m = re.match(r"^(#{1,3})\s+(.*)", line)
    if m:
        level = len(m.group(1))
        title = plain(m.group(2))
        h = doc.add_heading(title, level=level)
        # каждый раздел и содержание — с новой страницы (в компактной версии — нет)
        if not COMPACT and (
            (level == 1 and not first_heading) or title.startswith("Содержание")
        ):
            h.paragraph_format.page_break_before = True
        first_heading = False
        i += 1
        continue

    # таблица
    if line.lstrip().startswith("|"):
        rows = []
        while i < len(lines) and lines[i].lstrip().startswith("|"):
            rows.append(lines[i])
            i += 1
        add_table(rows)
        continue

    # список
    m = re.match(r"^(\s*)[*-]\s+(.*)", line)
    if m:
        level = 2 if len(m.group(1)) >= 2 else 1
        text = m.group(2)
        i += 1
        while (
            i < len(lines)
            and re.match(r"^\s{2,}\S", lines[i])
            and not re.match(r"^\s*[*-]\s+", lines[i])
        ):
            text += " " + lines[i].strip()
            i += 1
        add_bullet(text, level)
        continue

    # нумерованный пункт (номера важны — оставляем как текст)
    m = re.match(r"^(\d+)\.\s+(.*)", line)
    if m:
        text = line
        i += 1
        while (
            i < len(lines)
            and re.match(r"^\s{2,}\S", lines[i])
            and not re.match(r"^\s*\d+\.\s+", lines[i])
        ):
            text += " " + lines[i].strip()
            i += 1
        add_numbered(text)
        continue

    # пустая строка
    if not line.strip():
        i += 1
        continue

    # абзац
    text = line.strip()
    i += 1
    while i < len(lines):
        nxt = lines[i]
        if (
            not nxt.strip()
            or nxt.startswith("```")
            or nxt.lstrip().startswith("|")
            or re.match(r"^#{1,3}\s+", nxt)
            or re.match(r"^\s*[*-]\s+", nxt)
            or re.match(r"^\d+\.\s+", nxt)
            or nxt.strip() == "---"
        ):
            break
        text += " " + nxt.strip()
        i += 1
    add_paragraph(text)

doc.save(str(OUT))
print("written:", OUT, OUT.stat().st_size, "bytes")
