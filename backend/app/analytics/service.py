"""Build Analytics 2.0 snapshots from published scorecards (shared student/admin path)."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..analytics_models import AnalyticsIntervention, AnalyticsNote, AnalyticsTarget
from ..marking import max_marks, rules_for
from ..models import AppUser, Exam, ExamSheet, SheetQuestionResult
from ..permissions import user_can
from ..routers.student_scorecards import load_student_scorecard
from .engine import QuestionFact, analyse_questions, correct_share, priorities_from_flags
from .rules import (
    accuracy,
    attempt_rate,
    coverage,
    marks_gap_for_outcome,
    percentile_including_focal,
    rank_competition,
    marking_signature,
    schemes_comparable,
)
from .schemas import (
    ActionItem,
    AnalyticsMeta,
    AnalyticsSnapshot,
    CohortStanding,
    HistoryPoint,
    QuestionCell,
    ScoreScenario,
    ScoreSummary,
    StudentIdentity,
    SubjectSummary,
    student_view,
)
from .settings import (
    AnalyticsSettings,
    allow,
    merge_settings,
    policy_for_exam_type,
)

Audience = Literal["student", "admin"]
ANALYTICS_VERSION = "2.0"


def require_analytics_access(user: AppUser, db: Session) -> None:
    if not user_can(user, "reports", "view", db):
        raise HTTPException(status_code=403, detail="Reports permission required for analytics.")


def build_snapshot(
    db: Session,
    *,
    exam_id: int,
    sheet_id: int,
    audience: Audience,
    settings: AnalyticsSettings | None = None,
    settings_version: int = 1,
    user: AppUser | None = None,
) -> AnalyticsSnapshot:
    cfg = settings or merge_settings()
    if not cfg.general.enabled or not cfg.general.feature_flag:
        raise HTTPException(status_code=404, detail="Analytics 2.0 is disabled.")
    if user is not None:
        require_analytics_access(user, db)

    exam = db.get(Exam, exam_id)
    sheet = db.get(ExamSheet, sheet_id)
    if not exam or not sheet or exam.status != "published":
        raise HTTPException(status_code=404, detail="Published scorecard not found.")

    card = load_student_scorecard(db, exam_id, sheet_id)
    rules = rules_for(exam)
    overall = card.overall
    right, wrong, skipped, invalid = overall.right, overall.wrong, overall.blank, overall.invalid
    partial = overall.partial or 0
    marks_gap = _total_marks_gap(card.questions, exam=exam, rules=rules)

    subjects = [
        SubjectSummary(
            subject_id=row.subject_id,
            subject_name=row.subject_name,
            right=row.right,
            wrong=row.wrong,
            skipped=row.blank,
            invalid=row.invalid,
            score=row.score,
            max_score=row.max_score,
            accuracy=row.valid_accuracy,
            marks_gap=_subject_gap(card.questions, row.subject_name, exam=exam, rules=rules),
        )
        for row in card.subjects
    ]

    facts = [
        QuestionFact(
            number=question.question_no,
            outcome=question.outcome,
            marks=question.marks,
            gap=0.0 if question.outcome == "grace" else _gap_for_question(question, exam=exam, rules=rules),
            subject_name=question.subject_name,
            concepts=[(concept.id, concept.path, concept.subject_name, concept.chapter_topic) for concept in question.concepts],
        )
        for question in card.questions
    ]
    strengths, flags, chapters, topic_limits = analyse_questions(
        facts,
        _peer_map(db, exam_id=exam.id, sheet_id=sheet.id),
        cfg,
        audience=audience,
    )
    priorities = priorities_from_flags(flags, audience=audience, settings=cfg)
    scenarios = _scenarios(overall.score, overall.max_score, card.questions, exam=exam, rules=rules)
    standing = _standing(db, exam=exam, sheet=sheet, card_score=overall.score, settings=cfg, audience=audience)
    history, history_note = _history(db, exam=exam, sheet=sheet)
    actions = _actions(db, student_id=sheet.student_id, audience=audience)
    target_label, target_approved = _target(db, student_id=sheet.student_id)
    notes = _notes(db, student_id=sheet.student_id) if audience == "admin" and allow(cfg, "confidential_notes", "admin") else []

    recomputed = round(sum(question.marks for question in card.questions), 2)
    discrepancy = round(float(overall.score) - recomputed, 2)
    if abs(discrepancy) <= 0.009:
        discrepancy = None
    negative_marks = round(
        sum(question.marks for question in card.questions if question.marks < 0 and question.outcome != "grace"),
        2,
    )
    page_cap = cfg.rules.student_page_cap if audience == "student" else cfg.rules.admin_page_max
    limitations = list(topic_limits)
    if history_note:
        limitations.append(history_note)
    if not card.topics:
        limitations.append("Topic tags unavailable for some or all questions.")
    if cfg.rules.weighted_priority_enabled:
        limitations.append("Weighted priority is stored but not used. Topics are sorted by marks gap until the weights are calibrated.")
    legacy = [row.chapter_topic for row in (card.topics_strength or [])]

    snapshot = AnalyticsSnapshot(
        meta=AnalyticsMeta(
            analytics_version=ANALYTICS_VERSION,
            settings_version=settings_version,
            exam_id=exam.id,
            exam_name=exam.name,
            exam_date=exam.exam_date,
            exam_type=exam.exam_type or "",
            sheet_id=sheet.id,
            student_id=sheet.student_id,
            audience=audience,
            generated_at=datetime.now(),
            limitations=limitations,
            omitted_topic_count=0,
        ),
        student=StudentIdentity(
            name=card.student.name,
            roll_no=card.student.roll_no,
            class_name=card.student.class_name,
            section=card.student.section,
            session=card.student.session,
        ),
        score=ScoreSummary(
            official_score=overall.score,
            max_score=overall.max_score,
            percentage=card.percentage,
            right=right,
            wrong=wrong,
            skipped=skipped,
            invalid=invalid,
            partial=partial,
            grace=overall.grace,
            accuracy=accuracy(right, wrong, partial=partial),
            coverage=coverage(right, wrong, skipped, partial=partial),
            attempt_rate=attempt_rate(right, wrong, skipped, invalid, partial=partial),
            correct_share=correct_share(right, right + wrong + skipped + partial),
            marks_gap=marks_gap,
            negative_marks=negative_marks,
            correct_marks=float(exam.correct_marks),
            wrong_marks=float(exam.wrong_marks),
            blank_marks=float(exam.unattempted_marks),
            recomputed_score=recomputed if audience == "admin" else None,
            discrepancy=discrepancy if audience == "admin" else None,
        ),
        subjects=subjects,
        strengths=strengths,
        flags=flags,
        priorities=priorities,
        scenarios=scenarios,
        standing=standing,
        history_available=len(history) > 1,
        history=history if len(history) > 1 else [],
        chapters=chapters,
        questions=[
            QuestionCell(
                question_no=question.question_no,
                subject_name=question.subject_name or "Unassigned",
                outcome=question.outcome,  # type: ignore[arg-type]
            )
            for question in card.questions
        ],
        actions=actions,
        target_label=target_label,
        target_approved=target_approved,
        legacy_strengths=legacy if audience == "admin" else [],
        confidential_notes=notes,
        internal_alerts=[],
        page_budget={"cap": page_cap, "audience": audience},
    )
    return snapshot


def serialize_snapshot(snapshot: AnalyticsSnapshot, audience: Audience, settings: AnalyticsSettings | None = None) -> dict:
    if audience == "student":
        # Student preview/PDF omit raw peer charts; guidance text remains.
        return student_view(snapshot, detailed_peers=False)
    data = snapshot.model_dump(mode="json")
    cfg = settings
    if cfg is not None and not allow(cfg, "confidential_notes", "admin"):
        data["confidential_notes"] = []
        data["internal_alerts"] = []
    return data


def _gap_for_question(question, *, exam, rules) -> float:
    rule = rules.get(question.question_no) if rules else None
    correct = rule.correct_marks if rule else exam.correct_marks
    wrong = rule.wrong_marks if rule else exam.wrong_marks
    return marks_gap_for_outcome(
        question.outcome,
        correct_marks=correct,
        wrong_marks=wrong,
        blank_marks=exam.unattempted_marks,
        awarded=question.marks,
    )


def _total_marks_gap(questions, *, exam, rules) -> float:
    return round(sum(_gap_for_question(q, exam=exam, rules=rules) for q in questions if q.outcome != "grace"), 2)


def _subject_gap(questions, subject_name, *, exam, rules) -> float:
    return round(
        sum(
            _gap_for_question(q, exam=exam, rules=rules)
            for q in questions
            if q.subject_name == subject_name and q.outcome != "grace"
        ),
        2,
    )


def _peer_map(db: Session, *, exam_id: int, sheet_id: int) -> dict[int, list[tuple[int, str]]]:
    rows = db.execute(
        select(ExamSheet.id, SheetQuestionResult.question_no, SheetQuestionResult.rwl)
        .join(SheetQuestionResult, SheetQuestionResult.sheet_id == ExamSheet.id)
        .where(
            ExamSheet.exam_id == exam_id,
            ExamSheet.status == "evaluated",
            ExamSheet.student_id.is_not(None),
            ExamSheet.id != sheet_id,
        )
    ).all()
    grouped: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for peer_sheet, question_no, rwl in rows:
        grouped[int(question_no)].append((int(peer_sheet), str(rwl)))
    return grouped


def _scenarios(score: float, max_score: float, questions, *, exam, rules) -> list[ScoreScenario]:
    """Bound score scenarios to actual outcomes and section marking rules."""
    available_skips = []
    available_wrongs = []
    for question in questions:
        if question.outcome not in {"blank", "wrong", "invalid"}:
            continue
        rule = rules.get(question.question_no) if rules else None
        correct = float(rule.correct_marks if rule else exam.correct_marks)
        gain = max(0.0, correct - float(question.marks))
        (available_skips if question.outcome == "blank" else available_wrongs).append(gain)
    available_skips.sort(reverse=True)
    available_wrongs.sort(reverse=True)

    def conversion(skip_count: int, wrong_count: int) -> tuple[int, int, float]:
        selected_skips = available_skips[:skip_count]
        selected_wrongs = available_wrongs[:wrong_count]
        return len(selected_skips), len(selected_wrongs), round(sum(selected_skips) + sum(selected_wrongs), 2)

    scenarios = []
    for skips, wrongs, label in (
        (0, 0, "Baseline (no change)"),
        (5, 0, "Convert 5 Skips"),
        (0, 5, "Convert 5 Wrongs"),
        (5, 5, "Convert 5 Skips And 5 Wrongs"),
    ):
        converted_skips, converted_wrongs, gain = conversion(skips, wrongs)
        scenarios.append(
            ScoreScenario(
                label=label,
                converted_skips=converted_skips,
                converted_wrongs=converted_wrongs,
                projected_score=round(min(float(max_score), float(score) + gain), 2),
                gain=gain,
            )
        )
    return scenarios


def _history(db: Session, *, exam, sheet) -> tuple[list[HistoryPoint], str]:
    if not sheet.student_id:
        return [], ""
    rows = (
        db.query(ExamSheet, Exam)
        .join(Exam, Exam.id == ExamSheet.exam_id)
        .filter(
            ExamSheet.student_id == sheet.student_id,
            ExamSheet.status == "evaluated",
            Exam.status == "published",
        )
        .order_by(Exam.exam_date, Exam.id)
        .all()
    )
    points: list[HistoryPoint] = []
    incomparable = 0
    target_signature = marking_signature(exam)
    for other_sheet, other in rows:
        try:
            other_signature = marking_signature(other)
            other_max = other_signature[5]
        except (ValueError, TypeError, AttributeError):
            incomparable += 1
            continue
        if not schemes_comparable(other_signature, target_signature):
            incomparable += 1
            continue
        percentage = (other_sheet.raw_score / other_max * 100) if other_max else None
        points.append(
            HistoryPoint(
                exam_id=other.id,
                exam_name=other.name,
                exam_date=other.exam_date,
                score=float(other_sheet.raw_score or 0),
                max_score=float(other_max or 0),
                percentage=round(percentage, 2) if percentage is not None else None,
                comparable=True,
            )
        )
    note = ""
    if incomparable:
        note = f"{incomparable} earlier test(s) have invalid marking rules and are not plotted."
    return points, note


def _actions(db: Session, *, student_id: int | None, audience: Audience) -> list[ActionItem]:
    if not student_id:
        return []
    rows = (
        db.query(AnalyticsIntervention)
        .filter(AnalyticsIntervention.student_id == student_id)
        .order_by(AnalyticsIntervention.due_date, AnalyticsIntervention.id)
        .all()
    )
    items = []
    for row in rows:
        shared = bool(row.shared_with_student)
        if audience == "student" and not shared:
            continue
        items.append(
            ActionItem(
                id=row.id,
                label=row.label,
                status=row.status,
                due_date=row.due_date,
                shared=shared,
            )
        )
    return items


def _target(db: Session, *, student_id: int | None) -> tuple[str, bool]:
    if not student_id:
        return "", False
    approved = (
        db.query(AnalyticsTarget)
        .filter(AnalyticsTarget.student_id == student_id, AnalyticsTarget.approved.is_(True))
        .order_by(AnalyticsTarget.id.desc())
        .first()
    )
    if approved:
        return approved.label, True
    suggestion = (
        db.query(AnalyticsTarget)
        .filter(AnalyticsTarget.student_id == student_id)
        .order_by(AnalyticsTarget.id.desc())
        .first()
    )
    if suggestion:
        return suggestion.label, False
    return "", False


def _notes(db: Session, *, student_id: int | None) -> list[str]:
    if not student_id:
        return []
    rows = (
        db.query(AnalyticsNote)
        .filter(AnalyticsNote.student_id == student_id)
        .order_by(AnalyticsNote.id.desc())
        .limit(8)
        .all()
    )
    return [row.body for row in rows if row.body]


def _standing(db: Session, *, exam, sheet, card_score: float, settings: AnalyticsSettings, audience: Audience) -> CohortStanding | None:
    peers = (
        db.query(ExamSheet)
        .filter(
            ExamSheet.exam_id == exam.id,
            ExamSheet.status == "evaluated",
            ExamSheet.student_id.is_not(None),
        )
        .all()
    )
    scores = [float(row.raw_score) for row in peers if row.raw_score is not None]
    size = len(scores)
    policy = policy_for_exam_type(settings, exam.exam_type or "")
    enough = size >= settings.rules.peer_min_cohort
    if audience == "admin":
        show_rank = allow(settings, "routine_rank", "admin") or allow(settings, "competitive_rank_percentile", "admin")
        show_pct = show_rank
        show_avg = allow(settings, "batch_average", "admin")
        show_high = allow(settings, "batch_highest", "admin")
    else:
        show_rank = bool(policy.student_rank and allow(settings, "competitive_rank_percentile", "student"))
        show_pct = bool(policy.student_percentile and allow(settings, "competitive_rank_percentile", "student"))
        show_avg = bool(policy.batch_average and allow(settings, "batch_average", "student"))
        show_high = bool(policy.batch_highest and allow(settings, "batch_highest", "student"))
    if not enough:
        show_rank = False
        show_pct = False
    return CohortStanding(
        cohort_name=f"{exam.name} · evaluated cohort",
        cohort_size=size,
        rank=rank_competition(scores, card_score) if show_rank and scores else None,
        percentile=percentile_including_focal(scores, card_score) if show_pct and scores else None,
        batch_average=round(sum(scores) / size, 2) if show_avg and scores else None,
        batch_highest=max(scores) if show_high and scores else None,
        method="competition ranking (1, 2, 2, 4); internal percentile includes this student",
        shown=bool(show_rank or show_pct or show_avg or show_high),
    )
