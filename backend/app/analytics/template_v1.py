"""Student Report Template V1.0.

Visual master: GV_Student_Analytics_Topic_Guidance.pdf.
Exactly two A4 portrait pages. Native ReportLab text and vector graphics.
"""

from __future__ import annotations

import os
from io import BytesIO

from reportlab.lib.colors import Color, HexColor, white
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    CondPageBreak,
    Frame,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from .guidance import resolve_guidance
from .pdf_report import FONT, FONT_BOLD, _find_font_pair, _register_fonts
from .schemas import AnalyticsSnapshot, StrengthRow, SubjectSummary, TopicFlagRow

TEMPLATE_ID = "student-report-v1.0"

INK = HexColor("#263746")
MUTED = HexColor("#647581")
LINE = HexColor("#d5dee3")
HEAD = HexColor("#e7eef2")
PALE = HexColor("#f4f7f9")
SCORE_BG = HexColor("#e4ebf0")
TEAL = HexColor("#1c7c6e")
AMBER = HexColor("#e8920f")
RED = HexColor("#d64545")
TRACK = HexColor("#e5eef0")

LABEL_HEX = {
    "Consolidate": "#1C7C6E",
    "Revise": "#A67C00",
    "Correct": "#B44545",
    "Teacher support": "#6D4F96",
    "Timed Practice": "#3E5870",
}
ACTION_COLOR = {
    "Reduce Skips": AMBER,
    "Improve Accuracy": TEAL,
    "Correct Errors": RED,
    "Maintain Strengths": TEAL,
}

_SUBJECT_CODE = {
    "physics": "Phy",
    "chemistry": "Chem",
    "botany": "Bot",
    "zoology": "Zoo",
    "biology": "Bio",
    "maths": "Math",
    "mathematics": "Math",
}


def _styles() -> dict[str, ParagraphStyle]:
    return {
        "kicker": ParagraphStyle("v1kicker", fontName=FONT, fontSize=7, leading=9, textColor=MUTED),
        "name": ParagraphStyle("v1name", fontName=FONT_BOLD, fontSize=13, leading=15, textColor=INK),
        "meta": ParagraphStyle("v1meta", fontName=FONT, fontSize=7.5, leading=9.5, textColor=INK),
        "exam": ParagraphStyle("v1exam", fontName=FONT_BOLD, fontSize=8, leading=10, textColor=INK),
        "h": ParagraphStyle("v1h", fontName=FONT_BOLD, fontSize=8.5, leading=11, textColor=INK),
        "note": ParagraphStyle("v1note", fontName=FONT, fontSize=6.5, leading=8, textColor=MUTED),
        "cell": ParagraphStyle("v1cell", fontName=FONT, fontSize=6.6, leading=8, textColor=INK),
        "cellb": ParagraphStyle("v1cellb", fontName=FONT_BOLD, fontSize=6.6, leading=8, textColor=INK),
        "head": ParagraphStyle("v1head", fontName=FONT_BOLD, fontSize=6.4, leading=8, textColor=INK),
        "right": ParagraphStyle("v1right", fontName=FONT, fontSize=6.6, leading=8, textColor=INK, alignment=TA_RIGHT),
        "rightb": ParagraphStyle("v1rightb", fontName=FONT_BOLD, fontSize=6.6, leading=8, textColor=INK, alignment=TA_RIGHT),
        "guide": ParagraphStyle("v1guide", fontName=FONT, fontSize=6.5, leading=8, textColor=INK),
        "sub": ParagraphStyle("v1sub", fontName=FONT, fontSize=6.2, leading=7.6, textColor=MUTED),
        "center": ParagraphStyle("v1center", fontName=FONT_BOLD, fontSize=7, leading=9, textColor=INK, alignment=TA_CENTER),
    }


def _esc(value: object) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _num(value: float) -> str:
    rounded = round(float(value), 2)
    if abs(rounded - round(rounded)) < 0.001:
        return str(int(round(rounded)))
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def _pct(part: float, whole: float) -> str:
    if whole <= 0:
        return "—"
    return f"{part / whole * 100:.2f}%"


def _code(subject: str) -> str:
    return _SUBJECT_CODE.get(subject.strip().lower(), subject[:3] or "—")


def _parts(row: TopicFlagRow | StrengthRow) -> list[str]:
    """Chapter topic uses ›. The syllabus path is longer and is not printed."""
    raw = (row.chapter_topic or "").strip()
    if "›" in raw:
        parts = [part.strip() for part in raw.split("›") if part.strip()]
    elif ">" in raw:
        parts = [part.strip() for part in raw.split(">") if part.strip()]
    elif "·" in raw:
        parts = [part.strip() for part in raw.split("·") if part.strip()]
    elif "/" in raw:
        parts = [part.strip() for part in raw.split("/") if part.strip()]
    else:
        parts = [raw] if raw else []
    if not parts and row.path:
        parts = [part.strip() for part in row.path.split("/") if part.strip()]
        if parts and parts[0].lower() == (row.subject_name or "").strip().lower():
            parts = parts[1:]
    return parts or ["Topic"]


def _leaf(row: TopicFlagRow | StrengthRow) -> str:
    leaf = _parts(row)[-1]
    if ":" in leaf:
        tail = leaf.split(":")[-1].strip()
        if tail:
            return tail
    return leaf


def _subtitle(row: TopicFlagRow) -> str:
    parts = _parts(row)
    if len(parts) <= 1:
        return ""
    return " / ".join(parts[:-1])


def _direct_tag(row: StrengthRow, rows: list[StrengthRow]) -> str:
    leaf = _leaf(row)
    raw = row.chapter_topic or ""
    if "›" in raw or ">" in raw or "·" in raw:
        return leaf
    prefix = leaf + " ›"
    if any((other.chapter_topic or "").startswith(prefix) for other in rows if other is not row):
        return f"{leaf} (direct tag)"
    return leaf


def _question_refs(row: TopicFlagRow) -> str:
    parts = []
    if row.skip_questions:
        parts.append("S" + ",".join(str(number) for number in row.skip_questions))
    if row.wrong_questions:
        parts.append("W" + ",".join(str(number) for number in row.wrong_questions))
    return "; ".join(parts) or "—"


def _units(snapshot: AnalyticsSnapshot) -> tuple[float, float]:
    correct = float(snapshot.score.correct_marks if snapshot.score.correct_marks is not None else 4)
    wrong = float(snapshot.score.wrong_marks if snapshot.score.wrong_marks is not None else -1)
    blank = float(snapshot.score.blank_marks if snapshot.score.blank_marks is not None else 0)
    return max(correct - blank, 0), max(correct - wrong, 0)


def _partial_keys(snapshot: AnalyticsSnapshot) -> set[str]:
    from .guidance import topic_key

    keys = set()
    for row in snapshot.strengths:
        coverage = row.coverage if row.coverage is not None else 100
        if row.band == "partial" or coverage < 99:
            keys.add(topic_key(_leaf(row)))
    return keys


def _guidance(row: TopicFlagRow, snapshot: AnalyticsSnapshot, library: dict | None) -> tuple[str, str]:
    share = None
    if row.peers and not row.peers.suppressed:
        share = row.peers.correct_share
    from .guidance import topic_key

    label, text, _source = resolve_guidance(
        topic=_leaf(row),
        category=row.category,
        correct_share=share,
        partial_strength=topic_key(_leaf(row)) in _partial_keys(snapshot),
        library=library,
    )
    return label, text


from reportlab.platypus import Flowable


class ScoreBox(Flowable):
    def __init__(self, score: float, maximum: float, percent: str, width: float, height: float):
        super().__init__()
        self.score = score
        self.maximum = maximum
        self.percent = percent
        self.box_width = width
        self.box_height = height

    def wrap(self, aw, ah):
        return self.box_width, self.box_height

    def draw(self):
        canvas = self.canv
        canvas.setFillColor(SCORE_BG)
        canvas.roundRect(0, 0, self.box_width, self.box_height, 5, fill=1, stroke=0)
        canvas.setFillColor(MUTED)
        canvas.setFont(FONT, 7)
        canvas.drawCentredString(self.box_width / 2, self.box_height - 14, "Official Score")
        canvas.setFillColor(INK)
        canvas.setFont(FONT_BOLD, 18)
        canvas.drawCentredString(self.box_width / 2, self.box_height - 36, _num(self.score))
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.6)
        mid = self.box_height - 44
        canvas.line(self.box_width * 0.28, mid, self.box_width * 0.72, mid)
        canvas.setFont(FONT_BOLD, 16)
        canvas.drawCentredString(self.box_width / 2, self.box_height - 62, _num(self.maximum))
        canvas.setFillColor(TEAL)
        canvas.setFont(FONT_BOLD, 9)
        canvas.drawCentredString(self.box_width / 2, 10, self.percent)


class RecoveryStrip(Flowable):
    def __init__(self, cards: list[dict], width: float):
        super().__init__()
        self.cards = cards
        self.strip_width = width
        self.strip_height = 58

    def wrap(self, aw, ah):
        return self.strip_width, self.strip_height

    def draw(self):
        canvas = self.canv
        count = max(len(self.cards), 1)
        gap = 5
        width = (self.strip_width - gap * (count - 1)) / count
        for index, card in enumerate(self.cards):
            x = index * (width + gap)
            canvas.setFillColor(PALE)
            canvas.roundRect(x, 0, width, self.strip_height, 4, fill=1, stroke=0)
            canvas.setFillColor(INK)
            canvas.setFont(FONT_BOLD, 7)
            title = f"{index + 1}. {card['subject']}"
            canvas.drawString(x + 6, self.strip_height - 12, title[:28])
            canvas.setFont(FONT_BOLD, 8)
            canvas.drawRightString(x + width - 6, self.strip_height - 12, f"{card['gap']} Marks")
            skip = card["skip_marks"]
            wrong = card["wrong_marks"]
            total = skip + wrong or 1
            bar_x = x + 6
            bar_w = width - 12
            bar_y = 26
            canvas.setFillColor(TRACK)
            canvas.roundRect(bar_x, bar_y, bar_w, 5, 2, fill=1, stroke=0)
            skip_w = bar_w * skip / total
            if skip_w:
                canvas.setFillColor(AMBER)
                canvas.rect(bar_x, bar_y, max(skip_w, 1), 5, fill=1, stroke=0)
            if wrong:
                canvas.setFillColor(RED)
                canvas.rect(bar_x + skip_w, bar_y, max(bar_w - skip_w, 1), 5, fill=1, stroke=0)
            canvas.setFillColor(MUTED)
            canvas.setFont(FONT, 6.2)
            error_label = "wrong/invalid" if card.get("has_invalid") else "wrong"
            canvas.drawString(x + 6, 16, f"{_num(skip)} skipped / {_num(wrong)} {error_label}")
            canvas.setFillColor(ACTION_COLOR.get(card["action"], TEAL))
            canvas.setFont(FONT_BOLD, 6.4)
            canvas.drawString(x + 6, 6, card["action"])


def _section(title: str, body: list, styles: dict, aside: str = "") -> list:
    heading = Paragraph(_esc(title), styles["h"])
    if aside:
        heading = Table(
            [[heading, Paragraph(_esc(aside), styles["right"])]],
            colWidths=["*", 180],
        )
        heading.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
            ("BACKGROUND", (0, 0), (-1, -1), HEAD),
            ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ]))
    else:
        heading = Table([[heading]], colWidths=["*"])
        heading.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("BACKGROUND", (0, 0), (-1, -1), HEAD),
            ("LINEBELOW", (0, 0), (-1, -1), 0.3, LINE),
        ]))
    return [Spacer(1, 5), heading, Spacer(1, 2), *body]


def _soft(table: Table) -> Table:
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HEAD),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK),
        ("FONTNAME", (0, 0), (-1, 0), FONT_BOLD),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
        ("LINEBELOW", (0, 0), (-1, -2), 0.2, LINE),
        ("LINEBELOW", (0, -1), (-1, -1), 0.4, LINE),
    ]))
    return table


def _subject_table(snapshot: AnalyticsSnapshot, styles: dict, width: float) -> Table:
    header = ["Subject", "Right", "Wrong", "Blank", "Invalid", "Grace", "Score", "Accuracy"]
    rows: list[list] = [[Paragraph(_esc(item), styles["head"]) for item in header]]
    score = snapshot.score
    attempted = score.right + score.wrong
    overall = [
        "Overall",
        score.right,
        score.wrong,
        score.skipped,
        score.invalid,
        score.grace,
        f"{_num(score.official_score)}/{_num(score.max_score)}",
        _pct(score.right, attempted),
    ]
    rows.append([Paragraph(f"<b>{_esc(item)}</b>", styles["cell"]) for item in overall])
    for subject in snapshot.subjects:
        attempted_subject = subject.right + subject.wrong
        values = [
            subject.subject_name,
            subject.right,
            subject.wrong,
            subject.skipped,
            subject.invalid,
            0,
            f"{_num(subject.score)}/{_num(subject.max_score)}",
            _pct(subject.right, attempted_subject),
        ]
        rows.append([Paragraph(_esc(item), styles["cell"]) for item in values])
    widths = [width * part for part in (0.22, 0.09, 0.10, 0.10, 0.11, 0.10, 0.15, 0.13)]
    table = Table(rows, colWidths=widths, repeatRows=1)
    _soft(table)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 1), (-1, 1), PALE),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
    ]))
    return table


def _recovery_cards(snapshot: AnalyticsSnapshot) -> list[dict]:
    skip_unit, wrong_unit = _units(snapshot)
    cards = []
    for subject in snapshot.subjects:
        skip_marks = subject.skipped * skip_unit
        # Multiple-mark/invalid responses also lose the correct-answer credit
        # and any applied wrong-answer penalty. Keep the recovery total aligned
        # with the official maximum minus score, without changing the score.
        wrong_marks = (subject.wrong + subject.invalid) * wrong_unit
        gap = skip_marks + wrong_marks
        cards.append({
            "subject": subject.subject_name,
            "gap": _num(gap),
            "gap_value": gap,
            "skip_marks": skip_marks,
            "wrong_marks": wrong_marks,
            "has_invalid": subject.invalid > 0,
        })
    cards.sort(key=lambda card: card["gap_value"], reverse=True)
    smallest = min((card["gap_value"] for card in cards), default=0)
    for card in cards:
        skip = card["skip_marks"]
        wrong = card["wrong_marks"]
        if card["gap_value"] <= smallest and card["gap_value"] < 12:
            card["action"] = "Maintain Strengths"
        elif skip >= wrong * 1.5:
            card["action"] = "Reduce Skips"
        elif wrong >= skip * 1.5 and wrong > 0:
            card["action"] = "Correct Errors"
        else:
            card["action"] = "Improve Accuracy"
    return cards[:4]


def _strength_columns(snapshot: AnalyticsSnapshot, styles: dict, width: float, keep_cap: int, consolidate_cap: int) -> Table:
    keep = []
    consolidate = []
    for row in snapshot.strengths:
        if row.accuracy is None or row.accuracy < 99:
            continue
        coverage = row.coverage if row.coverage is not None else 100
        if row.band == "partial" or coverage < 99:
            consolidate.append(row)
        else:
            keep.append(row)
    keep.sort(key=lambda row: (row.eligible, len(row.questions)), reverse=True)
    consolidate.sort(key=lambda row: (row.eligible - row.right, len(row.questions)), reverse=True)
    hidden = max(0, len(keep) - keep_cap) + max(0, len(consolidate) - consolidate_cap)

    def keep_line(row: StrengthRow) -> Table:
        label = f"{row.subject_name} | {_direct_tag(row, snapshot.strengths)}"
        figures = f"{row.right}/{row.eligible} correct"
        line = Table(
            [[Paragraph(_esc(label), styles["cell"]), Paragraph(f"<b>{_esc(figures)}</b>", styles["rightb"])]],
            colWidths=[width * 0.34, width * 0.12],
        )
        line.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ]))
        return line

    def consolidate_line(row: StrengthRow) -> list[Paragraph]:
        skipped = max(row.eligible - row.right, 0)
        label = f"{row.subject_name} | {_leaf(row)}"
        detail = f"{row.right}/{row.eligible} correct; {skipped} skipped; 100% attempted accuracy"
        return [
            Paragraph(f"<b>{_esc(label)}</b>", styles["cellb"]),
            Paragraph(_esc(detail), styles["cell"]),
        ]

    left: list = [Paragraph("<b>Strengths To Keep</b>", styles["cellb"])]
    left.extend(keep_line(row) for row in keep[:keep_cap])
    if not keep:
        left.append(Paragraph("None at 100% coverage on this test.", styles["note"]))
    right: list = [Paragraph("<b>Strengths To Consolidate</b>", styles["cellb"])]
    for row in consolidate[:consolidate_cap]:
        right.extend(consolidate_line(row))
    right.append(Paragraph("Reattempt skipped items before treating these topics as mastered.", styles["note"]))
    if hidden:
        right.append(Paragraph(f"+{hidden} more remain on the full scorecard.", styles["note"]))
    table = Table([[left, right]], colWidths=[width * 0.48, width * 0.52])
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ("LINEAFTER", (0, 0), (0, 0), 0.3, LINE),
    ]))
    return table


def _counselling(snapshot: AnalyticsSnapshot, styles: dict, width: float) -> Table:
    labels = (
        ("skip_only", "Skip Only", "Check coverage"),
        ("both", "Both", "Review concepts"),
        ("wrong_only", "Wrong Only", "Correct errors"),
    )
    cells = []
    for key, title, action in labels:
        marks = sum(row.marks_gap for row in snapshot.flags.get(key, []))
        cells.append(Paragraph(f"<b>{_esc(title)}</b><br/>{_num(marks)} marks | {_esc(action)}", styles["center"]))
    table = Table([cells], colWidths=[width / 3.0] * 3)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PALE),
        ("BOX", (0, 0), (-1, -1), 0.3, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return table


def _revision_rows(snapshot: AnalyticsSnapshot) -> list[tuple[str, str]]:
    grouped: dict[str, list[TopicFlagRow]] = {}
    for rows in snapshot.flags.values():
        for row in rows:
            grouped.setdefault(row.subject_name, []).append(row)
    order = [subject.subject_name for subject in snapshot.subjects] or list(grouped)
    tasks = []
    for name in order:
        rows = grouped.get(name, [])
        if not rows and not snapshot.subjects:
            continue
        skips = sum(row.skip_count for row in rows)
        wrongs = sum(row.wrong_count for row in rows)

        def names(want_wrong: bool) -> list[str]:
            picked: list[str] = []
            seen: set[str] = set()
            ordered = sorted(rows, key=lambda item: item.marks_gap, reverse=True)
            for row in ordered:
                if want_wrong and not row.wrong_count:
                    continue
                if not want_wrong and not row.skip_count:
                    continue
                leaf = _leaf(row)
                key = leaf.lower()
                if key in seen:
                    continue
                seen.add(key)
                picked.append(leaf)
                if len(picked) == 3:
                    break
            return picked

        skip_names = names(False)
        wrong_names = names(True)
        if skips >= 8 and skips > wrongs:
            topic = " and ".join(skip_names[:2]) or "the flagged chapters"
            task = f"Reattempt all {skips} skipped questions; revise {topic}."
        elif wrongs >= 4 and wrongs >= skips:
            chosen = wrong_names[:3]
            while len(chosen) > 1 and len(", ".join(chosen)) > 72:
                chosen = chosen[:-1]
            if len(chosen) > 1:
                topic = ", ".join(chosen[:-1]) + " and " + chosen[-1]
            else:
                topic = chosen[0] if chosen else "the flagged topics"
            task = f"Review all {wrongs} wrong answers; practise {topic}."
        elif wrongs and skips:
            topic = " and ".join((wrong_names + skip_names)[:2]) or name
            task = f"Revise {topic}; review the {wrongs} wrong answer{'' if wrongs == 1 else 's'}."
        elif wrongs:
            topic = " and ".join(wrong_names[:2]) or name
            task = f"Revise {topic}; review the {wrongs} wrong answer{'' if wrongs == 1 else 's'}."
        elif skips:
            topic = " and ".join(skip_names[:2]) or name
            task = f"Revise {topic}; maintain existing strengths."
        else:
            task = "Maintain existing strengths."
        tasks.append((name, task))
    return tasks


def _scenario_rows(snapshot: AnalyticsSnapshot) -> list[tuple[int, int, float, float]]:
    skip_unit, wrong_unit = _units(snapshot)
    available_skips = snapshot.score.skipped
    available_wrongs = snapshot.score.wrong
    base = float(snapshot.score.official_score)
    rows = []
    for skips, wrongs in ((3, 0), (0, 3), (5, 3), (6, 5), (10, 8)):
        used_skips = min(skips, available_skips)
        used_wrongs = min(wrongs, available_wrongs)
        if used_skips == 0 and used_wrongs == 0:
            continue
        gain = used_skips * skip_unit + used_wrongs * wrong_unit
        rows.append((used_skips, used_wrongs, gain, base + gain))
    deduped = []
    seen = set()
    for row in rows:
        if row[:2] in seen:
            continue
        seen.add(row[:2])
        deduped.append(row)
    return deduped


def _indicator_table(snapshot: AnalyticsSnapshot, styles: dict, width: float) -> Table:
    score = snapshot.score
    attempted = score.right + score.wrong
    total = attempted + score.skipped + score.invalid
    skip_unit, _wrong_unit = _units(snapshot)
    negative = score.negative_marks
    negative_text = _num(negative) if negative < 0 else f"-{_num(abs(negative))}"
    if negative == 0:
        negative_text = "0"
    headers = ["Attempt Rate", "Accuracy", "Negative Marks", "Unattempted Marks"]
    values = [
        f"{_pct(attempted, total)} ({attempted}/{total})" if total else "—",
        f"{_pct(score.right, attempted)} ({score.right}/{attempted})" if attempted else "—",
        negative_text,
        _num(score.skipped * skip_unit),
    ]
    data = [
        [Paragraph(f"<b>{_esc(item)}</b>", styles["center"]) for item in headers],
        [Paragraph(_esc(item), styles["center"]) for item in values],
    ]
    table = Table(data, colWidths=[width / 4.0] * 4)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HEAD),
        ("BACKGROUND", (0, 1), (-1, 1), white),
        ("BOX", (0, 0), (-1, -1), 0.3, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.2, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return table


def _gap_table(title: str, rows: list[TopicFlagRow], snapshot: AnalyticsSnapshot, styles: dict, width: float, library: dict | None) -> list:
    header = [
        Paragraph("<b>Topic / Chapter</b>", styles["head"]),
        Paragraph("<b>Questions</b>", styles["head"]),
        Paragraph("<b>Guidance</b>", styles["head"]),
        Paragraph("<b>Gap (marks)</b>", styles["rightb"]),
    ]
    body = [header]
    if not rows:
        body.append([
            Paragraph("None in this category", styles["note"]),
            Paragraph("—", styles["cell"]),
            Paragraph("—", styles["cell"]),
            Paragraph("—", styles["right"]),
        ])
    for row in rows:
        label, text = _guidance(row, snapshot, library)
        color = LABEL_HEX.get(label, "#263746")
        leaf = f"{_code(row.subject_name)} | {_leaf(row)}"
        topic = Paragraph(f"<b>{_esc(leaf)}</b><br/><font color='#647581'>{_esc(_subtitle(row))}</font>", styles["cell"])
        guide = Paragraph(f"<font color='{color}'><b>{_esc(label)}</b></font> — {_esc(text)}", styles["guide"])
        body.append([
            topic,
            Paragraph(_esc(_question_refs(row)), styles["cell"]),
            guide,
            Paragraph(f"<b>{_num(row.marks_gap)}</b>", styles["rightb"]),
        ])
    table = Table(body, colWidths=[width * 0.40, width * 0.16, width * 0.34, width * 0.10])
    _soft(table)
    heading = Table([[Paragraph(f"<b>{_esc(title)}</b>", styles["h"])]], colWidths=[width])
    heading.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), HEAD),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return [Spacer(1, 4), heading, table]


def _story(snapshot: AnalyticsSnapshot, styles: dict, width: float, library: dict | None, *, keep_cap: int, consolidate_cap: int, flag_cap: int | None) -> tuple[list, int]:
    student = snapshot.student
    meta = snapshot.meta
    identity = [
        Paragraph("Student Scorecard | Published", styles["kicker"]),
        Paragraph(_esc(student.name), styles["name"]),
        Paragraph(f"Roll {_esc(student.roll_no)}", styles["meta"]),
        Paragraph(f"Class {_esc(student.class_name or '—')} | {_esc(student.section or '—')}", styles["meta"]),
        Paragraph(f"Session {_esc(student.session or '—')}", styles["meta"]),
        Paragraph(_esc(meta.exam_name), styles["exam"]),
        Paragraph(f"{meta.exam_date.isoformat() if meta.exam_date else '—'} | {_esc(meta.exam_type or 'Test')}", styles["meta"]),
    ]
    score = snapshot.score
    percent = f"{score.percentage:.2f}%" if score.percentage is not None else _pct(score.official_score, score.max_score)
    box = ScoreBox(score.official_score, score.max_score, percent, width * 0.20, 96)
    header = Table(
        [[identity, _subject_table(snapshot, styles, width * 0.58), box]],
        colWidths=[width * 0.22, width * 0.58, width * 0.20],
    )
    header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 1),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ("ALIGN", (2, 0), (2, 0), "RIGHT"),
    ]))
    cards = _recovery_cards(snapshot)
    focus = cards[:2]
    focus_marks = sum(card["gap_value"] for card in focus)
    total_gap = sum(card["gap_value"] for card in cards) or snapshot.score.marks_gap or 1
    focus_text = ""
    if len(focus) >= 2 and total_gap:
        names = " + ".join(card["subject"] for card in focus)
        focus_text = (
            f"{names}: {_num(focus_marks)} of {_num(total_gap)} marks gap "
            f"({focus_marks / total_gap * 100:.1f}%). Theoretical recovery, not a predicted gain."
        )
    story: list = [
        header,
        Paragraph(
            "Accuracy = right / (right + wrong); blanks, invalid marks and grace excluded. Grace is counted separately.",
            styles["note"],
        ),
    ]
    story.extend(_section("Examination Performance Indicators", [_indicator_table(snapshot, styles, width)], styles))
    recovery_body: list = [RecoveryStrip(cards, width)]
    if focus_text:
        recovery_body.append(Paragraph(_esc(focus_text), styles["note"]))
    story.extend(_section("Where The Marks Can Be Recovered | Priority Order", recovery_body, styles))
    story.extend(_section(
        "Strengths To Keep And Strengths To Consolidate",
        [_strength_columns(snapshot, styles, width, keep_cap, consolidate_cap)],
        styles,
    ))
    story.extend(_section("Counselling Priorities By Gap Type", [_counselling(snapshot, styles, width)], styles))
    revision = [[
        Paragraph("<b>Subject</b>", styles["head"]),
        Paragraph("<b>Suggested Revision Task</b>", styles["head"]),
    ]]
    tasks = _revision_rows(snapshot)
    if not tasks:
        revision.append([Paragraph("—", styles["cell"]), Paragraph("No subject gaps on this test.", styles["cell"])])
    for name, task in tasks:
        revision.append([Paragraph(_esc(name), styles["cellb"]), Paragraph(_esc(task), styles["cell"])])
    revision_table = Table(revision, colWidths=[width * 0.18, width * 0.82])
    story.extend(_section("Personalised Revision Plan", [_soft(revision_table)], styles))
    scenario_header = [
        Paragraph("<b>Skipped to correct</b>", styles["head"]),
        Paragraph("<b>Wrong to correct</b>", styles["head"]),
        Paragraph("<b>Additional marks</b>", styles["rightb"]),
        Paragraph("<b>Scenario score</b>", styles["rightb"]),
    ]
    scenario_rows = [scenario_header]
    for skips, wrongs, gain, projected in _scenario_rows(snapshot):
        scenario_rows.append([
            Paragraph(str(skips), styles["cell"]),
            Paragraph(str(wrongs), styles["cell"]),
            Paragraph(f"+{_num(gain)}", styles["right"]),
            Paragraph(f"<b>{_num(projected)}</b>", styles["rightb"]),
        ])
    scenario_table = Table(scenario_rows, colWidths=[width * 0.25, width * 0.25, width * 0.25, width * 0.25])
    story.extend(_section(
        f"Score Improvement Scenarios | From {_num(score.official_score)} / {_num(score.max_score)}",
        [
            _soft(scenario_table),
            Paragraph("Mathematical scenarios only; assume all other answers remain unchanged.", styles["note"]),
        ],
        styles,
    ))
    skip_target = max(0, score.skipped - max(1, round(score.skipped * 0.33)))
    wrong_target = max(0, score.wrong - max(1, round(score.wrong * 0.38))) if score.wrong else 0
    if score.wrong == 0:
        wrong_target = 0
    story.extend(_section(
        "Suggested Next Comparable Test Targets",
        [Paragraph(
            f"<b>Skipped: {score.skipped} to {skip_target} or fewer &nbsp;|&nbsp; Wrong: {score.wrong} to {wrong_target} or fewer</b>",
            styles["cellb"],
        )],
        styles,
    ))
    story.append(PageBreak())
    direct = [row for rows in snapshot.flags.values() for row in rows]
    skipped_questions = snapshot.score.skipped
    wrong_questions = snapshot.score.wrong
    marks_gap = sum(card["gap_value"] for card in cards) or snapshot.score.marks_gap
    story.append(Paragraph(_esc(student.name), styles["name"]))
    story.append(Paragraph("Learning Gaps | Topic Evidence", styles["h"]))
    story.append(Paragraph(
        f"{len(direct)} distinct direct topic labels | {skipped_questions} skipped + {wrong_questions} wrong | {_num(marks_gap)} marks gap",
        styles["note"],
    ))
    chips = []
    for key, title in (("skip_only", "Skip Only"), ("both", "Both"), ("wrong_only", "Wrong Only")):
        rows = snapshot.flags.get(key, [])
        questions = sum(row.skip_count + row.wrong_count for row in rows)
        marks = sum(row.marks_gap for row in rows)
        chips.append(Paragraph(
            f"<b>{title}</b><br/>{len(rows)} topics / {questions} questions / {_num(marks)} marks",
            styles["center"],
        ))
    chip_table = Table([chips], colWidths=[width / 3.0] * 3)
    chip_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), white),
        ("BOX", (0, 0), (0, 0), 0.6, HexColor("#e8920f")),
        ("BOX", (1, 0), (1, 0), 0.6, HexColor("#6d4f96")),
        ("BOX", (2, 0), (2, 0), 0.6, HexColor("#d64545")),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("BACKGROUND", (0, 0), (-1, -1), PALE),
        ("RIGHTPADDING", (0, 0), (1, 0), 6),
    ]))
    story.append(Spacer(1, 3))
    story.append(chip_table)
    omitted = 0
    sections = (
        ("both", "Common Topics | Combined Intervention"),
        ("skip_only", "Skip Only | Review Coverage And Confidence"),
        ("wrong_only", "Wrong Only | Targeted Error Correction"),
    )
    for key, title in sections:
        rows = sorted(snapshot.flags.get(key, []), key=lambda row: row.marks_gap, reverse=True)
        if flag_cap is not None and len(rows) > flag_cap:
            omitted += len(rows) - flag_cap
            rows = rows[:flag_cap]
        story.extend(_gap_table(title, rows, snapshot, styles, width, library))
    if omitted:
        story.append(Paragraph(
            f"+{omitted} lower-gap topics remain in the student profile.",
            styles["note"],
        ))
    story.append(Spacer(1, 3))
    story.append(Paragraph(
        "S = skipped; W = wrong. Peer patterns are guidance, not diagnoses. Marks gap is theoretical.",
        styles["note"],
    ))
    return story, omitted


def _document(snapshot: AnalyticsSnapshot, story: list) -> bytes:
    buffer = BytesIO()
    margin_x = 28
    margin_top = 26
    margin_bottom = 28

    def paint(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(MUTED)
        canvas.setFont(FONT, 7)
        left = f"{snapshot.meta.exam_name} | Roll {snapshot.student.roll_no}"
        canvas.drawString(margin_x, 14, left[:90])
        canvas.drawRightString(A4[0] - margin_x, 14, f"{doc.page}/2")
        canvas.restoreState()

    document = BaseDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=margin_x,
        rightMargin=margin_x,
        topMargin=margin_top,
        bottomMargin=margin_bottom,
        title=f"{snapshot.student.roll_no} {snapshot.student.name} — Student Report",
        author="GV OMR Analytics 2.0",
    )
    frame = Frame(margin_x, margin_bottom, A4[0] - margin_x * 2, A4[1] - margin_top - margin_bottom, showBoundary=0)
    document.addPageTemplates([PageTemplate(id="v1", frames=[frame], onPage=paint)])
    document.build(story)
    return buffer.getvalue()


def _page_count(data: bytes) -> int:
    import pypdfium2 as pdfium

    document = pdfium.PdfDocument(data)
    try:
        return len(document)
    finally:
        document.close()


def render_student_v1(snapshot: AnalyticsSnapshot, library: dict | None = None) -> tuple[bytes, int]:
    """Template V1.0 is always two A4 pages, drawn to the approved reference."""
    from .template_canvas import paint_student_v1

    return paint_student_v1(snapshot, library), 2


def validate_student_pdf(data: bytes) -> list[str]:
    """Structural checks. Content differences are allowed; broken layout is not."""
    import pypdfium2 as pdfium

    issues: list[str] = []
    document = pdfium.PdfDocument(data)
    try:
        if len(document) != 2:
            issues.append(f"Expected 2 pages, found {len(document)}.")
        required = (
            "Where The Marks Can Be Recovered",
            "Strengths To Keep",
            "Score Improvement Scenarios",
            "Learning Gaps",
            "Common Topics",
            "Skip Only",
            "Wrong Only",
            "Official Score",
        )
        text_parts = []
        for index in range(len(document)):
            page = document[index]
            width, height = page.get_size()
            if abs(width - A4[0]) > 2 or abs(height - A4[1]) > 2:
                issues.append(f"Page {index + 1} is not A4 ({width:.1f} x {height:.1f}).")
            textpage = page.get_textpage()
            text_parts.append(textpage.get_text_bounded() or "")
            textpage.close()
            page.close()
        text = "\n".join(text_parts)
        for phrase in required:
            if phrase not in text:
                issues.append(f"Missing heading: {phrase}.")
        lowered = text.lower()
        if "question performance map" in lowered or "performance map" in lowered:
            issues.append("Question performance map is not part of the student report.")
        if "confidential" in lowered:
            issues.append("Student report contains a confidential marker.")
    finally:
        document.close()
    return issues
