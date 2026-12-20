"""Topic classification shared by the API and both PDF renderers. No database access."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from .rules import (
    accuracy,
    classify_topic_flags,
    coverage,
    peer_correct_band,
    peer_guidance,
    priority_sort_key,
    rate,
    severity_label,
    strength_band,
    unique_question_ids,
)
from .schemas import ChapterCell, PeerEvidence, PriorityRow, StrengthRow, TopicFlagRow
from .settings import AnalyticsSettings, allow

STUDENT_FLAG_CAP = 4
STUDENT_STRENGTH_CAP = 8
STUDENT_PRIORITY_CAP = 3
ADMIN_FLAG_CAP = 8
ADMIN_STRENGTH_CAP = 10
ADMIN_PRIORITY_CAP = 12
ADMIN_CHAPTER_CAP = 10


@dataclass
class QuestionFact:
    number: int
    outcome: str
    marks: float
    gap: float
    subject_name: str
    concepts: list[tuple[int, str, str, str]] = field(default_factory=list)


def chapter_name(path: str, chapter_topic: str) -> str:
    parts = [part.strip() for part in (path or "").split("/") if part.strip()]
    if len(parts) >= 3:
        return parts[1]
    if len(parts) == 2:
        return parts[1]
    if "·" in chapter_topic:
        return chapter_topic.split("·", 1)[0].strip()
    return chapter_topic or "Unclassified"


def _peer_evidence(
    question_ids: list[int],
    peers_by_question: dict[int, list[tuple[int, str]]],
    *,
    category: str,
    settings: AnalyticsSettings,
    audience: str,
) -> PeerEvidence:
    sheets: dict[int, dict[str, int]] = defaultdict(lambda: {"R": 0, "W": 0, "L": 0, "I": 0})
    totals = {"R": 0, "W": 0, "L": 0, "I": 0}
    for question_id in question_ids:
        for sheet_id, rwl in peers_by_question.get(question_id, []):
            key = rwl if rwl in totals else "I"
            sheets[sheet_id][key] += 1
            totals[key] += 1
    denominator = totals["R"] + totals["W"] + totals["L"]
    share = (100.0 * totals["R"] / denominator) if denominator else None
    suppressed = len(sheets) < settings.rules.peer_min_cohort
    # Full peer response totals stay on the snapshot for the compact PDF.
    # student_view() strips counts for the student API JSON payload.
    band = None if share is None or suppressed else peer_correct_band(share, settings.rules.peer_bands)
    recommendation = ""
    if allow(settings, "peer_recommendations", audience):
        recommendation = peer_guidance(category=category, correct_share=None if suppressed else share, suppressed=suppressed)
    return PeerEvidence(
        peers=0 if suppressed and audience == "student" else len(sheets),
        peer_right=0 if suppressed else totals["R"],
        peer_wrong=0 if suppressed else totals["W"],
        peer_left=0 if suppressed else totals["L"],
        response_denominator=0 if suppressed else denominator,
        correct_share=None if suppressed else share,
        band=band,
        suppressed=suppressed,
        recommendation=recommendation,
    )


def analyse_questions(
    questions: list[QuestionFact],
    peers_by_question: dict[int, list[tuple[int, str]]],
    settings: AnalyticsSettings,
    *,
    audience: str,
) -> tuple[list[StrengthRow], dict[str, list[TopicFlagRow]], list[ChapterCell], list[str]]:
    """Direct-tag strengths and Venn flags. Secondary tags do not add to totals."""
    direct: dict[int, list[QuestionFact]] = defaultdict(list)
    labels: dict[int, tuple[str, str, str]] = {}
    untagged: list[QuestionFact] = []
    limitations: list[str] = []
    multi = 0
    for question in questions:
        if question.outcome == "grace":
            continue
        if not question.concepts:
            if question.outcome in {"blank", "wrong", "invalid"}:
                untagged.append(question)
            continue
        if len(question.concepts) > 1:
            multi += 1
        concept_id, path, subject_name, chapter_topic = question.concepts[0]
        labels[concept_id] = (path, subject_name, chapter_topic)
        direct[concept_id].append(question)

    if multi:
        limitations.append(
            "Questions with more than one tag are counted once under the primary tag. Secondary tags are not added again."
        )
    if untagged:
        limitations.append(f"{len(untagged)} untagged question(s) are listed as unclassified.")

    strengths: list[StrengthRow] = []
    flags: dict[str, list[TopicFlagRow]] = {"both": [], "skip_only": [], "wrong_only": []}
    chapters: dict[tuple[str, str], dict] = {}

    def add_topic(topic_id: int, path: str, subject_name: str, chapter_topic: str, rows: list[QuestionFact]) -> None:
        right = sum(1 for row in rows if row.outcome == "right")
        wrong = [row for row in rows if row.outcome == "wrong"]
        skipped = [row for row in rows if row.outcome == "blank"]
        partial = sum(1 for row in rows if row.outcome == "partial")
        invalid = sum(1 for row in rows if row.outcome == "invalid")
        eligible = right + len(wrong) + len(skipped) + partial
        acc = accuracy(right, len(wrong), partial=partial)
        cov = coverage(right, len(wrong), len(skipped), partial=partial)
        band = strength_band(
            accuracy_pct=acc,
            coverage_pct=cov,
            eligible=eligible,
            accuracy_threshold=settings.rules.accuracy_threshold,
            coverage_threshold=settings.rules.coverage_threshold,
            min_evidence=settings.rules.min_topic_evidence,
        )
        if band != "none":
            strengths.append(
                StrengthRow(
                    id=topic_id,
                    path=path,
                    subject_name=subject_name,
                    chapter_topic=chapter_topic,
                    questions=sorted(row.number for row in rows if row.outcome == "right"),
                    accuracy=acc,
                    coverage=cov,
                    eligible=eligible,
                    right=right,
                    band=band,
                    view="direct",
                )
            )
        category = classify_topic_flags(skip_count=len(skipped), wrong_count=len(wrong))
        gap_rows = skipped + wrong + [row for row in rows if row.outcome == "invalid"]
        gap = round(sum(row.gap for row in gap_rows), 2)
        chapter = chapter_name(path, chapter_topic)
        cell = chapters.setdefault(
            (subject_name, chapter),
            {"gap": 0.0, "skip": 0, "wrong": 0, "questions": []},
        )
        cell["gap"] = round(cell["gap"] + gap, 2)
        cell["skip"] += len(skipped)
        cell["wrong"] += len(wrong)
        cell["questions"].extend(row.number for row in gap_rows)
        if category is None or not allow(settings, "flag_topics", audience):
            return
        question_ids = sorted({row.number for row in skipped + wrong})
        flags[category].append(
            TopicFlagRow(
                id=topic_id,
                path=path,
                subject_name=subject_name,
                chapter_topic=chapter_topic,
                category=category,
                view="direct",
                skip_questions=sorted(row.number for row in skipped),
                wrong_questions=sorted(row.number for row in wrong),
                skip_count=len(skipped),
                wrong_count=len(wrong),
                eligible=eligible,
                marks_gap=gap,
                severity=severity_label(
                    skips=len(skipped),
                    wrongs=len(wrong),
                    eligible=eligible,
                    skip_threshold=settings.rules.skip_severity_pct,
                    wrong_threshold=settings.rules.wrong_severity_pct,
                    min_n=settings.rules.min_topic_evidence,
                ),
                peers=_peer_evidence(
                    question_ids,
                    peers_by_question,
                    category=category,
                    settings=settings,
                    audience=audience,
                ),
            )
        )
        if invalid:
            limitations.append("invalid-responses")

    for concept_id, rows in direct.items():
        path, subject_name, chapter_topic = labels[concept_id]
        add_topic(concept_id, path, subject_name, chapter_topic, rows)
    if untagged:
        add_topic(0, "Unclassified", "Unclassified", "Untagged Questions", untagged)

    order = {"secure": 0, "partial": 1, "limited": 2, "none": 3}
    strengths.sort(key=lambda row: (order.get(row.band, 9), -(row.accuracy or 0), row.id))
    for rows in flags.values():
        rows.sort(key=lambda row: priority_sort_key(row.marks_gap, row.id))
    chapter_rows = [
        ChapterCell(
            subject_name=subject,
            chapter=chapter,
            marks_gap=round(info["gap"], 2),
            skip_count=info["skip"],
            wrong_count=info["wrong"],
            questions=sorted(set(info["questions"])),
        )
        for (subject, chapter), info in chapters.items()
        if info["gap"] or info["skip"] or info["wrong"]
    ]
    chapter_rows.sort(key=lambda row: (-row.marks_gap, row.subject_name, row.chapter))
    cleaned = []
    invalid_seen = False
    for item in limitations:
        if item == "invalid-responses":
            if not invalid_seen:
                cleaned.append("Invalid responses are counted separately and are not treated as skips.")
                invalid_seen = True
            continue
        if item not in cleaned:
            cleaned.append(item)
    return strengths, flags, chapter_rows, cleaned


def rollup_question_ids(groups: list[list[int]]) -> list[int]:
    return unique_question_ids(groups)


def priorities_from_flags(
    flags: dict[str, list[TopicFlagRow]],
    *,
    audience: str,
    settings: AnalyticsSettings,
) -> list[PriorityRow]:
    labels = {
        "both": "Priority Learning Areas",
        "skip_only": "Topics To Explore Further",
        "wrong_only": "Topics To Practise Again",
    }
    rows: list[PriorityRow] = []
    for category, items in flags.items():
        for row in items:
            rows.append(
                PriorityRow(
                    id=row.id,
                    label=row.chapter_topic or row.path,
                    subject_name=row.subject_name,
                    category=labels.get(category, category),
                    marks_gap=row.marks_gap,
                    questions=sorted(set(row.skip_questions) | set(row.wrong_questions)),
                    peer_signal=(row.peers.band or "") if row.peers and allow(settings, "detailed_peer_charts", audience) else "",
                    action=row.peers.recommendation if row.peers else "",
                )
            )
    rows.sort(key=lambda row: priority_sort_key(row.marks_gap, row.id))
    return rows


def compact_lists(
    *,
    strengths: list[StrengthRow],
    flags: dict[str, list[TopicFlagRow]],
    priorities: list[PriorityRow],
    chapters: list[ChapterCell],
    audience: str,
    flag_cap: int | None = None,
    strength_cap: int | None = None,
    priority_cap: int | None = None,
    chapter_cap: int | None = None,
) -> tuple[list[StrengthRow], dict[str, list[TopicFlagRow]], list[PriorityRow], list[ChapterCell], int]:
    if audience == "student":
        flag_cap = STUDENT_FLAG_CAP if flag_cap is None else flag_cap
        strength_cap = STUDENT_STRENGTH_CAP if strength_cap is None else strength_cap
        priority_cap = STUDENT_PRIORITY_CAP if priority_cap is None else priority_cap
        chapter_cap = 6 if chapter_cap is None else chapter_cap
    else:
        flag_cap = ADMIN_FLAG_CAP if flag_cap is None else flag_cap
        strength_cap = ADMIN_STRENGTH_CAP if strength_cap is None else strength_cap
        priority_cap = ADMIN_PRIORITY_CAP if priority_cap is None else priority_cap
        chapter_cap = ADMIN_CHAPTER_CAP if chapter_cap is None else chapter_cap
    omitted = max(0, len(strengths) - strength_cap)
    compact_flags: dict[str, list[TopicFlagRow]] = {}
    for key, rows in flags.items():
        omitted += max(0, len(rows) - flag_cap)
        compact_flags[key] = rows[:flag_cap]
    omitted += max(0, len(priorities) - priority_cap)
    omitted += max(0, len(chapters) - chapter_cap)
    return (
        strengths[:strength_cap],
        compact_flags,
        priorities[:priority_cap],
        chapters[:chapter_cap],
        omitted,
    )


def correct_share(right: int, eligible: int) -> float | None:
    return rate(right, eligible)
