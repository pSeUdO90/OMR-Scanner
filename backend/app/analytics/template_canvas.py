"""Student Report Template V1.0 drawn to the approved reference coordinates.

The reference is GV_Student_Analytics_Topic_Guidance.pdf. Positions, colours
and the two-page split follow that file. Text is native ReportLab, not a screenshot.
"""

from __future__ import annotations

from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from .pdf_report import FONT, FONT_BOLD, _register_fonts
from .schemas import AnalyticsSnapshot, StrengthRow, TopicFlagRow
from .template_v1 import (
    _code,
    _direct_tag,
    _guidance,
    _leaf,
    _num,
    _parts,
    _pct,
    _question_refs,
    _recovery_cards,
    _scenario_rows,
    _subtitle,
    _units,
)

INK = "#243648"
MUTED = "#5E6C78"
LINE = "#D5DEE3"
HEAD = "#EEF4F5"
CARD = "#EAF2F3"
TEAL = "#287D6E"
GOLD = "#8A641C"
RED = "#A5504B"
PURPLE = "#73558C"
AMBER_BAR = "#C09840"
RED_BAR = "#A84848"
TRACK = "#E3EAED"

PAGE_W, PAGE_H = A4
LEFT = 25.4
RIGHT = 574.0
WIDTH = RIGHT - LEFT

SMALL_WORDS = {"of", "and", "for", "the", "in", "to", "a", "up", "on", "as"}
ACRONYMS = {
    "bod": "BOD",
    "mot": "MOT",
    "vsepr": "VSEPR",
    "ncert": "NCERT",
    "ph": "pH",
    "dna": "DNA",
    "rna": "RNA",
    "atp": "ATP",
    "shm": "SHM",
}


def _shown_pct(part: float, whole: float) -> str:
    if whole <= 0:
        return "—"
    value = 100.0 * part / whole
    if abs(value - round(value)) < 0.06:
        return f"{round(value):.0f}%"
    return f"{value:.2f}%"


def _hex(value: str):
    from reportlab.lib.colors import HexColor

    return HexColor(value)


def _pretty(text: str) -> str:
    words = []
    for index, word in enumerate(text.split()):
        prefix = suffix = ""
        core = word
        while core and not core[0].isalnum():
            prefix += core[0]
            core = core[1:]
        while core and not core[-1].isalnum():
            suffix = core[-1] + suffix
            core = core[:-1]
        lower = core.lower()
        if lower in ACRONYMS:
            shown = ACRONYMS[lower]
        elif index and lower in SMALL_WORDS:
            shown = lower
        else:
            shown = core
        words.append(f"{prefix}{shown}{suffix}")
    return " ".join(words)


def _fill_guidance(text: str, row: TopicFlagRow) -> str:
    def one(numbers: list[int], fallback: str) -> str:
        if len(numbers) == 1:
            return f"Q{numbers[0]}"
        if not numbers:
            return fallback
        return fallback

    return (
        text.replace("{skips}", one(row.skip_questions, "the skipped questions"))
        .replace("{wrongs}", one(row.wrong_questions, "the wrong question"))
    )


def _wrap(text: str, font: str, size: float, width: float) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        trial = f"{current} {word}"
        if pdfmetrics.stringWidth(trial, font, size) <= width:
            current = trial
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def _fit(text: str, font: str, size: float, width: float) -> str:
    if pdfmetrics.stringWidth(text, font, size) <= width:
        return text
    ellipsis = "…"
    trimmed = text
    while trimmed and pdfmetrics.stringWidth(trimmed + ellipsis, font, size) > width:
        trimmed = trimmed[:-1]
    return (trimmed.rstrip() + ellipsis) if trimmed else ellipsis


class Pen:
    def __init__(self, pdf: canvas.Canvas):
        self.pdf = pdf

    def text(self, x: float, y: float, value: str, font: str, size: float, color: str = INK) -> None:
        self.pdf.setFillColor(_hex(color))
        self.pdf.setFont(font, size)
        self.pdf.drawString(x, y, value)

    def right(self, x: float, y: float, value: str, font: str, size: float, color: str = INK) -> None:
        self.pdf.setFillColor(_hex(color))
        self.pdf.setFont(font, size)
        self.pdf.drawRightString(x, y, value)

    def center(self, x: float, y: float, value: str, font: str, size: float, color: str = INK) -> None:
        self.pdf.setFillColor(_hex(color))
        self.pdf.setFont(font, size)
        self.pdf.drawCentredString(x, y, value)

    def bar(self, y: float, title: str, height: float = 13) -> float:
        self.pdf.setFillColor(_hex(HEAD))
        self.pdf.roundRect(LEFT, y - 3, WIDTH, height, 1.5, fill=1, stroke=0)
        self.text(LEFT + 4, y, title, FONT_BOLD, 8)
        return y - 16

    def rule(self, x: float, y: float, width: float) -> None:
        self.pdf.setStrokeColor(_hex(LINE))
        self.pdf.setLineWidth(0.4)
        self.pdf.line(x, y, x + width, y)

    def footer(self, snapshot: AnalyticsSnapshot, page: int) -> None:
        self.pdf.setFillColor(_hex(MUTED))
        self.pdf.setFont(FONT, 7.5)
        left = f"{snapshot.meta.exam_name} | Roll {snapshot.student.roll_no}"
        self.pdf.drawString(LEFT, 18, left[:78])
        self.pdf.drawRightString(RIGHT, 18, f"{page}/2")


def _name_lines(name: str) -> list[str]:
    words = name.split()
    if len(words) == 2 and all(len(word) <= 14 for word in words):
        return [words[0], words[1]]
    return _wrap(name, FONT_BOLD, 13, 138)[:4]


def _keep_and_consolidate(snapshot: AnalyticsSnapshot) -> tuple[list[StrengthRow], list[StrengthRow]]:
    keep: list[StrengthRow] = []
    consolidate: list[StrengthRow] = []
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
    return keep[:6], consolidate[:2]


def _nick(row: TopicFlagRow) -> str:
    leaf = _pretty(_leaf(row))
    from .guidance import topic_key

    key = topic_key(leaf)
    if "molecular orbital" in key:
        return "MOT"
    if key.startswith("vsepr"):
        return "VSEPR"
    if "aldol" in key:
        return "Aldol condensation"
    if key == "bod":
        return "BOD"
    if "sewage" in key:
        return "sewage treatment"
    if "cockroach" in key:
        return "Cockroach"
    if "porifera" in key:
        return "Porifera"
    return leaf


def _themes(rows: list[TopicFlagRow]) -> list[str]:
    found: list[str] = []
    for row in sorted(rows, key=lambda item: item.marks_gap, reverse=True):
        parts = _parts(row)
        parent = parts[-2] if len(parts) > 1 else parts[0]
        theme = _pretty(parent).lower()
        for cut in (" and superposition", " and beats", " and biogas"):
            theme = theme.replace(cut, "")
        theme = " ".join(theme.split())
        if theme and theme not in found:
            found.append(theme)
    return found


def _join_and(items: list[str]) -> str:
    items = [item for item in items if item]
    if not items:
        return "the flagged topics"
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + " and " + items[-1]


def _revision_tasks(snapshot: AnalyticsSnapshot) -> list[tuple[str, str]]:
    grouped: dict[str, list[TopicFlagRow]] = {}
    for rows in snapshot.flags.values():
        for row in rows:
            grouped.setdefault(row.subject_name, []).append(row)
    cards = _recovery_cards(snapshot)
    order = [card["subject"] for card in cards] or [subject.subject_name for subject in snapshot.subjects]
    smallest = min((card["gap_value"] for card in cards), default=0)
    gap_of = {card["subject"]: card["gap_value"] for card in cards}
    tasks: list[tuple[str, str]] = []
    for name in order:
        rows = grouped.get(name, [])
        skips = sum(row.skip_count for row in rows)
        wrongs = sum(row.wrong_count for row in rows)
        wrong_word = "answer" if wrongs == 1 else "answers"
        if skips >= 8 and skips > wrongs:
            themes = _themes([row for row in rows if row.skip_count])[:2]
            task = f"Reattempt all {skips} skipped questions; revise {_join_and(themes)}."
        elif wrongs >= 4 and wrongs >= skips:
            wrong_rows = [row for row in rows if row.wrong_count] or rows
            ranked = sorted(wrong_rows, key=lambda row: row.marks_gap, reverse=True)
            first = _nick(ranked[0])
            rest = sorted(
                rows,
                key=lambda row: (
                    0 if (_nick(row).isupper() or len(_nick(row)) <= 6) else 1,
                    -row.marks_gap,
                    len(_nick(row)),
                ),
            )
            chosen = [first]
            for row in rest:
                nick = _nick(row)
                if nick.lower() in {item.lower() for item in chosen}:
                    continue
                trial = chosen + [nick]
                if len(_join_and(trial)) > 46:
                    continue
                chosen = trial
                if len(chosen) == 3:
                    break
            task = f"Review all {wrongs} wrong answers; practise {_join_and(chosen[:3])}."
        elif gap_of.get(name, 0) <= smallest and wrongs <= 1:
            skip_names = []
            wrong_names = []
            for row in sorted(rows, key=lambda item: item.marks_gap, reverse=True):
                nick = _nick(row)
                if row.skip_count and nick not in skip_names:
                    skip_names.append(nick)
                if row.wrong_count and nick not in wrong_names:
                    wrong_names.append(nick)
            pair = []
            if skip_names:
                pair.append(skip_names[0])
            if wrong_names and (not pair or wrong_names[0].lower() != pair[0].lower()):
                pair.append(wrong_names[0])
            task = f"Revise {_join_and(pair)}; maintain existing strengths."
        elif wrongs:
            names: list[str] = []
            for row in sorted(rows, key=lambda item: item.marks_gap, reverse=True):
                nick = _nick(row)
                if nick not in names:
                    names.append(nick)
                if len(names) == 2:
                    break
            task = f"Revise {_join_and(names)}; review the {wrongs} wrong {wrong_word}."
        elif skips:
            task = f"Revise {_join_and(_themes(rows)[:2])}; maintain existing strengths."
        else:
            task = "Maintain existing strengths."
        tasks.append((name, task))
    return tasks


def _subject_table(pen: Pen, snapshot: AnalyticsSnapshot, x: float, top: float, width: float) -> float:
    pen.text(x, top, "Subject Breakdown", FONT_BOLD, 9)
    headers = ["Subject", "Right", "Wrong", "Blank", "Invalid", "Grace", "Score", "Accuracy"]
    weights = [0.24, 0.08, 0.09, 0.09, 0.10, 0.09, 0.16, 0.15]
    cols = []
    cursor = x
    for weight in weights:
        cols.append(cursor)
        cursor += width * weight
    y = top - 14
    pen.pdf.setFillColor(_hex(HEAD))
    pen.pdf.rect(x, y - 3, width, 12, fill=1, stroke=0)
    for header, col, weight in zip(headers, cols, weights):
        if header == "Subject":
            pen.text(col + 2, y, header, FONT_BOLD, 6.4)
        else:
            pen.right(col + width * weight - 2, y, header, FONT_BOLD, 6.4)
    score = snapshot.score
    body = [[
        "Overall",
        str(score.right),
        str(score.wrong),
        str(score.skipped),
        str(score.invalid),
        str(score.grace),
        f"{_num(score.official_score)}/{_num(score.max_score)}",
        _pct(score.right, score.right + score.wrong),
    ]]
    for subject in snapshot.subjects:
        body.append([
            subject.subject_name,
            str(subject.right),
            str(subject.wrong),
            str(subject.skipped),
            str(subject.invalid),
            "0",
            f"{_num(subject.score)}/{_num(subject.max_score)}",
            _pct(subject.right, subject.right + subject.wrong),
        ])
    y -= 13
    for index, row in enumerate(body):
        font = FONT_BOLD if index == 0 else FONT
        for value, col, weight, header in zip(row, cols, weights, headers):
            if header == "Subject":
                pen.text(col + 2, y, value, font, 7)
            else:
                pen.right(col + width * weight - 2, y, value, font, 7)
        pen.rule(x, y - 3, width)
        y -= 12.5
    return y


def _score_box(pen: Pen, snapshot: AnalyticsSnapshot, x: float, bottom: float, width: float, height: float) -> None:
    pen.pdf.setFillColor(_hex(CARD))
    pen.pdf.roundRect(x, bottom, width, height, 4, fill=1, stroke=0)
    score = snapshot.score
    percent = f"{score.percentage:.2f}%" if score.percentage is not None else _pct(score.official_score, score.max_score)
    pen.center(x + width / 2, bottom + height - 16, "Official Score", FONT, 7.5, MUTED)
    pen.center(x + width / 2, bottom + height - 42, _num(score.official_score), FONT_BOLD, 20)
    pen.pdf.setStrokeColor(_hex(LINE))
    pen.pdf.setLineWidth(0.8)
    pen.pdf.line(x + 16, bottom + height - 50, x + width - 16, bottom + height - 50)
    pen.center(x + width / 2, bottom + height - 72, _num(score.max_score), FONT_BOLD, 18)
    pen.center(x + width / 2, bottom + 12, percent, FONT_BOLD, 9, TEAL)


def _page1(pen: Pen, snapshot: AnalyticsSnapshot, library: dict | None) -> None:
    top = 812
    name_lines = _name_lines(snapshot.student.name)
    pen.text(LEFT, top, "Student Scorecard | Published", FONT, 7.5, MUTED)
    y = top - 18
    size = 14 if len(name_lines) <= 2 else 11
    for line in name_lines:
        pen.text(LEFT, y, line, FONT_BOLD, size)
        y -= size + 1
    meta_y = y - 4
    student = snapshot.student
    meta = snapshot.meta
    for line, font, size, color in (
        (f"Roll {student.roll_no}", FONT, 8, INK),
        (f"Class {student.class_name or '—'} | {student.section or '—'}", FONT, 8, INK),
        (f"Session {student.session or '—'}", FONT, 8, INK),
        (meta.exam_name, FONT_BOLD, 8, INK),
        (f"{meta.exam_date.isoformat() if meta.exam_date else '—'} | {meta.exam_type or 'Test'}", FONT, 8, INK),
    ):
        pen.text(LEFT, meta_y, _fit(line, font, size, 145), font, size, color)
        meta_y -= 11

    table_bottom = _subject_table(pen, snapshot, 168, top, 292)
    box_bottom = min(table_bottom, meta_y)
    _score_box(pen, snapshot, 472, box_bottom + 8, 102, max(118, top - box_bottom - 4))
    y = min(table_bottom, meta_y, box_bottom) - 8
    pen.text(
        LEFT,
        y,
        "Accuracy = right / (right + wrong); blanks, invalid marks and grace excluded. Grace is counted separately.",
        FONT,
        6.3,
        MUTED,
    )
    y -= 18
    y = pen.bar(y, "Examination Performance Indicators") - 16
    score = snapshot.score
    attempted = score.right + score.wrong
    total = attempted + score.skipped + score.invalid
    skip_unit, _wrong_unit = _units(snapshot)
    negative = score.negative_marks
    negative_text = _num(negative) if negative < 0 else ("0" if negative == 0 else f"-{_num(abs(negative))}")
    headers = ["Attempt Rate", "Accuracy", "Negative Marks", "Unattempted Marks"]
    values = [
        f"{_shown_pct(attempted, total)} ({attempted}/{total})" if total else "—",
        f"{_shown_pct(score.right, attempted)} ({score.right}/{attempted})" if attempted else "—",
        negative_text,
        _num(score.skipped * skip_unit),
    ]
    col_w = WIDTH / 4
    pen.pdf.setFillColor(_hex(HEAD))
    pen.pdf.rect(LEFT, y - 3, WIDTH, 12, fill=1, stroke=0)
    for index, header in enumerate(headers):
        pen.center(LEFT + col_w * index + col_w / 2, y, header, FONT_BOLD, 7)
    y -= 14
    for index, value in enumerate(values):
        pen.center(LEFT + col_w * index + col_w / 2, y, value, FONT, 8)
    y -= 20
    y = pen.bar(y, "Where The Marks Can Be Recovered | Priority Order") - 14
    cards = _recovery_cards(snapshot) or [{
        "subject": "—", "gap": "0", "gap_value": 0, "skip_marks": 0, "wrong_marks": 0, "action": "Maintain Strengths",
    }]
    gap = 6
    card_w = (WIDTH - gap * (len(cards) - 1)) / max(len(cards), 1)
    card_h = 48
    card_bottom = y - card_h + 10
    action_color = {
        "Reduce Skips": GOLD,
        "Improve Accuracy": TEAL,
        "Correct Errors": RED,
        "Maintain Strengths": TEAL,
    }
    for index, card in enumerate(cards):
        cx = LEFT + index * (card_w + gap)
        pen.pdf.setFillColor(_hex(CARD))
        pen.pdf.roundRect(cx, card_bottom, card_w, card_h, 3, fill=1, stroke=0)
        pen.text(cx + 6, card_bottom + card_h - 12, f"{index + 1}. {card['subject']}", FONT_BOLD, 7.5)
        pen.right(cx + card_w - 6, card_bottom + card_h - 12, f"{card['gap']} Marks", FONT_BOLD, 8)
        skip = card["skip_marks"]
        wrong = card["wrong_marks"]
        total_marks = skip + wrong or 1
        bar_x = cx + 6
        bar_w = card_w - 12
        bar_y = card_bottom + 22
        pen.pdf.setFillColor(_hex(TRACK))
        pen.pdf.roundRect(bar_x, bar_y, bar_w, 4.5, 1.5, fill=1, stroke=0)
        skip_w = bar_w * skip / total_marks
        if skip:
            pen.pdf.setFillColor(_hex(AMBER_BAR))
            pen.pdf.rect(bar_x, bar_y, max(skip_w, 1.2), 4.5, fill=1, stroke=0)
        if wrong:
            pen.pdf.setFillColor(_hex(RED_BAR))
            pen.pdf.rect(bar_x + skip_w, bar_y, max(bar_w - skip_w, 1.2), 4.5, fill=1, stroke=0)
        error_label = "wrong/invalid" if card.get("has_invalid") else "wrong"
        pen.text(cx + 6, card_bottom + 12, f"{_num(skip)} skipped / {_num(wrong)} {error_label}", FONT, 6.3, MUTED)
        pen.text(cx + 6, card_bottom + 3, card["action"], FONT_BOLD, 7, action_color.get(card["action"], TEAL))
    y = card_bottom - 12
    focus = cards[:2]
    focus_marks = sum(card["gap_value"] for card in focus)
    total_gap = sum(card["gap_value"] for card in cards) or snapshot.score.marks_gap or 1
    if len(focus) >= 2 and total_gap:
        names = " + ".join(card["subject"] for card in focus)
        pen.text(
            LEFT,
            y,
            f"{names}: {_num(focus_marks)} of {_num(total_gap)} marks gap ({focus_marks / total_gap * 100:.1f}%). Theoretical recovery, not a predicted gain.",
            FONT,
            6.3,
            MUTED,
        )
        y -= 16
    y = pen.bar(y, "Strengths To Keep And Strengths To Consolidate") - 8
    keep, consolidate = _keep_and_consolidate(snapshot)
    mid = LEFT + WIDTH * 0.50
    pen.text(LEFT, y, "Strengths To Keep", FONT_BOLD, 7.5)
    pen.text(mid + 8, y, "Strengths To Consolidate", FONT_BOLD, 7.5)
    y -= 12
    row_y = y
    for row in keep:
        label = f"{row.subject_name} | {_pretty(_direct_tag(row, snapshot.strengths))}"
        figures = f"{row.right}/{row.eligible} correct"
        pen.text(LEFT, row_y, _fit(label, FONT, 6.7, WIDTH * 0.36), FONT, 6.7)
        pen.right(mid - 6, row_y, figures, FONT_BOLD, 6.7)
        row_y -= 10.5
    if not keep:
        pen.text(LEFT, row_y, "None at 100% coverage on this test.", FONT, 6.5, MUTED)
        row_y -= 11
    con_y = y
    for row in consolidate:
        skipped = max(row.eligible - row.right, 0)
        pen.text(mid + 8, con_y, _fit(f"{row.subject_name} | {_pretty(_leaf(row))}", FONT_BOLD, 6.7, WIDTH * 0.46), FONT_BOLD, 6.7)
        con_y -= 9
        pen.text(
            mid + 8,
            con_y,
            f"{row.right}/{row.eligible} correct; {skipped} skipped; 100% attempted accuracy",
            FONT,
            6.3,
        )
        con_y -= 11
    pen.text(mid + 8, con_y, "Reattempt skipped items before treating these topics as mastered.", FONT, 6.2, MUTED)
    y = min(row_y, con_y) - 16
    y = pen.bar(y, "Counselling Priorities By Gap Type") - 8
    blocks = (
        ("skip_only", "Skip Only", "Check coverage"),
        ("both", "Both", "Review concepts"),
        ("wrong_only", "Wrong Only", "Correct errors"),
    )
    for index, (key, title, action) in enumerate(blocks):
        marks = sum(row.marks_gap for row in snapshot.flags.get(key, []))
        bx = LEFT + WIDTH / 3 * index
        pen.text(bx, y, title, FONT_BOLD, 7.5)
        pen.text(bx, y - 11, f"{_num(marks)} marks | {action}", FONT, 7.5)
    y -= 30
    y = pen.bar(y, "Personalised Revision Plan") - 6
    pen.pdf.setFillColor(_hex(HEAD))
    pen.pdf.rect(LEFT, y - 3, WIDTH, 12, fill=1, stroke=0)
    pen.text(LEFT + 2, y, "Subject", FONT_BOLD, 7)
    pen.text(LEFT + 78, y, "Suggested Revision Task", FONT_BOLD, 7)
    y -= 13
    for name, task in _revision_tasks(snapshot):
        pen.text(LEFT + 2, y, name, FONT_BOLD, 7)
        pen.text(LEFT + 78, y, _fit(task, FONT, 7, WIDTH - 84), FONT, 7)
        pen.rule(LEFT, y - 3, WIDTH)
        y -= 12
    y -= 10
    y = pen.bar(y, f"Score Improvement Scenarios | From {_num(score.official_score)} / {_num(score.max_score)}") - 14
    headers = ["Skipped to correct", "Wrong to correct", "Additional marks", "Scenario score"]
    for index, header in enumerate(headers):
        x = LEFT + WIDTH / 4 * index
        if index < 2:
            pen.text(x + 2, y, header, FONT_BOLD, 6.6)
        else:
            pen.right(x + WIDTH / 4 - 4, y, header, FONT_BOLD, 6.6)
    pen.rule(LEFT, y - 3, WIDTH)
    y -= 12
    for skips, wrongs, gain, projected in _scenario_rows(snapshot):
        values = [str(skips), str(wrongs), f"+{_num(gain)}", _num(projected)]
        for index, value in enumerate(values):
            x = LEFT + WIDTH / 4 * index
            font = FONT_BOLD if index == 3 else FONT
            if index < 2:
                pen.text(x + 8, y, value, font, 7.5)
            else:
                pen.right(x + WIDTH / 4 - 8, y, value, font, 7.5)
        y -= 14
    pen.text(LEFT, y, "Mathematical scenarios only; assume all other answers remain unchanged.", FONT, 6.2, MUTED)
    y -= 18
    y = pen.bar(y, "Suggested Next Comparable Test Targets") - 4
    skip_target = max(0, score.skipped - max(1, round(score.skipped * 0.33))) if score.skipped else 0
    wrong_target = max(0, score.wrong - max(1, round(score.wrong * 0.38))) if score.wrong else 0
    pen.text(
        LEFT,
        y,
        f"Skipped: {score.skipped} to {skip_target} or fewer    |    Wrong: {score.wrong} to {wrong_target} or fewer",
        FONT_BOLD,
        8,
    )
    pen.footer(snapshot, 1)


def _guidance_lines(row: TopicFlagRow, snapshot: AnalyticsSnapshot, library: dict | None) -> tuple[str, str, str]:
    label, text = _guidance(row, snapshot, library)
    return label, _fill_guidance(text, row), {
        "Consolidate": TEAL,
        "Revise": GOLD,
        "Correct": RED,
        "Teacher support": PURPLE,
        "Timed Practice": "#3E5870",
    }.get(label, INK)


def _guidance_block(label: str, text: str, width: float) -> list[str]:
    """Split guidance so line 1 sits after the coloured label and nothing is clipped."""
    prefix_w = pdfmetrics.stringWidth(f"{label} — ", FONT_BOLD, 6.5)
    words = text.split()
    first: list[str] = []
    rest = words
    for index, word in enumerate(words):
        trial = " ".join(first + [word])
        if pdfmetrics.stringWidth(trial, FONT, 6.5) <= max(width - prefix_w, 36):
            first.append(word)
            rest = words[index + 1 :]
        else:
            rest = words[index:]
            break
    lines = [" ".join(first)] if first else []
    if rest:
        lines.extend(_wrap(" ".join(rest), FONT, 6.5, width)[:1])
    return lines[:2] or [text]


def _gap_section(pen: Pen, y: float, title: str, rows: list[TopicFlagRow], snapshot: AnalyticsSnapshot, library: dict | None, bottom_limit: float) -> tuple[float, list[TopicFlagRow]]:
    if y < bottom_limit + 28:
        return y, rows
    y = pen.bar(y, title)
    headers = [(LEFT, "Topic / Chapter", False), (LEFT + 250, "Questions", False), (LEFT + 340, "Guidance", False), (RIGHT, "Gap (marks)", True)]
    for x, header, align_right in headers:
        if align_right:
            pen.right(x, y, header, FONT_BOLD, 6.5)
        else:
            pen.text(x, y, header, FONT_BOLD, 6.5)
    pen.rule(LEFT, y - 3, WIDTH)
    y -= 4
    shown: list[TopicFlagRow] = []
    for row in rows:
        label, text, color = _guidance_lines(row, snapshot, library)
        topic = f"{_code(row.subject_name)} | {_pretty(_leaf(row))}"
        subtitle = _pretty(_subtitle(row))
        guide_lines = _guidance_block(label, text, 200)
        block = max(2 if subtitle else 1, len(guide_lines))
        needed = block * 8 + 7
        if y - needed < bottom_limit:
            break
        pen.text(LEFT, y - 9, _fit(topic, FONT_BOLD, 7, 240), FONT_BOLD, 7)
        if subtitle:
            pen.text(LEFT, y - 18, _fit(subtitle, FONT, 6, 240), FONT, 6, MUTED)
        pen.text(LEFT + 246, y - 9, _question_refs(row), FONT, 6.5)
        prefix = f"{label} — "
        pen.text(LEFT + 338, y - 9, prefix, FONT_BOLD, 6.5, color)
        prefix_w = pdfmetrics.stringWidth(prefix, FONT_BOLD, 6.5)
        if guide_lines:
            pen.text(LEFT + 338 + prefix_w, y - 9, guide_lines[0], FONT, 6.5)
        if len(guide_lines) > 1:
            pen.text(LEFT + 338, y - 18, guide_lines[1], FONT, 6.5)
        pen.right(RIGHT, y - 9, _num(row.marks_gap), FONT_BOLD, 8)
        y -= needed
        pen.rule(LEFT, y + 1, WIDTH)
        shown.append(row)
    return y - 10, rows[len(shown):]


def _page2(pen: Pen, snapshot: AnalyticsSnapshot, library: dict | None) -> None:
    y = 816
    pen.text(LEFT, y, snapshot.student.name, FONT_BOLD, 12)
    y -= 16
    pen.text(LEFT, y, "Learning Gaps | Topic Evidence", FONT_BOLD, 10)
    y -= 12
    direct = [row for rows in snapshot.flags.values() for row in rows]
    cards = _recovery_cards(snapshot)
    marks_gap = sum(card["gap_value"] for card in cards) or snapshot.score.marks_gap
    pen.text(
        LEFT,
        y,
        f"{len(direct)} distinct direct topic labels | {snapshot.score.skipped} skipped + {snapshot.score.wrong} wrong | {_num(marks_gap)} marks gap",
        FONT,
        7,
        MUTED,
    )
    y -= 16
    chips = (
        ("skip_only", "Skip Only", GOLD),
        ("both", "Both", PURPLE),
        ("wrong_only", "Wrong Only", RED),
    )
    chip_w = (WIDTH - 16) / 3
    for index, (key, title, color) in enumerate(chips):
        rows = snapshot.flags.get(key, [])
        questions = sum(row.skip_count + row.wrong_count for row in rows)
        marks = sum(row.marks_gap for row in rows)
        cx = LEFT + index * (chip_w + 8)
        pen.pdf.setStrokeColor(_hex(color))
        pen.pdf.setLineWidth(0.9)
        pen.pdf.setFillColor(_hex("#F8FBFC"))
        pen.pdf.roundRect(cx, y - 28, chip_w, 32, 4, fill=1, stroke=1)
        pen.center(cx + chip_w / 2, y - 4, title, FONT_BOLD, 7.5)
        pen.center(cx + chip_w / 2, y - 16, f"{len(rows)} topics / {questions} questions / {_num(marks)} marks", FONT, 6.5, MUTED)
    y -= 42
    sections = (
        ("both", "Common Topics | Combined Intervention"),
        ("skip_only", "Skip Only | Review Coverage And Confidence"),
        ("wrong_only", "Wrong Only | Targeted Error Correction"),
    )
    leftover = 0
    for key, title in sections:
        rows = sorted(snapshot.flags.get(key, []), key=lambda row: row.marks_gap, reverse=True)
        if not rows:
            y = pen.bar(y, title)
            pen.text(LEFT, y, "None in this category", FONT, 7, MUTED)
            y -= 14
            continue
        y, remaining = _gap_section(pen, y, title, rows, snapshot, library, 48)
        leftover += len(remaining)
    if leftover:
        pen.text(LEFT, max(y, 36), f"+{leftover} lower-gap topics remain in the student profile.", FONT, 6.5, MUTED)
        y -= 10
    pen.text(
        LEFT,
        max(y, 32),
        "S = skipped; W = wrong. Peer patterns are guidance, not diagnoses. Marks gap is theoretical.",
        FONT,
        6.4,
        MUTED,
    )
    pen.footer(snapshot, 2)


def paint_student_v1(snapshot: AnalyticsSnapshot, library: dict | None = None) -> bytes:
    _register_fonts()
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setTitle(f"{snapshot.student.roll_no} {snapshot.student.name} — Student Report")
    pdf.setAuthor("GV OMR Analytics 2.0")
    pen = Pen(pdf)
    _page1(pen, snapshot, library)
    pdf.showPage()
    _page2(pen, snapshot, library)
    pdf.save()
    return buffer.getvalue()
