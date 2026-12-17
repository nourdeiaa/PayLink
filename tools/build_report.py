"""Build docs/report/PayLink_Phase2_Report.pdf from docs/report/report.md (reportlab).

    python tools/build_report.py
Fill every [TEAM TO FILL ...] in report.md first: they are printed in red so none is forgotten.
"""

import os
import re
import sys

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

SRC, OUT = "docs/report/report.md", "docs/report/PayLink_Phase2_Report.pdf"
FONT, BOLD, MONO = "Helvetica", "Helvetica-Bold", "Courier"
for regular, bold in (("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),):
    if os.path.exists(regular):
        pdfmetrics.registerFont(TTFont("Body", regular))
        pdfmetrics.registerFont(TTFont("Body-Bold", bold))
        pdfmetrics.registerFontFamily("Body", normal="Body", bold="Body-Bold", italic="Body", boldItalic="Body-Bold")
        FONT, BOLD = "Body", "Body-Bold"

REPLACE = {"\u2192": "->", "\u2265": ">=", "\u2212": "-", "\u2014": "-", "\u2013": "-", "\u00d7": "x"}


def clean(text: str) -> str:
    for a, b in REPLACE.items():
        text = text.replace(a, b)
    return text


def inline(text: str) -> str:
    text = clean(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<i>\1</i>", text)
    text = re.sub(r"`([^`]+)`", rf'<font name="{MONO}" size="8">\1</font>', text)
    text = re.sub(r"\[TEAM TO FILL[^\]]*\]", lambda m: f'<font color="#b00020"><b>{m.group(0)}</b></font>', text)
    return text


ss = getSampleStyleSheet()
BODY = ParagraphStyle("b", parent=ss["Normal"], fontName=FONT, fontSize=9, leading=12, alignment=TA_LEFT, spaceAfter=4)
CELL = ParagraphStyle("c", parent=BODY, fontSize=7.5, leading=9.5, spaceAfter=0)
H1 = ParagraphStyle("h1", parent=BODY, fontName=BOLD, fontSize=18, leading=22, spaceAfter=8)
H2 = ParagraphStyle("h2", parent=BODY, fontName=BOLD, fontSize=12.5, leading=16, spaceBefore=8, spaceAfter=4, textColor=colors.HexColor("#1f3a5f"))
BULLET = ParagraphStyle("bl", parent=BODY, leftIndent=12, bulletIndent=2)


def table(rows):
    data = [[Paragraph(inline(c.strip()), CELL) for c in r] for r in rows]
    ncols = max(len(r) for r in data)
    data = [r + [Paragraph("", CELL)] * (ncols - len(r)) for r in data]
    width = (A4[0] - 3.6 * cm) / ncols
    t = Table(data, colWidths=[width] * ncols, repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef7")), ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]))
    return t


def build() -> None:
    story, rows, code, para = [], [], [], []
    in_code = False

    def flush_para():
        if para:
            story.append(Paragraph(inline(" ".join(para)), BODY))
            para.clear()

    for line in open(SRC, encoding="utf-8").read().splitlines():
        if line.startswith("```"):
            flush_para()
            if in_code:
                story.append(Preformatted(clean("\n".join(code)), ParagraphStyle("p", fontName=MONO, fontSize=7.5, leading=9)))
                code = []
            in_code = not in_code
            continue
        if in_code:
            code.append(line)
            continue
        if line.startswith("|"):
            flush_para()
            cells = line.strip().strip("|").split("|")
            if not all(set(c.strip()) <= set("-: ") for c in cells):
                rows.append(cells)
            continue
        if rows:
            story += [table(rows), Spacer(1, 6)]
            rows = []
        if not line.strip():
            flush_para()
            continue
        if re.match(r"^(#|##) ", line) or re.match(r"^\s*[-*] ", line) or re.match(r"^\d+\. ", line):
            flush_para()
        if line.startswith("# "):
            story += [Paragraph(inline(line[2:]), H1), HRFlowable(width="100%", color=colors.HexColor("#1f3a5f")), Spacer(1, 6)]
        elif line.startswith("## "):
            story.append(Paragraph(inline(line[3:]), H2))
        elif re.match(r"^\s*[-*] ", line):
            story.append(Paragraph(inline(re.sub(r"^\s*[-*] ", "", line)), BULLET, bulletText="\u2022"))
        elif re.match(r"^\d+\. ", line):
            n, rest = line.split(". ", 1)
            story.append(Paragraph(inline(rest), BULLET, bulletText=f"{n}."))
        else:
            para.append(line.strip())
    flush_para()
    if rows:
        story.append(table(rows))

    def footer(canvas, doc):
        canvas.setFont(FONT, 7.5)
        canvas.drawString(1.8 * cm, 1.1 * cm, "PayLink - Phase 2 final report")
        canvas.drawRightString(A4[0] - 1.8 * cm, 1.1 * cm, f"Page {doc.page}")

    doc = SimpleDocTemplate(OUT, pagesize=A4, leftMargin=1.8 * cm, rightMargin=1.8 * cm, topMargin=1.6 * cm, bottomMargin=1.8 * cm,
                            title="PayLink Phase 2 Report")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    from pypdf import PdfReader
    pages = len(PdfReader(OUT).pages)
    print(f"{OUT}: {pages} pages" + ("  (MAXIMUM IS 15!)" if pages > 15 else ""))
    todo = open(SRC, encoding="utf-8").read().count("[TEAM TO FILL")
    if todo:
        print(f"{todo} [TEAM TO FILL] items still open in report.md", file=sys.stderr)


if __name__ == "__main__":
    build()
