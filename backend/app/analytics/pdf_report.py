"""Static A4 Analytics 2.0 PDFs.

The page geometry follows the compact reference: glance header, three score
cards, counted outcome bars, subject table, recovery cards, then topic evidence.
Student single-test reports stay exactly two pages. The question map is omitted.
"""

from __future__ import annotations

from datetime import date
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.colors import Color, HexColor, white
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from .engine import compact_lists
from .rules import venn_union_count
from .schemas import AnalyticsSnapshot, ScoreSummary, SubjectSummary, TopicFlagRow
from .settings import AnalyticsSettings, allow

NAVY = HexColor("#183653")
GREEN = HexColor("#16856B")
AMBER = HexColor("#D99A27")
RED = HexColor("#C84949")
PURPLE = HexColor("#8055A5")
GREY = HexColor("#6D8491")
LINE = HexColor("#D5E0E6")
HEAD_BG = HexColor("#E7EEF2")
CARD_BG = HexColor("#F4F7FA")
KPI_BG = HexColor("#E8EEF3")
SKIP_BG = HexColor("#FBF6EA")
BOTH_BG = HexColor("#F6F1FA")
WRONG_BG = HexColor("#FBEDED")
PAGE_W, PAGE_H = A4
MARGIN = 10 * mm

_FONTS_READY = False
FONT = "Helvetica"
FONT_BOLD = "Helvetica-Bold"

_SHORT = {
    "physics": "Phy",
    "chemistry": "Chem",
    "botany": "Bot",
    "zoology": "Zoo",
    "biology": "Bio",
    "mathematics": "Maths",
    "maths": "Maths",
}


def _register_fonts() -> None:
    global _FONTS_READY, FONT, FONT_BOLD
    if _FONTS_READY:
        return
    regular = Path(r"C:\Windows\Fonts\arial.ttf")
    bold = Path(r"C:\Windows\Fonts\arialbd.ttf")
    if regular.exists() and bold.exists():
        pdfmetrics.registerFont(TTFont("AnalyticsArial", str(regular)))
        pdfmetrics.registerFont(TTFont("AnalyticsArial-Bold", str(bold)))
        FONT = "AnalyticsArial"
        FONT_BOLD = "AnalyticsArial-Bold"
    _FONTS_READY = True


def _styles() -> dict[str, ParagraphStyle]:
    _register_fonts()
    return {
        "name": ParagraphStyle("name", fontName=FONT_BOLD, fontSize=22, leading=25, textColor=NAVY),
        "glance": ParagraphStyle("glance", fontName=FONT_BOLD, fontSize=13, leading=16, textColor=NAVY, alignment=TA_RIGHT),
        "meta": ParagraphStyle("meta", fontName=FONT, fontSize=8.5, leading=11, textColor=NAVY),
        "h2": ParagraphStyle("h2", fontName=FONT_BOLD, fontSize=12, leading=15, textColor=NAVY, spaceBefore=7, spaceAfter=2),
        "h3": ParagraphStyle("h3", fontName=FONT_BOLD, fontSize=10.5, leading=13, textColor=NAVY, spaceBefore=6, spaceAfter=2),
        "body": ParagraphStyle("body", fontName=FONT, fontSize=9, leading=12, textColor=NAVY),
        "small": ParagraphStyle("small", fontName=FONT, fontSize=8, leading=10, textColor=NAVY),
        "muted": ParagraphStyle("muted", fontName=FONT, fontSize=8, leading=10, textColor=GREY),
        "cell": ParagraphStyle("cell", fontName=FONT, fontSize=8, leading=10, textColor=NAVY),
        "cell_head": ParagraphStyle("cell_head", fontName=FONT_BOLD, fontSize=8, leading=10, textColor=NAVY),
        "kpi_label": ParagraphStyle("kpi_label", fontName=FONT, fontSize=8, leading=10, textColor=GREY),
        "kpi_value": ParagraphStyle("kpi_value", fontName=FONT_BOLD, fontSize=16, leading=18, textColor=NAVY),
        "kpi_sub": ParagraphStyle("kpi_sub", fontName=FONT, fontSize=8, leading=10, textColor=NAVY),
        "card_title": ParagraphStyle("card_title", fontName=FONT, fontSize=8, leading=10, textColor=NAVY),
        "card_value": ParagraphStyle("card_value", fontName=FONT_BOLD, fontSize=12, leading=14, textColor=NAVY),
        "note": ParagraphStyle("note", fontName=FONT, fontSize=8, leading=10, textColor=NAVY, spaceBefore=2),
    }


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(text or ""), style)


def _hex(color: Color) -> str:
    return f"#{int(color.red * 255):02X}{int(color.green * 255):02X}{int(color.blue * 255):02X}"


def _pct(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "Unavailable"
    rounded = round(float(value), digits)
    if abs(rounded - round(rounded)) < 1e-9:
        return f"{rounded:.0f}%"
    text = f"{rounded:.{digits}f}".rstrip("0").rstrip(".")
    return f"{text}%"


def _fmt_date(value: date | None) -> str:
    if not value:
        return ""
    return f"{value.day} {value.strftime('%b')} {value.year}"


def _short(name: str) -> str:
    key = (name or "").strip().lower()
    if key in _SHORT:
        return _SHORT[key]
    if len(name) <= 8:
        return name
    return name[:3].title()


def _topic_name(row: TopicFlagRow | object) -> str:
    raw = getattr(row, "chapter_topic", "") or getattr(row, "path", "") or ""
    if "·" in raw:
        raw = raw.split("·")[-1].strip()
    return raw or "Untitled Topic"


def _topic_label(row) -> str:
    return f"{_short(row.subject_name)} | {_topic_name(row)}"


def _question_line(row: TopicFlagRow) -> str:
    skips = ", ".join(str(n) for n in row.skip_questions) or "-"
    wrongs = ", ".join(str(n) for n in row.wrong_questions) or "-"
    return f"S: {skips} | W: {wrongs}"


def _units(score: ScoreSummary) -> tuple[float, float] | None:
    if score.correct_marks is None or score.wrong_marks is None:
        return None
    blank = 0.0 if score.blank_marks is None else float(score.blank_marks)
    return float(score.correct_marks) - blank, float(score.correct_marks) - float(score.wrong_marks)


def _split_marks(skips: int, wrongs: int, gap: float, score: ScoreSummary) -> tuple[float, float] | None:
    units = _units(score)
    if units is None:
        return None
    skip_marks = skips * units[0]
    wrong_marks = wrongs * units[1]
    if abs(skip_marks + wrong_marks - gap) > 0.75:
        return None
    return skip_marks, wrong_marks


class CountBar(Flowable):
    """Horizontal stacked bar. Counts are drawn inside a segment when it is wide enough."""

    def __init__(self, segments: list[tuple[int, Color]], width: float, height: float = 12, show_counts: bool = True):
        super().__init__()
        self.segments = [(max(int(value), 0), color) for value, color in segments]
        self.bar_width = width
        self.bar_height = height
        self.show_counts = show_counts

    def wrap(self, aw, ah):
        return self.bar_width, self.bar_height

    def draw(self):
        total = sum(value for value, _color in self.segments)
        if total <= 0:
            self.canv.setFillColor(GREY)
            self.canv.roundRect(0, 0, self.bar_width, self.bar_height, 1.5, fill=1, stroke=0)
            return
        x = 0.0
        self.canv.setFont(FONT_BOLD, 7)
        for value, color in self.segments:
            if value <= 0:
                continue
            w = self.bar_width * value / total
            self.canv.setFillColor(color)
            self.canv.rect(x, 0, w + 0.3, self.bar_height, fill=1, stroke=0)
            if self.show_counts and w >= 6 * mm:
                self.canv.setFillColor(white)
                self.canv.drawCentredString(x + w / 2, max(self.bar_height / 2 - 2.6, 1), str(value))
            x += w


def _legend(styles) -> Paragraph:
    return Paragraph(
        f'<font color="{_hex(GREEN)}"><b>Correct</b></font>'
        f' / <font color="{_hex(RED)}"><b>Wrong</b></font>'
        f' / <font color="{_hex(AMBER)}"><b>Skipped</b></font>',
        styles["small"],
    )


def _soft_table(rows: list[list], widths: list[float]) -> Table:
    styles = _styles()
    header = [_p(str(cell), styles["cell_head"]) for cell in rows[0]]
    body = []
    for raw in rows[1:]:
        body.append([cell if hasattr(cell, "wrap") else _p(str(cell), styles["cell"]) for cell in raw])
    table = Table([header, *body], colWidths=widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
                ("TEXTCOLOR", (0, 0), (-1, -1), NAVY),
                ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LINEBELOW", (0, 0), (-1, 0), 0.6, HexColor("#C5D2D8")),
                ("LINEBELOW", (0, 1), (-1, -2), 0.25, LINE),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [white, HexColor("#F8FBFC")]),
            ]
        )
    )
    return table


def _chrome(canvas, doc, snapshot: AnalyticsSnapshot, page_total: int) -> None:
    canvas.saveState()
    if doc.page > 1:
        canvas.setFillColor(NAVY)
        canvas.rect(0, PAGE_H - 3.2 * mm, PAGE_W, 3.2 * mm, fill=1, stroke=0)
    canvas.setFillColor(NAVY)
    canvas.setFont(FONT, 8)
    audience = "Confidential" if snapshot.meta.audience == "student" else "Academic Diagnostic Report"
    right = f"{doc.page}/{page_total}"
    left = f"GV OMR Analytics 2.0 | {snapshot.student.name} | {audience}"
    available = PAGE_W - 2 * MARGIN - pdfmetrics.stringWidth(right, FONT, 8) - 8
    if pdfmetrics.stringWidth(left, FONT, 8) > available:
        stem = "GV OMR Analytics 2.0 | "
        tail = f" | {audience}"
        room = available - pdfmetrics.stringWidth(stem + tail + "...", FONT, 8)
        name = snapshot.student.name
        while name and pdfmetrics.stringWidth(name, FONT, 8) > room:
            name = name[:-1]
        left = f"{stem}{name.rstrip()}...{tail}"
    canvas.drawString(MARGIN, 6 * mm, left)
    canvas.drawRightString(PAGE_W - MARGIN, 6 * mm, right)
    canvas.restoreState()


def _meta_line(snapshot: AnalyticsSnapshot) -> str:
    student = snapshot.student
    klass = " ".join(
        part
        for part in (
            f"Class {student.class_name}" if student.class_name else "",
            f"Section {student.section}" if student.section else "",
        )
        if part
    )
    parts = [f"Roll {student.roll_no}" if student.roll_no else ""]
    if klass:
        parts.append(klass)
    if snapshot.meta.exam_type:
        parts.append(snapshot.meta.exam_type)
    if snapshot.meta.exam_name:
        parts.append(snapshot.meta.exam_name)
    when = _fmt_date(snapshot.meta.exam_date)
    if when:
        parts.append(when)
    return " | ".join(part for part in parts if part)


def _identity(snapshot: AnalyticsSnapshot, styles, width: float) -> Table:
    name_size = 22 if len(snapshot.student.name) < 28 else 15
    styles["name"].fontSize = name_size
    styles["name"].leading = name_size + 3
    left = [_p(snapshot.student.name, styles["name"]), _p(_meta_line(snapshot), styles["meta"])]
    right = [_p("Performance At A Glance", styles["glance"])]
    table = Table([[left, right]], colWidths=[width * 0.64, width * 0.36])
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
            ]
        )
    )
    return table


def _kpi_row(snapshot: AnalyticsSnapshot, styles, width: float) -> Table:
    score = snapshot.score
    attempts = score.right + score.wrong
    eligible = attempts + score.skipped
    cells = [
        ("Official Score", f"{score.official_score:g} / {score.max_score:g}", _pct(score.percentage)),
        ("Accuracy", _pct(score.accuracy), f"{score.right} / {attempts}" if attempts else "No valid attempts"),
        ("Attempt Rate", _pct(score.attempt_rate), f"{attempts} / {eligible}" if eligible else "No eligible questions"),
    ]
    row = []
    for label, value, sub in cells:
        row.append([_p(label, styles["kpi_label"]), _p(value, styles["kpi_value"]), _p(sub, styles["kpi_sub"])])
    table = Table([row], colWidths=[width / 3.0] * 3)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), KPI_BG),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LINEAFTER", (0, 0), (-2, 0), 0.4, white),
            ]
        )
    )
    return table


def _outcome_block(snapshot: AnalyticsSnapshot, styles, width: float) -> list:
    score = snapshot.score
    total = score.right + score.wrong + score.skipped
    headline = f"{total + score.invalid} Questions | {score.right} Correct, {score.wrong} Wrong, {score.skipped} Skipped"
    if score.invalid:
        headline += f", {score.invalid} Invalid"
    return [
        _p(headline, styles["h3"]),
        _legend(styles),
        Spacer(1, 2),
        CountBar([(score.right, GREEN), (score.wrong, RED), (score.skipped, AMBER)], width, height=14),
        Spacer(1, 4),
    ]


def _subject_table(snapshot: AnalyticsSnapshot, styles, width: float) -> Table:
    header = ["Subject", "Question Outcomes", "R / W / S", "Score", "Accuracy"]
    rows: list[list] = [header]
    bar_w = width * 0.28
    for subject in snapshot.subjects:
        rows.append(
            [
                subject.subject_name,
                CountBar([(subject.right, GREEN), (subject.wrong, RED), (subject.skipped, AMBER)], bar_w, height=11),
                f"{subject.right} / {subject.wrong} / {subject.skipped}",
                f"{subject.score:g}/{subject.max_score:g}",
                _pct(subject.accuracy),
            ]
        )
    if len(rows) == 1:
        rows.append(["Unavailable", "No subject scores", "—", "—", "—"])
    return _soft_table(rows, [width * 0.16, width * 0.32, width * 0.18, width * 0.18, width * 0.16])


def _gap_sentence(snapshot: AnalyticsSnapshot) -> str:
    score = snapshot.score
    parts: list[str] = []
    split = _split_marks(score.skipped, score.wrong, score.marks_gap, score)
    units = _units(score)
    if split and units:
        parts.append(
            f"{split[0]:g} from skips ({score.skipped} x {units[0]:g}) + "
            f"{split[1]:g} from wrong answers ({score.wrong} x {units[1]:g})."
        )
    ranked = sorted(snapshot.subjects, key=lambda row: (-row.marks_gap, row.subject_name))
    if len(ranked) >= 2 and score.marks_gap:
        pair = ranked[0].marks_gap + ranked[1].marks_gap
        share = 100 * pair / score.marks_gap
        parts.append(f"{ranked[0].subject_name} and {ranked[1].subject_name} account for {pair:g} marks ({share:.1f}%).")
    if score.invalid == 0 and score.grace == 0:
        parts.append("No invalid or grace questions.")
    else:
        parts.append(f"Invalid {score.invalid}. Grace {score.grace}. Invalid responses are not treated as skips.")
    parts.append("Recovery is a theoretical ceiling, not a forecast.")
    return " ".join(parts)


def _strength_skipped(row) -> int:
    if row.eligible <= row.right:
        return 0
    if row.accuracy is None or row.accuracy >= 99.5:
        return row.eligible - row.right
    if row.accuracy <= 0:
        return row.eligible - row.right
    attempts = round(row.right / (row.accuracy / 100.0))
    return max(0, row.eligible - attempts)


def _strength_table(snapshot: AnalyticsSnapshot, width: float) -> Table:
    header = ["Direct Topic Label", "Correct / Skipped", "Coverage"]
    rows: list[list] = [header]
    bar_w = width * 0.28
    for row in snapshot.strengths:
        skipped = _strength_skipped(row)
        coverage = "Unavailable" if row.coverage is None or not row.eligible else f"{row.right}/{row.eligible} = {round(row.coverage)}%"
        rows.append(
            [
                _topic_label(row),
                CountBar([(row.right, GREEN), (skipped, AMBER)], bar_w, height=11),
                coverage,
            ]
        )
    if len(rows) == 1:
        rows.append(["No strength met the evidence rule", "—", "Unavailable"])
    return _soft_table(rows, [width * 0.46, width * 0.32, width * 0.22])


def _strength_note(snapshot: AnalyticsSnapshot) -> str:
    partial = [row for row in snapshot.strengths if row.band == "partial"]
    if not partial:
        return "Maintain fully attempted strengths through revision. Validate small samples with new questions."
    names = ", ".join(_topic_name(row) for row in partial[:4])
    return (
        f"Partial strengths: {names} have perfect or high attempted accuracy with incomplete coverage. "
        "Maintain fully attempted strengths through revision; validate small samples with new questions. "
        "Direct parent tags exclude their descendants."
    )


def _recovery_cards(snapshot: AnalyticsSnapshot, styles, width: float) -> Table:
    subjects = snapshot.subjects or [
        SubjectSummary(
            subject_id=None,
            subject_name="Unavailable",
            right=0,
            wrong=0,
            skipped=0,
            invalid=0,
            score=0,
            max_score=0,
            accuracy=None,
            marks_gap=0,
        )
    ]
    n = len(subjects)
    columns = min(n, 4)
    gap = 2.2 * mm
    col_w = (width - gap * (columns - 1)) / columns
    bar_w = max(col_w - 12, 20)
    row: list = []
    widths: list[float] = []
    for index, subject in enumerate(subjects):
        split = _split_marks(subject.skipped, subject.wrong, subject.marks_gap, snapshot.score)
        if split:
            bar = CountBar([(int(round(split[0])), AMBER), (int(round(split[1])), RED)], bar_w, height=8, show_counts=False)
            caption = f"{split[0]:g} Skip / {split[1]:g} Wrong"
        else:
            bar = CountBar([(subject.skipped, AMBER), (subject.wrong, RED)], bar_w, height=8, show_counts=False)
            caption = f"{subject.skipped} Skip / {subject.wrong} Wrong"
        row.append(
            [
                _p(subject.subject_name, styles["card_title"]),
                _p(f"{subject.marks_gap:g} Marks", styles["card_value"]),
                Spacer(1, 2),
                bar,
                Spacer(1, 2),
                _p(caption, styles["small"]),
            ]
        )
        widths.append(col_w)
        if index != n - 1 and (index + 1) % columns != 0:
            row.append("")
            widths.append(gap)
    table = Table([row], colWidths=widths)
    commands = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("BACKGROUND", (0, 0), (-1, -1), CARD_BG),
    ]
    for index, _width in enumerate(widths):
        if widths[index] == gap:
            commands.append(("BACKGROUND", (index, 0), (index, 0), white))
            commands.append(("LEFTPADDING", (index, 0), (index, 0), 0))
            commands.append(("RIGHTPADDING", (index, 0), (index, 0), 0))
    table.setStyle(TableStyle(commands))
    return table


def _topic_paragraph(row: TopicFlagRow, styles) -> Paragraph:
    return Paragraph(
        f"{escape(_topic_label(row))}<br/><font size='7' color='{_hex(GREY)}'>{escape(_question_line(row))}</font>",
        styles["cell"],
    )


def _flag_table(title: str, rows: list[TopicFlagRow], styles, width: float, *, detailed: bool) -> list:
    story: list = [_p(title, styles["h3"])]
    if detailed:
        header = ["Topic / Question IDs (S = Skip, W = Wrong)", "Peer Responses R / W / S", "Correct %", "Gap"]
        body: list[list] = [header]
        bar_w = width * 0.26
        for row in rows:
            peers = row.peers
            if not peers or peers.suppressed or not peers.response_denominator:
                signal: object = "Cohort too small" if peers and peers.suppressed else "Unavailable"
            else:
                signal = CountBar(
                    [(peers.peer_right, GREEN), (peers.peer_wrong, RED), (peers.peer_left, AMBER)],
                    bar_w,
                    height=11,
                )
            if peers and not peers.suppressed and peers.response_denominator:
                share = "—" if peers.correct_share is None else f"{peers.correct_share:.0f}%"
                correct = f"{peers.peer_right}/{peers.response_denominator} ({share})"
            else:
                correct = "—"
            body.append([_topic_paragraph(row, styles), signal, correct, f"{row.marks_gap:g}"])
        if len(body) == 1:
            body.append(["None in this category", "—", "—", "—"])
        story.append(_soft_table(body, [width * 0.40, width * 0.30, width * 0.18, width * 0.12]))
    else:
        header = ["Topic / Question IDs (S = Skip, W = Wrong)", "Guidance", "Gap"]
        body = [header]
        for row in rows:
            guidance = row.peers.recommendation if row.peers and row.peers.recommendation else "Review this topic with the question references."
            body.append([_topic_paragraph(row, styles), guidance, f"{row.marks_gap:g}"])
        if len(body) == 1:
            body.append(["None in this category", "—", "—"])
        story.append(_soft_table(body, [width * 0.46, width * 0.42, width * 0.12]))
    return story


def _category_summary(snapshot: AnalyticsSnapshot, styles, width: float) -> Table:
    specs = (("Skip Only", "skip_only"), ("Both", "both"), ("Wrong Only", "wrong_only"))
    cells = []
    for title, key in specs:
        topics = int(snapshot.page_budget.get(f"source_{key}", len(snapshot.flags.get(key, []))))
        questions = int(snapshot.page_budget.get(f"questions_{key}", 0))
        marks = snapshot.page_budget.get(f"marks_{key}", 0)
        cells.append(
            [
                _p(title, styles["cell_head"]),
                _p(f"{topics} topics | {questions} questions | {marks:g} marks", styles["cell"]),
            ]
        )
    table = Table([cells], colWidths=[width / 3.0] * 3)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), HEAD_BG),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LINEAFTER", (0, 0), (-2, 0), 0.4, white),
            ]
        )
    )
    return table


def _priority_cards(snapshot: AnalyticsSnapshot, styles, width: float) -> Table:
    specs = (
        ("Skip Only", "skip_only", "Check time and confidence.", AMBER, SKIP_BG),
        ("Both", "both", "Review concepts and practice.", PURPLE, BOTH_BG),
        ("Wrong Only", "wrong_only", "Review incorrect answers.", RED, WRONG_BG),
    )
    cells = []
    for title, key, line, _color, _bg in specs:
        marks = snapshot.page_budget.get(f"marks_{key}", 0)
        cells.append([_p(title, styles["card_title"]), _p(f"{marks:g} Marks", styles["card_value"]), _p(line, styles["small"])])
    gap = 2.2 * mm
    col_w = (width - 2 * gap) / 3
    table = Table(
        [[cells[0], "", cells[1], "", cells[2]]],
        colWidths=[col_w, gap, col_w, gap, col_w],
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), SKIP_BG),
                ("BACKGROUND", (2, 0), (2, 0), BOTH_BG),
                ("BACKGROUND", (4, 0), (4, 0), WRONG_BG),
                ("LINEBEFORE", (0, 0), (0, 0), 3, AMBER),
                ("LINEBEFORE", (2, 0), (2, 0), 3, PURPLE),
                ("LINEBEFORE", (4, 0), (4, 0), 3, RED),
                ("BACKGROUND", (1, 0), (1, 0), white),
                ("BACKGROUND", (3, 0), (3, 0), white),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (1, 0), (1, 0), 0),
                ("RIGHTPADDING", (1, 0), (1, 0), 0),
                ("LEFTPADDING", (3, 0), (3, 0), 0),
                ("RIGHTPADDING", (3, 0), (3, 0), 0),
                ("BOX", (0, 0), (0, 0), 0.4, HexColor("#E4D3A4")),
                ("BOX", (2, 0), (2, 0), 0.4, HexColor("#D9CCE6")),
                ("BOX", (4, 0), (4, 0), 0.4, HexColor("#E7C4C4")),
            ]
        )
    )
    return table


def _scenario_table(snapshot: AnalyticsSnapshot, width: float) -> Table:
    rows: list[list] = [["Converted To Correct", "Gain", "Illustrative Score"]]
    shown = [row for row in snapshot.scenarios if row.converted_skips or row.converted_wrongs]
    if not shown:
        shown = list(snapshot.scenarios)
    for row in shown:
        bits = []
        if row.converted_skips:
            bits.append(f"{row.converted_skips} skipped")
        if row.converted_wrongs:
            bits.append(f"{row.converted_wrongs} wrong")
        label = " + ".join(bits) if bits else row.label
        rows.append([label, f"{row.gain:g}", f"{row.projected_score:g}"])
    if len(rows) == 1:
        rows.append(["Unavailable", "—", "—"])
    return _soft_table(rows, [width * 0.46, width * 0.22, width * 0.32])


def _history_line(snapshot: AnalyticsSnapshot) -> str:
    if snapshot.history_available and snapshot.history:
        bits = [
            f"{point.exam_name}: {point.score:g}/{point.max_score:g} ({_pct(point.percentage)})"
            for point in snapshot.history
            if point.comparable
        ]
        return "Comparable earlier tests only. " + " · ".join(bits)
    return "Historical comparison is unavailable. Missing earlier tests are not shown as zero."


def _standing_line(snapshot: AnalyticsSnapshot) -> str | None:
    standing = snapshot.standing
    if standing is None:
        if snapshot.meta.audience == "admin":
            return "Cohort standing is unavailable for this result."
        return None
    if snapshot.meta.audience == "student":
        if not (standing.shown and (standing.rank is not None or standing.percentile is not None)):
            return None
        bits = []
        if standing.rank is not None:
            bits.append(f"internal rank {standing.rank} of {standing.cohort_size}")
        if standing.percentile is not None:
            bits.append(f"internal percentile {standing.percentile:.1f}")
        return " · ".join(bits) + ". This is not a national percentile."
    if not standing.shown:
        return "Rank and percentile are hidden for this exam policy or the cohort is below the minimum."
    bits = []
    if standing.rank is not None:
        bits.append(f"competition rank {standing.rank}")
    if standing.percentile is not None:
        bits.append(f"internal percentile {standing.percentile:.1f}")
    bits.extend([f"Cohort {standing.cohort_name}", f"n={standing.cohort_size}", f"method {standing.method}"])
    if standing.batch_average is not None:
        bits.append(f"batch average {standing.batch_average:g}")
    if standing.batch_highest is not None:
        bits.append(f"batch highest {standing.batch_highest:g}")
    return " · ".join(bits)


def _performance(snapshot: AnalyticsSnapshot, styles, width: float) -> list:
    story: list = [
        _identity(snapshot, styles, width),
        Spacer(1, 6),
        _kpi_row(snapshot, styles, width),
        Spacer(1, 6),
    ]
    story.extend(_outcome_block(snapshot, styles, width))
    story.append(_p("Subject Performance", styles["h2"]))
    story.append(_subject_table(snapshot, styles, width))
    story.append(_p(f"{snapshot.score.marks_gap:g} Marks Below Maximum", styles["h2"]))
    story.append(_p(_gap_sentence(snapshot), styles["small"]))
    story.append(_p("Strengths To Maintain | 100% Attempted Accuracy", styles["h2"]))
    story.append(_strength_table(snapshot, width))
    story.append(_p(_strength_note(snapshot), styles["note"]))
    story.append(_p("Where The Marks Can Be Recovered", styles["h2"]))
    story.append(_recovery_cards(snapshot, styles, width))
    story.append(_p("Theoretical marks gap by subject; not a predicted score gain.", styles["note"]))
    story.append(_p(_history_line(snapshot), styles["note"]))
    standing = _standing_line(snapshot)
    if standing:
        story.append(_p(standing, styles["note"]))
    score = snapshot.score
    if snapshot.meta.audience == "admin" and score.discrepancy is not None and abs(score.discrepancy) > 0.009:
        story.append(
            _p(
                f"Official score {score.official_score:g} differs from recomputed {score.recomputed_score:g} "
                f"by {score.discrepancy:g}. The official published score is shown.",
                styles["note"],
            )
        )
    return story


def _union_line(snapshot: AnalyticsSnapshot) -> str:
    both = int(snapshot.page_budget.get("source_both", len(snapshot.flags.get("both", []))))
    skip_only = int(snapshot.page_budget.get("source_skip_only", len(snapshot.flags.get("skip_only", []))))
    wrong_only = int(snapshot.page_budget.get("source_wrong_only", len(snapshot.flags.get("wrong_only", []))))
    union = venn_union_count(skip_only=skip_only, both=both, wrong_only=wrong_only)
    return (
        f"{union} distinct direct topic labels, union {union}. "
        "Presence of an error is not a severity threshold."
    )


def _learning(snapshot: AnalyticsSnapshot, settings: AnalyticsSettings, styles, width: float, *, detailed: bool) -> list:
    story: list = [
        _p("Learning Gaps | Topic Evidence", styles["h2"]),
        _p(_union_line(snapshot), styles["small"]),
        Spacer(1, 3),
        _category_summary(snapshot, styles, width),
    ]
    if detailed:
        story.extend([Spacer(1, 2), _legend(styles)])
    story.extend(_flag_table("Common Topics | Combined Intervention", snapshot.flags.get("both", []), styles, width, detailed=detailed))
    story.extend(
        _flag_table(
            "Skip Only | Investigate Coverage And Confidence",
            snapshot.flags.get("skip_only", []),
            styles,
            width,
            detailed=detailed,
        )
    )
    story.extend(
        _flag_table(
            "Wrong Only | Targeted Error Correction",
            snapshot.flags.get("wrong_only", []),
            styles,
            width,
            detailed=detailed,
        )
    )
    if detailed:
        story.append(
            _p(
                "Peer bars use other students on the same flagged questions. Multiple questions produce multiple responses per peer. "
                "Low peer correct rates suggest shared difficulty or a question-quality issue. Higher rates suggest looking at this student's preparation first. "
                "Peer performance is not whole-topic mastery.",
                styles["note"],
            )
        )
    else:
        story.append(
            _p(
                "Ask about preparation, time, confidence and deliberate avoidance. These notes are not a diagnosis.",
                styles["note"],
            )
        )
    story.append(Spacer(1, 4))
    story.append(_p("Counselling Priorities By Gap Type", styles["h3"]))
    story.append(_priority_cards(snapshot, styles, width))
    story.append(_p("Static Improvement Scenarios", styles["h2"]))
    story.append(_p("These conversions use this test's marking scheme. They do not predict the next score.", styles["small"]))
    story.append(_scenario_table(snapshot, width))
    story.append(_p("Suggested Next Comparable Test Targets", styles["h2"]))
    if snapshot.target_approved and snapshot.target_label:
        story.append(_p(f"Approved target: {snapshot.target_label}", styles["body"]))
    elif snapshot.target_label:
        story.append(_p(f"Suggestion, not an approved target: {snapshot.target_label}", styles["body"]))
    else:
        story.append(
            _p(
                "No approved target yet. A counsellor can set one in the student profile. This line is a suggestion only.",
                styles["body"],
            )
        )
    actions = snapshot.actions if snapshot.meta.audience == "admin" else [row for row in snapshot.actions if row.shared]
    if actions:
        story.append(_p("Four Immediate Actions" if len(actions) >= 4 else "Immediate Actions", styles["h3"]))
        for index, action in enumerate(actions[:4], start=1):
            due = action.due_date.isoformat() if action.due_date else "no due date"
            story.append(_p(f"{index:02d}  {action.label} · {action.status.replace('_', ' ')} · {due}", styles["small"]))
    elif snapshot.priorities:
        story.append(_p("Immediate Actions", styles["h3"]))
        for index, row in enumerate(snapshot.priorities[:4], start=1):
            action = row.action or "Use the question references with a teacher."
            story.append(_p(f"{index:02d}  {row.subject_name} · {row.label}. {action}", styles["small"]))
    story.append(_p("Follow-Up In The Student Profile", styles["h3"]))
    story.append(
        _p(
            "Record verified error reasons, revision and reassessment in the student profile. "
            "Use new questions testing the same concepts. No interactive controls are included in this PDF.",
            styles["small"],
        )
    )
    if snapshot.meta.omitted_topic_count:
        noun = "two-page report" if snapshot.meta.audience == "student" else "page limit"
        story.append(
            _p(
                f"{snapshot.meta.omitted_topic_count} lower-priority topic row(s) are not on this {noun}. "
                "The student profile keeps the full list.",
                styles["note"],
            )
        )
    for note in snapshot.meta.limitations[:3]:
        if note == "Historical comparison is unavailable.":
            continue
        story.append(_p(note, styles["note"]))
    return story


def _chapters(snapshot: AnalyticsSnapshot, styles, width: float) -> list:
    story: list = [_p("Chapter-Level Marks Opportunity", styles["h2"])]
    if not snapshot.chapters:
        story.append(_p("Chapter rollup is unavailable because no tagged gap was found.", styles["body"]))
        return story
    rows = [["Chapter", "Skip", "Wrong", "Marks Gap"]]
    for cell in snapshot.chapters:
        label = cell.chapter if cell.subject_name.lower() in cell.chapter.lower() else f"{cell.subject_name} · {cell.chapter}"
        rows.append([label, str(cell.skip_count), str(cell.wrong_count), f"{cell.marks_gap:g}"])
    story.append(_soft_table(rows, [width * 0.52, width * 0.14, width * 0.14, width * 0.20]))
    story.append(
        _p(
            "Each flagged question is counted once. Do not add parent and child topic totals without deduplication.",
            styles["note"],
        )
    )
    return story


def _fit_snapshot(snapshot: AnalyticsSnapshot, *, flag_cap=None, strength_cap=None, priority_cap=None, chapter_cap=None):
    strengths, flags, priorities, chapters, omitted = compact_lists(
        strengths=list(snapshot.strengths),
        flags={key: list(rows) for key, rows in snapshot.flags.items()},
        priorities=list(snapshot.priorities),
        chapters=list(snapshot.chapters),
        audience=snapshot.meta.audience,
        flag_cap=flag_cap,
        strength_cap=strength_cap,
        priority_cap=priority_cap,
        chapter_cap=chapter_cap,
    )
    data = snapshot.model_copy(deep=True)
    budget = dict(snapshot.page_budget or {})
    for key in ("both", "skip_only", "wrong_only"):
        rows = snapshot.flags.get(key, [])
        budget[f"source_{key}"] = len(rows)
        budget[f"marks_{key}"] = round(sum(row.marks_gap for row in rows), 2)
        budget[f"questions_{key}"] = sum(row.skip_count + row.wrong_count for row in rows)
    data.page_budget = budget
    data.strengths = strengths
    data.flags = flags
    data.priorities = priorities
    data.chapters = chapters
    data.meta.omitted_topic_count = omitted
    return data


def _student_story(snapshot: AnalyticsSnapshot, settings: AnalyticsSettings, styles, width: float) -> list:
    return [
        *_performance(snapshot, styles, width),
        PageBreak(),
        *_learning(snapshot, settings, styles, width, detailed=False),
    ]


def _admin_story(snapshot: AnalyticsSnapshot, settings: AnalyticsSettings, styles, width: float) -> list:
    detailed = allow(settings, "detailed_peer_charts", "admin")
    story = [
        *_performance(snapshot, styles, width),
        PageBreak(),
        *_learning(snapshot, settings, styles, width, detailed=detailed),
        *_chapters(snapshot, styles, width),
    ]
    if allow(settings, "confidential_notes", "admin") and snapshot.confidential_notes:
        story.append(_p("Confidential Notes", styles["h2"]))
        for note in snapshot.confidential_notes:
            story.append(_p(note, styles["body"]))
    if snapshot.legacy_strengths:
        story.append(_p("Legacy strength names kept for comparison: " + "; ".join(snapshot.legacy_strengths[:8]), styles["small"]))
    return story


def _page_count(data: bytes) -> int:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(data)
    try:
        return len(document)
    finally:
        document.close()


def _render(snapshot: AnalyticsSnapshot, settings: AnalyticsSettings, page_total: int) -> bytes:
    _register_fonts()
    styles = _styles()
    width = PAGE_W - 2 * MARGIN
    buffer = BytesIO()
    frame = Frame(MARGIN, 12 * mm, width, PAGE_H - MARGIN - 14 * mm, id="main", showBoundary=0)
    doc = BaseDocTemplate(
        buffer,
        pagesize=A4,
        title=f"{snapshot.student.roll_no} analytics",
        author="GV OMR Analytics 2.0",
    )

    def _on_page(canvas, doc_):
        _chrome(canvas, doc_, snapshot, page_total)

    template_id = "student" if snapshot.meta.audience == "student" else "admin"
    doc.addPageTemplates([PageTemplate(id=template_id, frames=[frame], onPage=_on_page)])
    story = _student_story(snapshot, settings, styles, width) if snapshot.meta.audience == "student" else _admin_story(snapshot, settings, styles, width)
    doc.build(story)
    return buffer.getvalue()


def build_report_pdf(snapshot: AnalyticsSnapshot, settings: AnalyticsSettings | None = None) -> tuple[bytes, int]:
    """Render a static PDF. Student single-test output is forced to exactly two pages."""
    cfg = settings or AnalyticsSettings()
    audience = snapshot.meta.audience

    def paint(fitted: AnalyticsSnapshot) -> tuple[bytes, int]:
        draft = _render(fitted, cfg, page_total=1)
        pages = _page_count(draft)
        if pages == 1:
            return draft, pages
        return _render(fitted, cfg, page_total=pages), pages

    if audience == "student":
        caps = [
            (None, None, None, None),
            (4, 6, 3, 4),
            (3, 4, 3, 3),
            (3, 3, 3, 2),
            (2, 2, 3, 2),
            (1, 2, 2, 1),
        ]
        best = None
        for flag_cap, strength_cap, priority_cap, chapter_cap in caps:
            fitted = _fit_snapshot(
                snapshot,
                flag_cap=flag_cap,
                strength_cap=strength_cap,
                priority_cap=priority_cap,
                chapter_cap=chapter_cap,
            )
            data, pages = paint(fitted)
            best = (data, pages)
            if pages <= 2:
                return data, pages
        return best if best else paint(_fit_snapshot(snapshot, flag_cap=1, strength_cap=2, priority_cap=2, chapter_cap=1))
    data, pages = paint(_fit_snapshot(snapshot))
    if pages <= cfg.rules.admin_page_max:
        return data, pages
    for flag_cap, strength_cap, priority_cap, chapter_cap in (
        (5, 6, 8, 6),
        (3, 4, 5, 4),
        (2, 3, 3, 3),
    ):
        fitted = _fit_snapshot(
            snapshot,
            flag_cap=flag_cap,
            strength_cap=strength_cap,
            priority_cap=priority_cap,
            chapter_cap=chapter_cap,
        )
        data, pages = paint(fitted)
        if pages <= cfg.rules.admin_page_max:
            return data, pages
    return data, pages


def pdf_text(data: bytes) -> str:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(data)
    try:
        parts = []
        for index in range(len(document)):
            page = document[index]
            textpage = page.get_textpage()
            parts.append(textpage.get_text_bounded())
            textpage.close()
            page.close()
        return "\n".join(parts)
    finally:
        document.close()
