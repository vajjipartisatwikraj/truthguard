"""Shared PDF helpers for the report builders: colours, number formatting, a small document/table/chart class, page footer."""
from __future__ import annotations

import json
from xml.sax.saxutils import escape as esc

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle

NAVY = colors.HexColor("#1F3A5F")
GREY = colors.HexColor("#F2F4F7")
LINE = colors.HexColor("#C9CED6")
SERIES = [colors.HexColor("#B5483A"), colors.HexColor("#1F3A5F"), colors.HexColor("#3E8E7E")]


def pct(x, d=1):
    return "n/a" if x is None else f"{x * 100:.{d}f}%"


def load(p):
    return json.loads(p.read_text(encoding="utf-8"))


class Doc:
    def __init__(self):
        ss = getSampleStyleSheet()
        self.h1 = ParagraphStyle("h1", parent=ss["Heading1"], fontSize=15, textColor=NAVY, spaceBefore=6, spaceAfter=6)
        self.h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=11, textColor=NAVY, spaceBefore=8, spaceAfter=4)
        self.body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=8.8, leading=12)
        self.small = ParagraphStyle("s", parent=self.body, fontSize=7.6, leading=10, textColor=colors.HexColor("#444444"))
        self.cell = ParagraphStyle("c", parent=self.body, fontSize=7.6, leading=9.4)
        self.cellb = ParagraphStyle("cb", parent=self.cell, textColor=colors.white, fontName="Helvetica-Bold")
        self.story = []

    def h(self, text, lvl=1):
        self.story.append(Paragraph(esc(text), self.h1 if lvl == 1 else self.h2))

    def p(self, text, small=False):
        self.story.append(Paragraph(esc(text), self.small if small else self.body))

    def bullets(self, items):
        for t in items:
            self.story.append(Paragraph(esc(t), self.body, bulletText="\u2022"))

    def sp(self, h=4):
        self.story.append(Spacer(1, h))

    def table(self, rows, widths=None, note=None):
        data = [[Paragraph(esc(str(c)), self.cellb if i == 0 else self.cell) for c in r] for i, r in enumerate(rows)]
        t = Table(data, colWidths=widths, repeatRows=1)
        style = [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("GRID", (0, 0), (-1, -1), 0.3, LINE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                 ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                 ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
        style += [("BACKGROUND", (0, i), (-1, i), GREY) for i in range(2, len(rows), 2)]
        t.setStyle(TableStyle(style))
        self.story.append(t)
        if note:
            self.story += [Spacer(1, 2), Paragraph(esc(note), self.small)]
        self.sp(6)

    def chart(self, cats, series, title, width=500, height=175):
        d = Drawing(width, height)
        bc = VerticalBarChart()
        bc.x, bc.y, bc.width, bc.height = 38, 38, width - 60, height - 70
        bc.data = list(series.values())
        bc.categoryAxis.categoryNames = cats
        bc.categoryAxis.labels.fontSize = 6.5
        bc.valueAxis.labels.fontSize = 6.5
        bc.valueAxis.valueMin, bc.valueAxis.valueMax = 0, 100
        bc.barLabelFormat = "%.1f"
        bc.barLabels.fontSize = 6
        bc.barLabels.nudge = 6
        bc.groupSpacing = 10
        for i in range(len(series)):
            bc.bars[i].fillColor = SERIES[i % len(SERIES)]
        d.add(bc)
        d.add(String(width / 2, height - 12, title, fontSize=8.5, textAnchor="middle", fillColor=NAVY))
        lg = Legend()
        lg.x, lg.y, lg.fontSize, lg.alignment, lg.columnMaximum, lg.deltax, lg.dxTextSpace = width - 150, 20, 7, "right", 1, 55, 4
        lg.colorNamePairs = [(SERIES[i % len(SERIES)], n) for i, n in enumerate(series)]
        d.add(lg)
        self.story.append(KeepTogether([d]))
        self.sp(4)


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7)
    canvas.setFillColor(colors.HexColor("#666666"))
    canvas.drawString(36, 22, "TruthGuard - Ingestion and retrieval report")
    canvas.drawRightString(A4[0] - 36, 22, f"Page {doc.page}")
    canvas.restoreState()
