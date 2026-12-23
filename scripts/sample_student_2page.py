"""Draft 2-page student report for review. Not wired into the app yet."""

from __future__ import annotations

import os
import sys
from io import BytesIO
from pathlib import Path

os.environ.setdefault("OMR_STORAGE_ROOT", r"E:\OMR Test Data")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]

from reportlab.lib.colors import Color, HexColor, white
from reportlab.platypus import BaseDocTemplate, Flowable, Frame, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm

from app.analytics.pdf_report import (
    AMBER,
    FONT,
    FONT_BOLD,
    GREEN,
    GREY,
    HEAD_BG,
    KPI_BG,
    LINE,
    MARGIN,
    NAVY,
    PAGE_H,
    PAGE_W,
    RED,
    _actions_table,
    _category_summary,
    _chrome,
    _fmt_date,
    _hex,
    _p,
    _page_count,
    _pct,
    _priority_cards,
    _question_line,
    _recovery_cards,
    _register_fonts,
    _soft_table,
    _strength_label,
    _styles,
    _target_table,
    _topic_label,
    _union_line,
)
from reportlab.lib.enums import TA_RIGHT
from app.analytics.service import build_snapshot
from app.database import SessionLocal

OUT = ROOT / "docs" / "analytics-v2" / "samples" / "student-2page-draft.pdf"


class AccuracyCard(Flowable):
    def __init__(self, subjects, width: float):
        super().__init__()
        self.subjects = subjects
        self.box_width = width
        self.box_height = 8 + len(subjects) * 11

    def wrap(self, aw, ah):
        return self.box_width, self.box_height

    def draw(self):
        self.canv.setFillColor(HexColor("#F4F8FB"))
        self.canv.roundRect(0, 0, self.box_width, self.box_height, 3, fill=1, stroke=0)
        self.canv.setFillColor(NAVY)
        self.canv.setFont(FONT_BOLD, 8)
        self.canv.drawString(6, self.box_height - 11, "Subject-Wise Accuracy")
        y = self.box_height - 22
        label_w = 48
        pct_w = 34
        bar_w = self.box_width - label_w - pct_w - 8
        for subject in self.subjects:
            acc = 0 if subject.accuracy is None else max(0.0, min(100.0, float(subject.accuracy)))
            self.canv.setFillColor(NAVY)
            self.canv.setFont(FONT, 7)
            self.canv.drawString(6, y, subject.subject_name[:10])
            self.canv.setFillColor(HexColor("#E4EBEF"))
            self.canv.roundRect(label_w, y - 1, bar_w, 7, 2, fill=1, stroke=0)
            color = GREEN if acc >= 85 else AMBER if acc >= 70 else RED
            self.canv.setFillColor(color)
            self.canv.roundRect(label_w, y - 1, max(bar_w * acc / 100, 2), 7, 2, fill=1, stroke=0)
            self.canv.setFillColor(NAVY)
            self.canv.setFont(FONT_BOLD, 7)
            self.canv.drawRightString(self.box_width - 6, y, _pct(subject.accuracy))
            y -= 11


def _score_header(snapshot, styles, width: float) -> Table:
    student = snapshot.student
    score = snapshot.score
    klass = " ".join(
        part
        for part in (
            f"Class {student.class_name}" if student.class_name else "",
            f"Section {student.section}" if student.section else "",
            student.session,
        )
        if part
    )
    when = _fmt_date(snapshot.meta.exam_date)
    left = [
        Paragraph("Student Scorecard · Published Result", ParagraphStyle("kicker", fontName=FONT, fontSize=8, leading=10, textColor=GREY)),
        Paragraph(student.name, ParagraphStyle("nm", fontName=FONT_BOLD, fontSize=16, leading=18, textColor=NAVY)),
        _p(f"Roll {student.roll_no}" + (f" · {klass}" if klass else ""), styles["small"]),
        Paragraph(snapshot.meta.exam_name or "", ParagraphStyle("ex", fontName=FONT_BOLD, fontSize=10, leading=12, textColor=NAVY)),
        _p(" · ".join(part for part in (when, snapshot.meta.exam_type) if part), styles["muted"]),
    ]
    right = [
        Paragraph("Official Score", ParagraphStyle("ol", fontName=FONT, fontSize=8, leading=10, textColor=GREY, alignment=2)),
        Paragraph(
            f"{score.official_score:g} / {score.max_score:g}",
            ParagraphStyle("ov", fontName=FONT_BOLD, fontSize=14, leading=16, textColor=NAVY, alignment=2),
        ),
        Paragraph(_pct(score.percentage), ParagraphStyle("op", fontName=FONT, fontSize=9, leading=11, textColor=NAVY, alignment=2)),
    ]
    mid = AccuracyCard(snapshot.subjects, width * 0.38)
    table = Table([[left, mid, right]], colWidths=[width * 0.34, width * 0.42, width * 0.24])
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("BACKGROUND", (2, 0), (2, 0), KPI_BG),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("BOX", (2, 0), (2, 0), 0.4, LINE),
            ]
        )
    )
    return table


def _breakdown(snapshot, width: float) -> Table:
    score = snapshot.score
    rows = [["Subject", "Right", "Wrong", "Blank", "Invalid", "Score", "Accuracy"]]
    rows.append(
        [
            "Overall",
            str(score.right),
            str(score.wrong),
            str(score.skipped),
            str(score.invalid),
            f"{score.official_score:g} / {score.max_score:g}",
            _pct(score.accuracy),
        ]
    )
    for subject in snapshot.subjects:
        rows.append(
            [
                subject.subject_name,
                str(subject.right),
                str(subject.wrong),
                str(subject.skipped),
                str(subject.invalid),
                f"{subject.score:g}/{subject.max_score:g}",
                _pct(subject.accuracy),
            ]
        )
    weights = [0.22, 0.11, 0.12, 0.12, 0.12, 0.16, 0.15]
    return _soft_table(rows, [width * part for part in weights])


def _tight_flags(title: str, rows, styles, width: float) -> list:
    from xml.sax.saxutils import escape

    tiny = ParagraphStyle("tiny", parent=styles["cell"], fontSize=7, leading=8)
    head = ParagraphStyle("tinyh", parent=styles["cell_head"], fontSize=7, leading=8)
    body = [[_p(cell, head) for cell in ["Topic / Question IDs (S = Skip, W = Wrong)", "Guidance", "Gap"]]]
    if not rows:
        body.append([_p("None in this category", tiny), _p("—", tiny), _p("—", tiny)])
    for row in rows:
        guidance = row.peers.recommendation if row.peers and row.peers.recommendation else "Review this topic with the question references."
        if len(guidance) > 88:
            guidance = guidance[:85].rstrip() + "…"
        label = Paragraph(
            f"<b>{escape(_topic_label(row))}</b> · <font color='{_hex(GREY)}'>{escape(_question_line(row))}</font>",
            tiny,
        )
        body.append([label, Paragraph(escape(guidance), tiny), _p(f"{row.marks_gap:g}", tiny)])
    table = Table(body, colWidths=[width * 0.48, width * 0.40, width * 0.12], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
                ("LINEBELOW", (0, 0), (-1, -2), 0.2, LINE),
            ]
        )
    )
    return [_p(title, styles["h3"]), table]


def _keep_lines(snapshot, styles) -> list:
    from xml.sax.saxutils import escape

    kept = [row for row in snapshot.strengths if (row.accuracy or 0) >= 99 and row.questions]
    kept.sort(key=lambda row: (-len(row.questions), row.subject_name, _strength_label(row)))
    kept = kept[:8]
    if not kept:
        return [_p("No strength met the evidence rule.", styles["small"])]
    tiny = ParagraphStyle("keep", parent=styles["small"], fontSize=7.5, leading=9, spaceBefore=0, spaceAfter=0)
    lines = []
    for row in kept:
        questions = row.questions
        shown = questions[:10]
        extra = len(questions) - len(shown)
        q_text = "Q" + ", Q".join(str(n) for n in shown)
        if extra:
            q_text += f" +{extra}"
        lines.append(
            Paragraph(
                f"• <b>{escape(_strength_label(row))}</b> · {escape(row.subject_name)} · {round(row.accuracy):g}% · {q_text}",
                tiny,
            )
        )
    hidden = sum(1 for row in snapshot.strengths if (row.accuracy or 0) >= 99 and row.questions) - len(kept)
    if hidden > 0:
        lines.append(_p(f"+{hidden} more fully attempted strengths stay on the student scorecard.", styles["muted"]))
    return lines


def _with_budget(snapshot):
    data = snapshot.model_copy(deep=True)
    budget = dict(snapshot.page_budget or {})
    for key in ("both", "skip_only", "wrong_only"):
        rows = snapshot.flags.get(key, [])
        budget[f"source_{key}"] = len(rows)
        budget[f"marks_{key}"] = round(sum(row.marks_gap for row in rows), 2)
        budget[f"questions_{key}"] = sum(row.skip_count + row.wrong_count for row in rows)
    data.page_budget = budget
    return data


def _page_two(snapshot, styles, width: float) -> list:
    story: list = [
        _p("Learning Gaps | Topic Evidence", styles["h2"]),
        _p(_union_line(snapshot), styles["small"]),
        Spacer(1, 2),
        _category_summary(snapshot, styles, width),
    ]
    story.extend(_tight_flags("Common Topics | Combined Intervention", snapshot.flags.get("both", []), styles, width))
    story.extend(_tight_flags("Skip Only | Investigate Coverage And Confidence", snapshot.flags.get("skip_only", []), styles, width))
    story.extend(_tight_flags("Wrong Only | Targeted Error Correction", snapshot.flags.get("wrong_only", []), styles, width))
    story.append(_p("Ask about preparation, time, confidence and deliberate avoidance. These notes are not a diagnosis.", styles["note"]))
    story.append(_p("Counselling Priorities By Gap Type", styles["h3"]))
    story.append(_priority_cards(snapshot, styles, width))
    story.append(_p("Four Immediate Actions", styles["h3"]))
    story.append(_actions_table(snapshot, width))
    story.append(_p("Suggested Next Comparable Test Targets", styles["h2"]))
    story.append(_target_table(snapshot, width))
    return story


def _story(snapshot, styles, width: float) -> list:
    return [
        _score_header(snapshot, styles, width),
        Spacer(1, 4),
        _p("Subject Breakdown", styles["h2"]),
        _breakdown(snapshot, width),
        _p("Strengths To Keep", styles["h2"]),
        *_keep_lines(snapshot, styles),
        _p("Where The Marks Can Be Recovered", styles["h2"]),
        _recovery_cards(snapshot, styles, width),
        _p("Theoretical marks gap by subject; not a predicted score gain.", styles["note"]),
        PageBreak(),
        *_page_two(snapshot, styles, width),
    ]


def render(snapshot) -> bytes:
    _register_fonts()
    styles = _styles()
    styles["h2"].spaceBefore = 4
    styles["h2"].spaceAfter = 1
    styles["h3"].spaceBefore = 3
    styles["h3"].spaceAfter = 1
    width = PAGE_W - 2 * MARGIN

    def paint(total: int) -> bytes:
        out = BytesIO()
        frame = Frame(MARGIN, 12 * mm, width, PAGE_H - MARGIN - 14 * mm, id="main", showBoundary=0)
        doc = BaseDocTemplate(out, pagesize=(PAGE_W, PAGE_H), title=f"{snapshot.student.roll_no} draft", author="GV OMR")

        def _on_page(canvas, doc_):
            _chrome(canvas, doc_, snapshot, total)

        doc.addPageTemplates([PageTemplate(id="draft", frames=[frame], onPage=_on_page)])
        doc.build(_story(snapshot, styles, width))
        return out.getvalue()

    draft = paint(1)
    pages = _page_count(draft)
    return paint(pages) if pages != 1 else draft


def main() -> None:
    db = SessionLocal()
    try:
        snapshot = _with_budget(build_snapshot(db, exam_id=21, sheet_id=53, audience="student"))
    finally:
        db.close()
    data = render(snapshot)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(data)
    print("pages", _page_count(data), "bytes", len(data), "->", OUT)


if __name__ == "__main__":
    main()
