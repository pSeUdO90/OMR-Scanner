"""2-page student sample in the printed scorecard's colours and panels.

Page 1 keeps the scorecard header, subject breakdown, recovery cards, and strengths.
Page 2 is a two-column reading of the learning-gap tables.
"""

from __future__ import annotations

import os
import sys
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

os.environ.setdefault("OMR_STORAGE_ROOT", r"E:\OMR Test Data")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]

from reportlab.lib.colors import Color, HexColor, white
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import BaseDocTemplate, Flowable, Frame, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle

from app.analytics.pdf_report import (
    FONT,
    FONT_BOLD,
    _fmt_date,
    _page_count,
    _pct,
    _question_line,
    _register_fonts,
    _split_marks,
    _strength_label,
)
from app.analytics.service import build_snapshot
from app.database import SessionLocal

OUT = ROOT / "docs" / "analytics-v2" / "samples" / "student-scorecard-2page.pdf"
PAGE_W, PAGE_H = A4
MARGIN = 12 * mm
INK = HexColor("#263746")
MUTED = HexColor("#647581")
LINE = HexColor("#d8e3e8")
HEAD = HexColor("#f4f8f9")
SOFT = HexColor("#f7fbfb")
TRACK = HexColor("#e5eef0")
LOW = HexColor("#d64545")
MID = HexColor("#e8920f")
HIGH = HexColor("#2dad96")
SKIP = HexColor("#e8920f")
BOTH = HexColor("#7d5ea8")
WRONG = HexColor("#d64545")


def _styles():
    _register_fonts()
    base = dict(fontName=FONT, textColor=INK, fontSize=8, leading=10)
    return {
        "kicker": ParagraphStyle("kicker", fontName=FONT, fontSize=8, leading=10, textColor=MUTED),
        "name": ParagraphStyle("name", fontName=FONT_BOLD, fontSize=16, leading=18, textColor=INK),
        "meta": ParagraphStyle("meta", fontName=FONT, fontSize=8, leading=10.5, textColor=INK),
        "exam": ParagraphStyle("exam", fontName=FONT_BOLD, fontSize=10, leading=13, textColor=INK),
        "small": ParagraphStyle("small", **base),
        "muted": ParagraphStyle("muted", fontName=FONT, fontSize=7.5, leading=9.5, textColor=MUTED),
        "cell": ParagraphStyle("cell", fontName=FONT, fontSize=7.5, leading=9.5, textColor=INK),
        "cellb": ParagraphStyle("cellb", fontName=FONT_BOLD, fontSize=7.5, leading=9.5, textColor=INK),
        "head": ParagraphStyle("head", fontName=FONT, fontSize=6.5, leading=8, textColor=MUTED),
        "h": ParagraphStyle("h", fontName=FONT_BOLD, fontSize=9, leading=12, textColor=INK),
        "gap": ParagraphStyle("gap", fontName=FONT, fontSize=7, leading=8.6, textColor=INK),
        "note": ParagraphStyle("note", fontName=FONT, fontSize=7.5, leading=9.5, textColor=MUTED),
        "right": ParagraphStyle("right", fontName=FONT, fontSize=8, leading=10, textColor=MUTED, alignment=TA_RIGHT),
        "score": ParagraphStyle("score", fontName=FONT_BOLD, fontSize=14, leading=16, textColor=INK, alignment=TA_RIGHT),
    }


def _p(text, style):
    return Paragraph(escape(text or ""), style)


def _spectrum(canvas, x, y, w, h, percent):
    steps = 48
    for index in range(steps):
        t = index / (steps - 1)
        if t < 0.48:
            u = t / 0.48
            color = Color(
                (0xD6 + (0xE8 - 0xD6) * u) / 255,
                (0x45 + (0x92 - 0x45) * u) / 255,
                (0x45 + (0x0F - 0x45) * u) / 255,
            )
        else:
            u = (t - 0.48) / 0.52
            color = Color(
                (0xE8 + (0x2D - 0xE8) * u) / 255,
                (0x92 + (0xAD - 0x92) * u) / 255,
                (0x0F + (0x96 - 0x0F) * u) / 255,
            )
        canvas.setFillColor(color)
        canvas.rect(x + w * index / steps, y, w / steps + 0.6, h, fill=1, stroke=0)
    cover = w * (1 - max(0.0, min(percent, 100)) / 100)
    if cover > 0.4:
        canvas.setFillColor(TRACK)
        canvas.rect(x + w - cover, y, cover, h, fill=1, stroke=0)


class Header(Flowable):
    def __init__(self, snapshot, width):
        super().__init__()
        self.snapshot = snapshot
        self.box_width = width
        self._h = 118

    def wrap(self, aw, ah):
        return self.box_width, self._h

    def draw(self):
        snapshot = self.snapshot
        student = snapshot.student
        score = snapshot.score
        c = self.canv
        left_w = self.box_width * 0.30
        mid_w = self.box_width * 0.46
        right_w = self.box_width - left_w - mid_w - 8
        c.setFillColor(MUTED)
        c.setFont(FONT, 8)
        c.drawString(0, self._h - 10, "Student Scorecard · Published Result")
        c.setFillColor(INK)
        c.setFont(FONT_BOLD, 15)
        name = student.name
        c.drawString(0, self._h - 30, name)
        c.setFont(FONT, 7.5)
        roll = f"Roll {student.roll_no}"
        detail = " · ".join(
            part
            for part in (
                f"Class {student.class_name}" if student.class_name else "",
                f"Section {student.section}" if student.section else "",
                student.session,
            )
            if part
        )
        c.drawString(0, self._h - 46, roll)
        c.drawString(0, self._h - 57, detail)
        c.setFont(FONT_BOLD, 10)
        c.drawString(0, self._h - 74, snapshot.meta.exam_name or "")
        c.setFont(FONT, 8)
        exam_date = snapshot.meta.exam_date
        dated = exam_date.isoformat() if exam_date else ""
        c.drawString(0, self._h - 88, " · ".join(part for part in (dated, snapshot.meta.exam_type) if part))

        mx = left_w + 6
        c.setFillColor(SOFT)
        c.setStrokeColor(LINE)
        c.setLineWidth(0.7)
        c.roundRect(mx, 4, mid_w, self._h - 8, 8, fill=1, stroke=1)
        c.setFillColor(INK)
        c.setFont(FONT_BOLD, 8.5)
        c.drawString(mx + 10, self._h - 22, "Subject-Wise Accuracy")
        y = self._h - 38
        for subject in snapshot.subjects:
            c.setFillColor(HexColor("#2b4753"))
            c.setFont(FONT_BOLD, 7.5)
            c.drawString(mx + 10, y, subject.subject_name)
            bar_x = mx + 72
            bar_w = mid_w - 118
            _spectrum(c, bar_x, y - 1, bar_w, 8, subject.accuracy or 0)
            c.setFillColor(HexColor("#526e79"))
            c.setFont(FONT_BOLD, 7)
            c.drawRightString(mx + mid_w - 10, y, _pct(subject.accuracy))
            y -= 14
        c.setFillColor(MUTED)
        c.setFont(FONT, 6.5)
        legend_x = mx + 72
        for label, color in (("Low", LOW), ("Mid", MID), ("High", HIGH)):
            c.setFillColor(color)
            c.roundRect(legend_x, 12, 12, 5, 2, fill=1, stroke=0)
            c.setFillColor(MUTED)
            c.drawString(legend_x + 15, 11, label)
            legend_x += 38

        rx = mx + mid_w + 8
        c.setFillColor(white)
        c.setStrokeColor(LINE)
        c.roundRect(rx, 18, right_w, 72, 8, fill=1, stroke=1)
        c.setFillColor(MUTED)
        c.setFont(FONT, 8)
        c.drawCentredString(rx + right_w / 2, 72, "Official Score")
        c.setFillColor(INK)
        c.setFont(FONT_BOLD, 13)
        c.drawCentredString(rx + right_w / 2, 52, f"{score.official_score:g} / {score.max_score:g}")
        c.setFont(FONT, 8)
        c.drawCentredString(rx + right_w / 2, 36, _pct(score.percentage))

        c.setStrokeColor(LINE)
        c.setLineWidth(0.6)
        c.line(0, 0, self.box_width, 0)


class Panel(Flowable):
    def __init__(self, title, inner, width, aside=""):
        super().__init__()
        self.title = title
        self.aside = aside
        self.inner = inner
        self.panel_width = width
        self._ih = 0

    def wrap(self, aw, ah):
        pad = 12
        inner_w = self.panel_width - pad * 2
        if isinstance(self.inner, list):
            rows = [[item] for item in self.inner]
            table = Table(rows, colWidths=[inner_w])
            table.setStyle(
                TableStyle(
                    [
                        ("LEFTPADDING", (0, 0), (-1, -1), 0),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                        ("TOPPADDING", (0, 0), (-1, -1), 1),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ]
                )
            )
            self.inner = table
        _, height = self.inner.wrap(inner_w, ah)
        self._ih = height
        self._h = 28 + 10 + height + 8
        return self.panel_width, self._h

    def draw(self):
        c = self.canv
        c.saveState()
        clip = c.beginPath()
        clip.roundRect(0, 0, self.panel_width, self._h, 8)
        c.clipPath(clip, stroke=0, fill=0)
        c.setFillColor(HEAD)
        c.rect(0, self._h - 28, self.panel_width, 28, fill=1, stroke=0)
        c.setFillColor(white)
        c.rect(0, 0, self.panel_width, self._h - 28, fill=1, stroke=0)
        c.restoreState()
        c.setStrokeColor(LINE)
        c.setLineWidth(0.7)
        c.roundRect(0, 0, self.panel_width, self._h, 8, fill=0, stroke=1)
        c.line(0, self._h - 28, self.panel_width, self._h - 28)
        c.setStrokeColor(HexColor("#5f7d89"))
        c.setLineWidth(1.1)
        c.setLineCap(1)
        c.line(10, self._h - 14, 13, self._h - 18)
        c.line(13, self._h - 18, 16, self._h - 14)
        c.setFillColor(INK)
        c.setFont(FONT_BOLD, 9)
        c.drawString(22, self._h - 18, self.title)
        if self.aside:
            c.setFillColor(MUTED)
            c.setFont(FONT, 7.5)
            c.drawRightString(self.panel_width - 10, self._h - 17, self.aside)
        self.inner.drawOn(c, 12, 8)


def _breakdown(snapshot, styles, width):
    score = snapshot.score
    header = ["Subject", "Right", "Wrong", "Blank", "Invalid", "Grace", "Score", "Accuracy"]
    rows = [[_p(cell, styles["head"]) for cell in header]]
    rows.append(
        [
            _p("Overall", styles["cellb"]),
            _p(str(score.right), styles["cellb"]),
            _p(str(score.wrong), styles["cellb"]),
            _p(str(score.skipped), styles["cellb"]),
            _p(str(score.invalid), styles["cellb"]),
            _p(str(getattr(score, "grace", 0) or 0), styles["cellb"]),
            _p(f"{score.official_score:g} / {score.max_score:g}", styles["cellb"]),
            _p(_pct(score.accuracy), styles["cellb"]),
        ]
    )
    for subject in snapshot.subjects:
        rows.append(
            [
                _p(subject.subject_name, styles["cell"]),
                _p(str(subject.right), styles["cell"]),
                _p(str(subject.wrong), styles["cell"]),
                _p(str(subject.skipped), styles["cell"]),
                _p(str(subject.invalid), styles["cell"]),
                _p("0", styles["cell"]),
                _p(f"{subject.score:g} / {subject.max_score:g}", styles["cell"]),
                _p(_pct(subject.accuracy), styles["cell"]),
            ]
        )
    weights = [0.18, 0.10, 0.11, 0.11, 0.11, 0.10, 0.16, 0.13]
    table = Table(rows, colWidths=[width * part for part in weights])
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LINEBELOW", (0, 0), (-1, -2), 0.3, HexColor("#e6eef1")),
                ("LINEBELOW", (0, 0), (-1, 0), 0.4, LINE),
            ]
        )
    )
    note = _p(
        "Grace is included in marks but counted separately from correct answers. Accuracy is right ÷ (right + wrong); blanks, invalid marks and grace are excluded.",
        styles["note"],
    )
    return [note, Spacer(1, 4), table]


class RecoveryRow(Flowable):
    def __init__(self, snapshot, width):
        super().__init__()
        self.snapshot = snapshot
        self.row_width = width
        self._h = 62

    def wrap(self, aw, ah):
        return self.row_width, self._h

    def draw(self):
        subjects = list(self.snapshot.subjects)
        if not subjects:
            return
        gap = 6
        col = (self.row_width - gap * (len(subjects) - 1)) / len(subjects)
        c = self.canv
        for index, subject in enumerate(subjects):
            x = index * (col + gap)
            c.setFillColor(HexColor("#f4f7fa"))
            c.roundRect(x, 0, col, self._h, 4, fill=1, stroke=0)
            c.setFillColor(MUTED)
            c.setFont(FONT, 7.5)
            c.drawString(x + 8, self._h - 14, subject.subject_name)
            c.setFillColor(INK)
            c.setFont(FONT_BOLD, 12)
            c.drawString(x + 8, self._h - 30, f"{subject.marks_gap:g} Marks")
            split = _split_marks(subject.skipped, subject.wrong, subject.marks_gap, self.snapshot.score)
            if split:
                parts = (split[0], split[1])
                caption = f"{split[0]:g} Skip / {split[1]:g} Wrong"
            else:
                parts = (subject.skipped, subject.wrong)
                caption = f"{subject.skipped} Skip / {subject.wrong} Wrong"
            total = parts[0] + parts[1] or 1
            bar_w = col - 16
            c.setFillColor(SKIP)
            c.rect(x + 8, 16, bar_w * parts[0] / total, 7, fill=1, stroke=0)
            c.setFillColor(WRONG)
            c.rect(x + 8 + bar_w * parts[0] / total, 16, bar_w * parts[1] / total + 0.4, 7, fill=1, stroke=0)
            c.setFillColor(INK)
            c.setFont(FONT, 7)
            c.drawString(x + 8, 5, caption)


def _gap_item(row, color, styles, width):
    guidance = ""
    if row.peers and row.peers.recommendation:
        guidance = row.peers.recommendation
    title = row.chapter_topic or row.path
    body = (
        f'<font color="#263746"><b>{escape(title)}</b></font><br/>'
        f'<font color="#647581">{escape(_question_line(row))} · {row.marks_gap:g} marks</font>'
    )
    if guidance:
        body += f'<br/><font color="#647581">{escape(guidance)}</font>'
    para = Paragraph(body, styles["gap"])
    rail = Table([["", para]], colWidths=[3, max(width - 14, 40)])
    rail.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), color),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (0, 0), 0),
                ("LEFTPADDING", (1, 0), (1, 0), 5),
                ("RIGHTPADDING", (1, 0), (1, 0), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (1, 0), (1, 0), 0.25, HexColor("#e6eef1")),
            ]
        )
    )
    return rail


def _column(title, rows, color, styles, width):
    bits = [_p(title, styles["h"])]
    if not rows:
        bits.append(_p("None in this category.", styles["muted"]))
    for row in rows:
        bits.append(_gap_item(row, color, styles, width))
    table = Table([[item] for item in bits], colWidths=[width])
    table.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return table


def _marks(rows):
    return round(sum(row.marks_gap for row in rows), 2)


def _questions(rows):
    return sum(row.skip_count + row.wrong_count for row in rows)


def _summary(snapshot, styles, width):
    groups = (
        ("Skip Only", snapshot.flags.get("skip_only", [])),
        ("Both", snapshot.flags.get("both", [])),
        ("Wrong Only", snapshot.flags.get("wrong_only", [])),
    )
    cells = []
    for title, rows in groups:
        cells.append(
            [
                _p(title, styles["cellb"]),
                _p(f"{len(rows)} topics · {_questions(rows)} questions · {_marks(rows):g} marks", styles["muted"]),
            ]
        )
    table = Table([cells], colWidths=[width / 3.0] * 3)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), HEAD),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LINEAFTER", (0, 0), (-2, 0), 3, white),
            ]
        )
    )
    total = sum(len(rows) for _, rows in groups)
    return [
        _p(
            f"{total} direct topics. Each line is the topic, the skipped and wrong questions, the marks gap, and one line of guidance.",
            styles["note"],
        ),
        Spacer(1, 4),
        table,
    ]


def _strengths(snapshot, styles, width):
    kept = [row for row in snapshot.strengths if (row.accuracy or 0) >= 99 and row.questions]
    kept.sort(key=lambda row: (-len(row.questions), row.subject_name))
    shown = kept[:8]
    half = (len(shown) + 1) // 2
    columns = [shown[:half], shown[half:]]

    def lines(rows):
        bits = []
        for row in rows:
            questions = row.questions[:8]
            extra = len(row.questions) - len(questions)
            q_text = "Q" + ", Q".join(str(number) for number in questions)
            if extra:
                q_text += f" +{extra}"
            bits.append(
                Paragraph(
                    f"• <b>{escape(_strength_label(row))}</b> · {escape(row.subject_name)} · {round(row.accuracy):g}% · {escape(q_text)}",
                    styles["gap"],
                )
            )
        if not bits:
            bits.append(_p("No strength met the evidence rule.", styles["muted"]))
        table = Table([[item] for item in bits], colWidths=[width / 2 - 6])
        table.setStyle(
            TableStyle(
                [
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 1),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        return table

    pair = Table([[lines(columns[0]), lines(columns[1])]], colWidths=[width / 2, width / 2])
    pair.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    hidden = len(kept) - len(shown)
    tail = _p(f"+{hidden} more fully attempted strengths stay on the full scorecard.", styles["muted"]) if hidden else Spacer(1, 0)
    return [pair, tail]


def _actions(snapshot, styles, width):
    score = snapshot.score
    skip_target = max(0, int(score.skipped * 2 / 3))
    wrong_target = max(0, int(score.wrong * 2 / 3))
    ranked = sorted(snapshot.subjects, key=lambda row: (-row.skipped, -row.marks_gap))
    wrongs = sorted(snapshot.subjects, key=lambda row: (-row.wrong, -row.marks_gap))
    lines = [
        "01  Maintain strengths — continue spaced revision; check partial strengths with new questions.",
        f"02  {ranked[0].subject_name} skips — review skipped items. Check time, confidence and preparation." if ranked and ranked[0].skipped else "02  Skips — review unanswered items.",
        f"03  {wrongs[0].subject_name} errors — review {wrongs[0].wrong} wrong answers with the teacher." if wrongs and wrongs[0].wrong else "03  Errors — review wrong answers with the teacher.",
        "04  Shared difficulties — where few peers were correct, ask the teacher to check the wording and key.",
    ]
    body = [_p("Four Immediate Actions", styles["h"])]
    body.extend(_p(line, styles["small"]) for line in lines)
    body.append(Spacer(1, 4))
    body.append(
        _p(
            f"Next comparable test: skipped {score.skipped} → {skip_target} or fewer · wrong {score.wrong} → {wrong_target} or fewer. These are suggested targets, not a predicted score.",
            styles["note"],
        )
    )
    table = Table([[item] for item in body], colWidths=[width])
    table.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ]
        )
    )
    return table


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(MUTED)
    canvas.setFont(FONT, 8)
    canvas.drawString(MARGIN, 8 * mm, "GV OMR Analytics 2.0  ·  Student report")
    canvas.drawRightString(PAGE_W - MARGIN, 8 * mm, f"{doc.page}/2")
    canvas.restoreState()


def story_for(snapshot, styles, width):
    both = snapshot.flags.get("both", [])
    skips = snapshot.flags.get("skip_only", [])
    wrong = snapshot.flags.get("wrong_only", [])
    col_w = (width - 28) / 2
    columns = Table(
        [[
            _column("Common Topics", both, BOTH, styles, col_w),
            _column("Skip Only", skips, SKIP, styles, col_w),
        ],
        [
            _column("Wrong Only", wrong, WRONG, styles, col_w),
            _actions(snapshot, styles, col_w),
        ]],
        colWidths=[width / 2, width / 2],
    )
    columns.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LINEAFTER", (0, 0), (0, -1), 0.4, LINE),
            ]
        )
    )
    # The grid above is 2x2. For a true two-column reading, stack common+skip on the left
    # and wrong+actions on the right.
    left = Table(
        [[_column("Common Topics  ·  skip and wrong", both, BOTH, styles, col_w)], [_column("Skip Only", skips, SKIP, styles, col_w)]],
        colWidths=[col_w],
    )
    right = Table(
        [[_column("Wrong Only", wrong, WRONG, styles, col_w)], [_actions(snapshot, styles, col_w)]],
        colWidths=[col_w],
    )
    for side in (left, right):
        side.setStyle(
            TableStyle(
                [
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 1),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
    pair = Table([[left, right]], colWidths=[width / 2, width / 2])
    pair.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("LINEAFTER", (0, 0), (0, 0), 0.4, LINE),
            ]
        )
    )
    return [
        Header(snapshot, width),
        Spacer(1, 8),
        Panel(
            "Subject Breakdown",
            _breakdown(snapshot, styles, width - 24),
            width,
            aside=f"Overall {snapshot.score.right}/{snapshot.score.wrong}/{snapshot.score.skipped} · {len(snapshot.subjects)} subjects",
        ),
        Spacer(1, 8),
        Panel("Where The Marks Can Be Recovered", [RecoveryRow(snapshot, width - 24), _p("Theoretical marks gap by subject; not a predicted score gain.", styles["note"])], width),
        Spacer(1, 8),
        Panel("Strengths To Keep", _strengths(snapshot, styles, width - 24), width, aside="100% attempted accuracy"),
        PageBreak(),
        Panel("Learning Gaps", [*_summary(snapshot, styles, width - 24), Spacer(1, 6), pair], width, aside="Two columns"),
    ]


def render(snapshot) -> bytes:
    styles = _styles()
    width = PAGE_W - 2 * MARGIN

    def paint(total_label=True):
        buffer = BytesIO()
        frame = Frame(MARGIN, 14 * mm, width, PAGE_H - MARGIN - 16 * mm, id="main", showBoundary=0)
        doc = BaseDocTemplate(buffer, pagesize=A4, title=f"{snapshot.student.roll_no} {snapshot.student.name}", author="GV OMR")
        doc.addPageTemplates([PageTemplate(id="scorecard", frames=[frame], onPage=_footer)])
        doc.build(story_for(snapshot, styles, width))
        return buffer.getvalue()

    return paint()


def main():
    db = SessionLocal()
    try:
        snapshot = build_snapshot(db, exam_id=21, sheet_id=53, audience="student")
    finally:
        db.close()
    data = render(snapshot)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(data)
    pages = _page_count(data)
    print("pages", pages, "bytes", len(data), "->", OUT)


if __name__ == "__main__":
    main()
