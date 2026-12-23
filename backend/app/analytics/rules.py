"""Pure Analytics 2.0 calculation helpers (no DB I/O)."""

from __future__ import annotations

from typing import Iterable, Literal
from ..marking import max_marks, rules_for

StrengthBand = Literal["secure", "partial", "limited", "none"]
FlagCategory = Literal["both", "skip_only", "wrong_only"]


def accuracy(right: int, wrong: int, *, partial: int = 0) -> float | None:
    """Accuracy = R / (R + W [+ partial]). Null when no valid attempts."""
    valid = right + wrong + partial
    if valid <= 0:
        return None
    return 100.0 * right / valid


def coverage(right: int, wrong: int, skipped: int, *, partial: int = 0) -> float | None:
    """Coverage = (R + W [+ partial]) / (R + W + S [+ partial]) on eligible questions."""
    attempted = right + wrong + partial
    eligible = attempted + skipped
    if eligible <= 0:
        return None
    return 100.0 * attempted / eligible


def attempt_rate(right: int, wrong: int, skipped: int, invalid: int = 0, *, partial: int = 0) -> float | None:
    """Overall attempt rate; invalid counted in denominator when provided."""
    denom = right + wrong + skipped + invalid + partial
    if denom <= 0:
        return None
    return 100.0 * (right + wrong + partial) / denom


def rate(numerator: int, denominator: int) -> float | None:
    if denominator <= 0:
        return None
    return 100.0 * numerator / denominator


def marks_gap_for_outcome(
    outcome: str,
    *,
    correct_marks: float,
    wrong_marks: float,
    blank_marks: float = 0.0,
    awarded: float | None = None,
) -> float:
    """Maximum attainable minus actual awarded for one question under the scheme."""
    max_attainable = float(correct_marks)
    if awarded is not None:
        return max(0.0, max_attainable - float(awarded))
    key = outcome.lower()
    if key in {"right", "r", "grace"}:
        return 0.0
    if key in {"wrong", "w"}:
        # Gap relative to full marks; negative marking is a separate display concern.
        return max_attainable - float(wrong_marks)
    if key in {"blank", "left", "l", "skip", "s"}:
        return max_attainable - float(blank_marks)
    if key in {"partial", "p"}:
        return max_attainable  # unknown partial credit without awarded marks
    if key in {"invalid", "i"}:
        return max_attainable - float(wrong_marks)
    return max_attainable


def classify_topic_flags(*, skip_count: int, wrong_count: int) -> FlagCategory | None:
    """Direct topic Venn category from presence of skip/wrong evidence (not severity)."""
    if skip_count > 0 and wrong_count > 0:
        return "both"
    if skip_count > 0:
        return "skip_only"
    if wrong_count > 0:
        return "wrong_only"
    return None


def strength_band(
    *,
    accuracy_pct: float | None,
    coverage_pct: float | None,
    eligible: int,
    accuracy_threshold: float = 90.0,
    coverage_threshold: float = 90.0,
    min_evidence: int = 5,
) -> StrengthBand:
    if accuracy_pct is None or eligible <= 0:
        return "none"
    if eligible < min_evidence:
        return "limited"
    if accuracy_pct >= accuracy_threshold and (coverage_pct or 0) >= coverage_threshold:
        return "secure"
    if accuracy_pct >= accuracy_threshold:
        return "partial"
    return "none"


def peer_correct_band(correct_share_pct: float | None, bands: Iterable[float] | None = None) -> str | None:
    """Review signal bands from peer correct share (not causal labels)."""
    if correct_share_pct is None:
        return None
    thresholds = list(bands) if bands is not None else [80, 60, 40, 20]
    for threshold in thresholds:
        if correct_share_pct >= threshold:
            return f">={threshold:g}%"
    return f"<{thresholds[-1]:g}%" if thresholds else "<20%"


def priority_sort_key(marks_gap: float, topic_id: int) -> tuple:
    """Initial priority: marks gap descending, stable topic id ascending."""
    return (-float(marks_gap), int(topic_id))


def rank_competition(scores: Iterable[float], focal: float) -> int:
    """Competition ranking (1,2,2,4): 1 + count of strictly higher scores."""
    return 1 + sum(1 for score in scores if score > focal)


def percentile_including_focal(scores: Iterable[float], focal: float) -> float | None:
    """Percentile = 100 * (below + 0.5 * equal) / N including focal student."""
    cohort = list(scores)
    if not cohort:
        return None
    below = sum(1 for score in cohort if score < focal)
    equal = sum(1 for score in cohort if score == focal)
    return 100.0 * (below + 0.5 * equal) / len(cohort)


def proper_case(text: str) -> str:
    """Title Case while preserving acronyms and the symbol pH."""
    acronyms = {"OMR", "NEET", "JEE", "PDF", "RWL", "IIT", "API"}
    parts = []
    for word in (text or "").split():
        if word.lower() == "ph":
            parts.append("pH")
        elif word.upper() in acronyms:
            parts.append(word.upper())
        elif len(word) <= 3 and word.isupper():
            parts.append(word)
        else:
            parts.append(word[:1].upper() + word[1:].lower() if word else word)
    return " ".join(parts)


def severity_label(
    *,
    skips: int,
    wrongs: int,
    eligible: int,
    skip_threshold: float = 25.0,
    wrong_threshold: float = 25.0,
    min_n: int = 5,
) -> str:
    """Severity is separate from Venn presence. Missing denominators are not plotted as zero."""
    if eligible < min_n:
        return "limited evidence"
    skip_rate = 100.0 * skips / eligible
    wrong_rate = 100.0 * wrongs / eligible
    parts = []
    if skip_rate >= skip_threshold:
        parts.append("high skip")
    if wrong_rate >= wrong_threshold:
        parts.append("high wrong")
    return ", ".join(parts) if parts else "below severity threshold"


def peer_guidance(*, category: str, correct_share: float | None, suppressed: bool) -> str:
    """Indirect counselling wording. No causal claim and no peer identity."""
    if suppressed or correct_share is None:
        return "Peer comparison unavailable for this topic."
    high = correct_share >= 60
    low = correct_share < 40
    if category == "skip_only":
        if high:
            return "Skipped where many peers succeeded — revisit preparation and check the reason."
        if low:
            return "Skipped where peers also struggled — use guided practice."
        return "Skipped with mixed peer results — revisit preparation and check your approach."
    if category == "wrong_only":
        if high:
            return "Wrong where many peers succeeded — review the solution."
        if low:
            return "Wrong where peers also struggled — revisit with a teacher."
        return "Wrong with mixed peer results — review the solution path."
    if high:
        return "Skips and wrongs where many peers succeeded — review the solution and preparation."
    if low:
        return "Skips and wrongs where peers also struggled — use guided practice with a teacher."
    return "Skips and wrongs with mixed peer results — revisit preparation and review the solution."


def pooled_accuracy(pairs: Iterable[tuple[int, int] | tuple[int, int, int]]) -> float | None:
    """Historical accuracy from pooled counts, not the average of percentages."""
    right = wrong = partial = 0
    for item in pairs:
        right += item[0]
        wrong += item[1]
        partial += item[2] if len(item) > 2 else 0
    return accuracy(right, wrong, partial=partial)


def unique_question_ids(groups: Iterable[Iterable[int]]) -> list[int]:
    """Roll up ancestor topics by distinct question id. Never double-count a descendant."""
    seen: list[int] = []
    found = set()
    for group in groups:
        for question_id in group:
            if question_id in found:
                continue
            found.add(question_id)
            seen.append(question_id)
    return seen


def primary_topic_questions(tagged: Iterable[tuple[int, int, bool]]) -> dict[int, list[int]]:
    """Each question contributes to one primary topic. Secondary tags are non-additive."""
    chosen: dict[int, int] = {}
    primary_locked: set[int] = set()
    for question_id, topic_id, is_primary in tagged:
        if question_id in primary_locked:
            continue
        if is_primary or question_id not in chosen:
            chosen[question_id] = topic_id
        if is_primary:
            primary_locked.add(question_id)
    grouped: dict[int, list[int]] = {}
    for question_id, topic_id in chosen.items():
        grouped.setdefault(topic_id, []).append(question_id)
    return grouped


def schemes_comparable(left, right) -> bool:
    """Comparable when all marking rules and question counts match."""
    return left == right


def marking_signature(exam) -> tuple:
    rules = rules_for(exam)
    sections = tuple((q, r.kind, float(r.correct_marks), float(r.wrong_marks), float(r.blank_marks)) for q, r in sorted(rules.items()))
    return (
        getattr(exam, "marking_scheme", "standard") or "standard",
        int(getattr(exam.layout, "total_questions", 0)),
        float(exam.correct_marks), float(exam.wrong_marks), float(exam.unattempted_marks),
        float(max_marks(exam, rules=rules)), sections,
    )


def snapshot_cache_key(
    *,
    student_id: int | None,
    exam_id: int,
    result_revision: str,
    settings_version: int,
    cohort_size: int,
    analytics_version: str = "2.0",
) -> str:
    return "|".join(
        [
            analytics_version,
            str(student_id or 0),
            str(exam_id),
            result_revision,
            str(settings_version),
            str(cohort_size),
        ]
    )


def venn_union_count(*, skip_only: int, both: int, wrong_only: int) -> int:
    """Distinct direct topic labels, not question counts."""
    return skip_only + both + wrong_only
