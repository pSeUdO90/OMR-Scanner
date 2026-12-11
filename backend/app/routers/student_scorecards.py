"""Staff-only, single-sheet reports. This does not use class or profile analytics."""

from collections import defaultdict
from datetime import date
from math import isfinite
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from ..database import get_db
from ..models import AppUser, Exam, ExamSheet, OmrLayout, SheetQuestionResult, Student, Subject
from ..permissions import user_can
from ..profile_models import CohortSnapshot
from ..scoring import grace_questions
from ..security import get_current_user
from ..syllabus_models import ExamSyllabus
from ..syllabus_service import catalog, mapping_rows

router = APIRouter(prefix="/api/exams", tags=["student-scorecards"])

AnswerOutcome = Literal["right", "wrong", "blank", "invalid"]
QuestionOutcome = Literal["right", "wrong", "blank", "invalid", "grace"]
OUTCOMES: dict[str, AnswerOutcome] = {"R": "right", "W": "wrong", "L": "blank", "I": "invalid"}
RecordId = Annotated[int, Path(gt=0, le=2**63 - 1)]


class ExamIdentity(BaseModel):
    id: int
    name: str
    exam_date: date
    exam_type: str


class StudentIdentity(BaseModel):
    name: str
    roll_no: str
    class_name: str
    section: str
    session: str


class Evidence(BaseModel):
    right: int
    wrong: int
    blank: int
    invalid: int
    total: int
    valid_accuracy: float | None


class ScoreBreakdown(Evidence):
    # Total includes grace; the four answer buckets and valid accuracy do not.
    grace: int
    score: float
    max_score: float


class SubjectBreakdown(ScoreBreakdown):
    subject_id: int | None
    subject_name: str


class Concept(BaseModel):
    id: int
    path: str


class Question(BaseModel):
    question_no: int
    subject_name: str
    marked: str | None
    correct: str | None
    outcome: QuestionOutcome
    marks: float
    concepts: list[Concept]
    evidence_type: Literal["direct", "linked"] | None


class TopicEvidence(Concept):
    direct: Evidence
    linked: Evidence


class RevisionPriority(Concept):
    wrong_questions: list[int]
    blank_questions: list[int]
    direct_questions: int


class StudentScorecard(BaseModel):
    exam: ExamIdentity
    student: StudentIdentity
    sheet_id: int
    overall: ScoreBreakdown
    percentage: float | None
    subjects: list[SubjectBreakdown]
    questions: list[Question]
    mapped_questions: int
    topics: list[TopicEvidence]
    revision_priorities: list[RevisionPriority]


def _counts(questions: list[Question]) -> dict:
    counts = dict.fromkeys(OUTCOMES.values(), 0)
    for q in questions:
        if q.outcome != "grace":
            counts[q.outcome] += 1
    valid = counts["right"] + counts["wrong"]
    return {
        **counts,
        "total": len(questions),
        "valid_accuracy": round(100 * counts["right"] / valid, 2) if valid else None,
    }


def _breakdown(questions: list[Question], *, score: float, max_score: float) -> ScoreBreakdown:
    return ScoreBreakdown(
        **_counts(questions),
        grace=sum(q.outcome == "grace" for q in questions),
        score=score,
        max_score=max_score,
    )


def _concepts_for_exam(db: Session, exam_id: int) -> tuple[dict[int, list[int]], dict[int, Concept], set[int]]:
    assignment = db.get(ExamSyllabus, exam_id)
    if not assignment:
        return {}, {}, set()
    links_by_question = {
        row.question_no: [link.node_id for link in row.concepts]
        for row in mapping_rows(db, exam_id)
        if row.concepts
    }
    if not links_by_question:
        return {}, {}, set()
    nodes = catalog(db, assignment.curriculum_id)
    concepts = {node["id"]: Concept(id=node["id"], path=node["path"]) for node in nodes}
    active = {node["id"] for node in nodes if not node["effective_archived"]}
    return links_by_question, concepts, active


def _revision_key(priority: RevisionPriority) -> tuple:
    return (-len(priority.wrong_questions), -len(priority.blank_questions), priority.path, priority.id)


def _topic_report(questions: list[Question], active: set[int]) -> tuple[list[TopicEvidence], list[RevisionPriority]]:
    direct = defaultdict(list)
    linked = defaultdict(list)
    included = {}
    for q in questions:
        if q.outcome == "grace":
            continue
        for concept in q.concepts:
            included[concept.id] = concept
            (linked if q.evidence_type == "linked" else direct)[concept.id].append(q)

    evidence, priorities = [], []
    for concept in sorted(included.values(), key=lambda c: (c.path.casefold(), c.id)):
        own = direct[concept.id]
        evidence.append(TopicEvidence(
            id=concept.id,
            path=concept.path,
            direct=Evidence(**_counts(own)),
            linked=Evidence(**_counts(linked[concept.id])),
        ))
        wrong = [q.question_no for q in own if q.outcome == "wrong"]
        blank = [q.question_no for q in own if q.outcome == "blank"]
        # A shared or invalid answer never singles out a concept for revision.
        if concept.id in active and (wrong or blank):
            priorities.append(RevisionPriority(
                id=concept.id,
                path=concept.path,
                wrong_questions=wrong,
                blank_questions=blank,
                direct_questions=len(own),
            ))
    return evidence, sorted(priorities, key=_revision_key)[:5]


@router.get("/{exam_id}/scorecards/{sheet_id}", response_model=StudentScorecard)
def get_student_scorecard(
    exam_id: RecordId,
    sheet_id: RecordId,
    response: Response,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
) -> StudentScorecard:
    if not user_can(user, "reports", "view", db):
        raise HTTPException(403, "You do not have permission to view reports")

    other_sheet = aliased(ExamSheet)
    duplicate = select(other_sheet.id).where(
        other_sheet.exam_id == ExamSheet.exam_id,
        other_sheet.student_id == ExamSheet.student_id,
        other_sheet.status == "evaluated",
        other_sheet.id != ExamSheet.id,
    ).exists()
    # Fetch eligibility, official score and answer rows in one read, so a concurrent
    # reset or rescore can't mix results from different publication states.
    rows = db.execute(
        select(ExamSheet, Exam, OmrLayout.total_questions, Student, CohortSnapshot, duplicate,
               SheetQuestionResult, Subject.name)
        .select_from(ExamSheet)
        .join(Exam, Exam.id == ExamSheet.exam_id)
        .join(OmrLayout, OmrLayout.id == Exam.layout_id)
        .outerjoin(Student, Student.id == ExamSheet.student_id)
        .outerjoin(CohortSnapshot, (CohortSnapshot.sheet_id == ExamSheet.id)
                   & (CohortSnapshot.student_id == ExamSheet.student_id))
        .outerjoin(SheetQuestionResult, SheetQuestionResult.sheet_id == ExamSheet.id)
        .outerjoin(Subject, Subject.id == SheetQuestionResult.subject_id)
        .where(ExamSheet.id == sheet_id, ExamSheet.exam_id == exam_id)
        .order_by(SheetQuestionResult.question_no)
    ).all()
    if not rows:
        raise HTTPException(404, "Sheet not found in this exam")
    sheet, exam, total, student, snapshot, has_duplicate, _, _ = rows[0]
    if exam.status != "published":
        raise HTTPException(409, "Publish the exam before generating a student scorecard")
    if sheet.status != "evaluated" or student is None or has_duplicate:
        raise HTTPException(409, "A scorecard requires one uniquely evaluated, matched sheet for this student")

    unavailable = "This result does not have complete scorecard data"
    answer_rows = [(question, subject_name) for *_, question, subject_name in rows if question is not None]
    if (
        total < 1
        or [row.question_no for row, _ in answer_rows] != list(range(1, total + 1))
        or not all(isfinite(x) for x in (sheet.raw_score, sheet.max_score, exam.correct_marks,
                                         exam.wrong_marks, exam.unattempted_marks))
        or sheet.max_score < 0
    ):
        raise HTTPException(409, unavailable)
    try:
        grace = grace_questions(exam)
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(409, unavailable) from exc
    if any(row.rwl not in OUTCOMES for row, _ in answer_rows):
        raise HTTPException(409, unavailable)

    links_by_question, concepts, active = _concepts_for_exam(db, exam_id)
    subjects: dict[tuple[int | None, str], list[Question]] = {}
    questions = []
    marks = {
        "right": exam.correct_marks,
        "wrong": exam.wrong_marks,
        "blank": exam.unattempted_marks,
        "invalid": exam.wrong_marks,
        "grace": exam.correct_marks,
    }
    for row, subject_name in answer_rows:
        outcome = "grace" if row.question_no in grace else OUTCOMES[row.rwl]
        subject_name = subject_name or ("Unassigned" if row.subject_id is None else "Unknown subject")
        node_ids = links_by_question.get(row.question_no, []) if outcome != "grace" else []
        mapped = [concepts[node_id] for node_id in node_ids if node_id in concepts]
        question = Question(
            question_no=row.question_no,
            subject_name=subject_name,
            marked=row.marked or None,
            correct=row.correct if row.correct and row.correct != "GG" else None,
            outcome=outcome,
            marks=marks[outcome],
            concepts=mapped,
            evidence_type=("linked" if len(node_ids) > 1 else "direct") if mapped else None,
        )
        questions.append(question)
        subjects.setdefault((row.subject_id, subject_name), []).append(question)

    topic_rows, priorities = _topic_report(questions, active)
    enrolment = snapshot or student
    percentage = sheet.raw_score / sheet.max_score * 100 if sheet.max_score else None
    response.headers["Cache-Control"] = "private, no-store"
    return StudentScorecard(
        exam=ExamIdentity(id=exam.id, name=exam.name, exam_date=exam.exam_date, exam_type=exam.exam_type),
        student=StudentIdentity(
            name=student.name, roll_no=student.roll_no, class_name=enrolment.class_name,
            section=enrolment.section, session=enrolment.session,
        ),
        sheet_id=sheet.id,
        overall=_breakdown(questions, score=sheet.raw_score, max_score=sheet.max_score),
        percentage=round(percentage, 2) if percentage is not None and isfinite(percentage) else None,
        subjects=[
            SubjectBreakdown(
                subject_id=subject_id, subject_name=name,
                **_breakdown(
                    subset, score=round(sum(q.marks for q in subset), 2),
                    max_score=round(len(subset) * exam.correct_marks, 2),
                ).model_dump(),
            )
            for (subject_id, name), subset in subjects.items()
        ],
        questions=questions,
        mapped_questions=sum(bool(q.concepts) for q in questions),
        topics=topic_rows,
        revision_priorities=priorities,
    )
