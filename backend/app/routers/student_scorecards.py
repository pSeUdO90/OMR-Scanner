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
from ..marking import question_award, rules_for
from ..models import AppUser, Exam, ExamSheet, OmrLayout, SheetQuestionResult, Student, Subject
from ..permissions import user_can
from ..profile_models import CohortSnapshot
from ..exam_diagnostics import chapter_topic_label
from ..scoring import grace_questions
from ..security import get_current_user
from ..syllabus_models import ExamSyllabus, QuestionConcept, QuestionMapping
from ..syllabus_service import catalog, mapping_rows

router = APIRouter(prefix="/api/exams", tags=["student-scorecards"])

AnswerOutcome = Literal["right", "wrong", "blank", "invalid", "partial"]
QuestionOutcome = Literal["right", "wrong", "blank", "invalid", "partial", "grace"]
OUTCOMES: dict[str, AnswerOutcome] = {"R": "right", "W": "wrong", "L": "blank", "I": "invalid", "P": "partial"}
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
    partial: int = 0
    total: int
    valid_accuracy: float | None


class ScoreBreakdown(Evidence):
    # Total includes grace; the answer buckets and valid accuracy do not.
    grace: int
    score: float
    max_score: float


class SubjectBreakdown(ScoreBreakdown):
    subject_id: int | None
    subject_name: str


class Concept(BaseModel):
    id: int
    path: str
    subject_name: str = ""
    chapter_topic: str = ""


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
    partial_questions: list[int] | None = None
    direct_questions: int


class TopicOutcomeRow(Concept):
    questions: list[int]
    count: int


class StrengthTopic(Concept):
    questions: list[int]
    count: int
    accuracy: float


class DifficultyFlag(BaseModel):
    question_no: int
    difficulty: Literal["easy", "hard"]
    flag: Literal["easy_wrong", "hard_left"]
    subject_name: str = ""
    concepts: list[str] = []


class CarryoverTopic(Concept):
    questions: list[int]
    prior_exams: list[str]
    prior_count: int


class PeerTopicCompare(BaseModel):
    peers: int
    peer_right: int
    peer_wrong: int
    peer_left: int
    students_right: int
    students_wrong: int
    students_left: int


class SkipWrongTopic(Concept):
    skip_questions: list[int] = []
    wrong_questions: list[int] = []
    skip_count: int = 0
    wrong_count: int = 0
    peers: PeerTopicCompare


class SkipWrongComparison(BaseModel):
    common: list[SkipWrongTopic]
    skip_only: list[SkipWrongTopic]
    wrong_only: list[SkipWrongTopic]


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
    topics_left: list[TopicOutcomeRow]
    topics_wrong: list[TopicOutcomeRow]
    topics_strength: list[StrengthTopic]
    difficulty_flags: list[DifficultyFlag]
    topics_carryover: list[CarryoverTopic]
    skip_wrong_comparison: SkipWrongComparison
    revision_priorities: list[RevisionPriority]


def _counts(questions: list[Question], *, advanced: bool) -> dict:
    counts = dict.fromkeys(OUTCOMES.values(), 0)
    for q in questions:
        if q.outcome != "grace":
            counts[q.outcome] += 1
    valid = counts["right"] + counts["wrong"] + counts["partial"]
    if not advanced:
        counts.pop("partial")
    return {
        **counts,
        "total": len(questions),
        "valid_accuracy": round(100 * counts["right"] / valid, 2) if valid else None,
    }


def _breakdown(questions: list[Question], *, score: float, max_score: float, advanced: bool) -> ScoreBreakdown:
    return ScoreBreakdown(
        **_counts(questions, advanced=advanced),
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
    by_id = {node["id"]: node for node in nodes}
    concepts = {}
    for node in nodes:
        names = [by_id[ancestor]["name"] for ancestor in node["ancestors"] if ancestor in by_id] + [node["name"]]
        concepts[node["id"]] = Concept(
            id=node["id"],
            path=node["path"],
            subject_name=node["subject_name"],
            chapter_topic=chapter_topic_label(names),
        )
    active = {node["id"] for node in nodes if not node["effective_archived"]}
    return links_by_question, concepts, active


def _revision_key(priority: RevisionPriority) -> tuple:
    return (-len(priority.wrong_questions), -len(priority.blank_questions),
            -len(priority.partial_questions or []), priority.chapter_topic.casefold(), priority.id)


def _outcome_row(concept: Concept, questions: list[int]) -> TopicOutcomeRow:
    return TopicOutcomeRow(
        id=concept.id,
        path=concept.path,
        subject_name=concept.subject_name,
        chapter_topic=concept.chapter_topic,
        questions=questions,
        count=len(questions),
    )


def _topic_report(
    questions: list[Question], active: set[int], *, advanced: bool,
) -> tuple[
    list[TopicEvidence], list[TopicOutcomeRow], list[TopicOutcomeRow],
    list[StrengthTopic], list[RevisionPriority],
]:
    direct = defaultdict(list)
    linked = defaultdict(list)
    included = {}
    for q in questions:
        if q.outcome == "grace":
            continue
        for concept in q.concepts:
            included[concept.id] = concept
            (linked if q.evidence_type == "linked" else direct)[concept.id].append(q)

    evidence, left_rows, wrong_rows, strengths, priorities = [], [], [], [], []
    for concept in sorted(included.values(), key=lambda c: (c.chapter_topic.casefold(), c.id)):
        own = direct[concept.id]
        counts = _counts(own, advanced=advanced)
        evidence.append(TopicEvidence(
            id=concept.id,
            path=concept.path,
            subject_name=concept.subject_name,
            chapter_topic=concept.chapter_topic,
            direct=Evidence(**counts),
            linked=Evidence(**_counts(linked[concept.id], advanced=advanced)),
        ))
        wrong = [q.question_no for q in own if q.outcome == "wrong"]
        blank = [q.question_no for q in own if q.outcome == "blank"]
        partial = [q.question_no for q in own if q.outcome == "partial"]
        right = [q.question_no for q in own if q.outcome == "right"]
        if concept.id in active and blank:
            left_rows.append(_outcome_row(concept, blank))
        if concept.id in active and wrong:
            wrong_rows.append(_outcome_row(concept, wrong))
        if (
            concept.id in active
            and counts["valid_accuracy"] is not None
            and counts["valid_accuracy"] >= 80
            and counts["right"] >= 2
        ):
            strengths.append(StrengthTopic(
                id=concept.id,
                path=concept.path,
                subject_name=concept.subject_name,
                chapter_topic=concept.chapter_topic,
                questions=right,
                count=len(right),
                accuracy=counts["valid_accuracy"],
            ))
        # A shared or invalid answer never singles out a concept for revision.
        if concept.id in active and (wrong or blank or partial):
            priorities.append(RevisionPriority(
                id=concept.id,
                path=concept.path,
                subject_name=concept.subject_name,
                chapter_topic=concept.chapter_topic,
                wrong_questions=wrong,
                blank_questions=blank,
                direct_questions=len(own),
                **({"partial_questions": partial} if advanced else {}),
            ))
    left_rows.sort(key=lambda row: (-row.count, -len(row.questions), row.chapter_topic.casefold()))
    wrong_rows.sort(key=lambda row: (-row.count, -len(row.questions), row.chapter_topic.casefold()))
    strengths.sort(key=lambda row: (-row.accuracy, -row.count, row.chapter_topic.casefold()))
    return evidence, left_rows, wrong_rows, strengths[:8], sorted(priorities, key=_revision_key)[:5]


def _difficulty_flags(
    questions: list[Question], difficulty_by_q: dict[int, str],
) -> list[DifficultyFlag]:
    flags = []
    for q in questions:
        if q.outcome == "grace" or q.evidence_type == "linked":
            continue
        difficulty = difficulty_by_q.get(q.question_no, "unspecified")
        if difficulty == "easy" and q.outcome == "wrong":
            flags.append(DifficultyFlag(
                question_no=q.question_no, difficulty="easy", flag="easy_wrong",
                subject_name=q.subject_name,
                concepts=[concept.chapter_topic or concept.path for concept in q.concepts],
            ))
        elif difficulty == "hard" and q.outcome == "blank":
            flags.append(DifficultyFlag(
                question_no=q.question_no, difficulty="hard", flag="hard_left",
                subject_name=q.subject_name,
                concepts=[concept.chapter_topic or concept.path for concept in q.concepts],
            ))
    return sorted(flags, key=lambda row: (row.flag, row.question_no))


def _peer_topic_compare(
    db: Session,
    *,
    exam_id: int,
    sheet_id: int,
    questions: list[int],
) -> PeerTopicCompare:
    if not questions:
        return PeerTopicCompare(
            peers=0, peer_right=0, peer_wrong=0, peer_left=0,
            students_right=0, students_wrong=0, students_left=0,
        )
    rows = db.execute(
        select(ExamSheet.id, SheetQuestionResult.question_no, SheetQuestionResult.rwl)
        .join(SheetQuestionResult, SheetQuestionResult.sheet_id == ExamSheet.id)
        .where(
            ExamSheet.exam_id == exam_id,
            ExamSheet.status == "evaluated",
            ExamSheet.student_id.is_not(None),
            ExamSheet.id != sheet_id,
            SheetQuestionResult.question_no.in_(questions),
            SheetQuestionResult.rwl.in_(("R", "W", "L")),
        )
    ).all()
    by_sheet: dict[int, dict[str, int]] = defaultdict(lambda: {"R": 0, "W": 0, "L": 0})
    totals = {"R": 0, "W": 0, "L": 0}
    for peer_sheet, _question_no, rwl in rows:
        by_sheet[peer_sheet][rwl] += 1
        totals[rwl] += 1
    students_right = students_wrong = students_left = 0
    for counts in by_sheet.values():
        if counts["R"] >= counts["W"] and counts["R"] >= counts["L"] and counts["R"]:
            students_right += 1
        elif counts["W"] >= counts["L"] and counts["W"]:
            students_wrong += 1
        elif counts["L"]:
            students_left += 1
    return PeerTopicCompare(
        peers=len(by_sheet),
        peer_right=totals["R"],
        peer_wrong=totals["W"],
        peer_left=totals["L"],
        students_right=students_right,
        students_wrong=students_wrong,
        students_left=students_left,
    )


def _skip_wrong_comparison(
    db: Session,
    *,
    exam_id: int,
    sheet_id: int,
    left_rows: list[TopicOutcomeRow],
    wrong_rows: list[TopicOutcomeRow],
) -> SkipWrongComparison:
    left_by_id = {row.id: row for row in left_rows}
    wrong_by_id = {row.id: row for row in wrong_rows}
    common_ids = sorted(set(left_by_id) & set(wrong_by_id), key=lambda cid: (
        -(left_by_id[cid].count + wrong_by_id[cid].count),
        left_by_id[cid].chapter_topic.casefold(),
        cid,
    ))
    skip_only_ids = sorted(set(left_by_id) - set(wrong_by_id), key=lambda cid: (
        -left_by_id[cid].count, left_by_id[cid].chapter_topic.casefold(), cid,
    ))
    wrong_only_ids = sorted(set(wrong_by_id) - set(left_by_id), key=lambda cid: (
        -wrong_by_id[cid].count, wrong_by_id[cid].chapter_topic.casefold(), cid,
    ))

    def row_for(concept_id: int) -> SkipWrongTopic:
        left = left_by_id.get(concept_id)
        wrong = wrong_by_id.get(concept_id)
        base = left or wrong
        assert base is not None
        skip_questions = list(left.questions) if left else []
        wrong_questions = list(wrong.questions) if wrong else []
        flagged = sorted(set(skip_questions) | set(wrong_questions))
        return SkipWrongTopic(
            id=base.id,
            path=base.path,
            subject_name=base.subject_name,
            chapter_topic=base.chapter_topic,
            skip_questions=skip_questions,
            wrong_questions=wrong_questions,
            skip_count=len(skip_questions),
            wrong_count=len(wrong_questions),
            peers=_peer_topic_compare(db, exam_id=exam_id, sheet_id=sheet_id, questions=flagged),
        )

    return SkipWrongComparison(
        common=[row_for(cid) for cid in common_ids],
        skip_only=[row_for(cid) for cid in skip_only_ids],
        wrong_only=[row_for(cid) for cid in wrong_only_ids],
    )


def _carryover_topics(
    db: Session,
    *,
    student_id: int,
    exam_id: int,
    wrong_rows: list[TopicOutcomeRow],
) -> list[CarryoverTopic]:
    if not wrong_rows:
        return []
    concept_ids = {row.id for row in wrong_rows}
    prior = db.execute(
        select(
            QuestionConcept.node_id,
            Exam.name,
            SheetQuestionResult.question_no,
        )
        .join(ExamSheet, ExamSheet.id == SheetQuestionResult.sheet_id)
        .join(Exam, Exam.id == ExamSheet.exam_id)
        .join(QuestionMapping, (QuestionMapping.exam_id == Exam.id)
              & (QuestionMapping.question_no == SheetQuestionResult.question_no))
        .join(QuestionConcept, QuestionConcept.mapping_id == QuestionMapping.id)
        .where(
            ExamSheet.student_id == student_id,
            ExamSheet.status == "evaluated",
            Exam.status == "published",
            Exam.id != exam_id,
            SheetQuestionResult.rwl == "W",
            QuestionConcept.node_id.in_(concept_ids),
        )
    ).all()
    by_concept: dict[int, dict] = defaultdict(lambda: {"exams": set(), "count": 0})
    for node_id, exam_name, _question_no in prior:
        by_concept[node_id]["exams"].add(exam_name)
        by_concept[node_id]["count"] += 1
    rows = []
    for topic in wrong_rows:
        prior_info = by_concept.get(topic.id)
        if not prior_info:
            continue
        rows.append(CarryoverTopic(
            id=topic.id,
            path=topic.path,
            subject_name=topic.subject_name,
            chapter_topic=topic.chapter_topic,
            questions=topic.questions,
            prior_exams=sorted(prior_info["exams"]),
            prior_count=prior_info["count"],
        ))
    return sorted(rows, key=lambda row: (-row.prior_count, -len(row.questions), row.chapter_topic.casefold()))


def load_student_scorecard(db: Session, exam_id: int, sheet_id: int) -> StudentScorecard:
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
        rules = rules_for(exam)
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(409, unavailable) from exc
    advanced = bool(rules)
    if any(row.rwl not in OUTCOMES or (row.rwl == "P" and not advanced) for row, _ in answer_rows):
        raise HTTPException(409, unavailable)

    links_by_question, concepts, active = _concepts_for_exam(db, exam_id)
    difficulty_by_q = {
        row.question_no: row.difficulty
        for row in mapping_rows(db, exam_id)
        if row.difficulty in ("easy", "medium", "hard")
    }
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
        is_grace = row.question_no in grace
        outcome = "grace" if is_grace else OUTCOMES[row.rwl]
        if advanced:
            try:
                status, award = question_award(rules[row.question_no], row.marked or "", row.correct or "", grace=is_grace)
            except (ValueError, TypeError, KeyError) as exc:
                raise HTTPException(409, unavailable) from exc
            if status != row.rwl:
                raise HTTPException(409, unavailable)
        else:
            award = marks[outcome]
        subject_name = subject_name or ("Unassigned" if row.subject_id is None else "Unknown subject")
        node_ids = links_by_question.get(row.question_no, []) if outcome != "grace" else []
        mapped = [concepts[node_id] for node_id in node_ids if node_id in concepts]
        question = Question(
            question_no=row.question_no,
            subject_name=subject_name,
            marked=row.marked or None,
            correct=row.correct if row.correct and row.correct != "GG" else None,
            outcome=outcome,
            marks=award,
            concepts=mapped,
            evidence_type=("linked" if len(node_ids) > 1 else "direct") if mapped else None,
        )
        questions.append(question)
        subjects.setdefault((row.subject_id, subject_name), []).append(question)

    topic_rows, topics_left, topics_wrong, topics_strength, priorities = _topic_report(
        questions, active, advanced=advanced,
    )
    difficulty_flags = _difficulty_flags(questions, difficulty_by_q)
    topics_carryover = _carryover_topics(
        db, student_id=student.id, exam_id=exam.id, wrong_rows=topics_wrong,
    )
    skip_wrong_comparison = _skip_wrong_comparison(
        db, exam_id=exam.id, sheet_id=sheet.id,
        left_rows=topics_left, wrong_rows=topics_wrong,
    )
    enrolment = snapshot or student
    percentage = sheet.raw_score / sheet.max_score * 100 if sheet.max_score else None
    return StudentScorecard(
        exam=ExamIdentity(id=exam.id, name=exam.name, exam_date=exam.exam_date, exam_type=exam.exam_type),
        student=StudentIdentity(
            name=student.name, roll_no=student.roll_no, class_name=enrolment.class_name,
            section=enrolment.section, session=enrolment.session,
        ),
        sheet_id=sheet.id,
        overall=_breakdown(questions, score=sheet.raw_score, max_score=sheet.max_score, advanced=advanced),
        percentage=round(percentage, 2) if percentage is not None and isfinite(percentage) else None,
        subjects=[
            SubjectBreakdown(
                subject_id=subject_id, subject_name=name,
                **_breakdown(
                    subset, score=round(sum(q.marks for q in subset), 2),
                    max_score=round(sum(rules[q.question_no].correct_marks for q in subset) if advanced
                                    else len(subset) * exam.correct_marks, 2),
                    advanced=advanced,
                ).model_dump(exclude_unset=True),
            )
            for (subject_id, name), subset in subjects.items()
        ],
        questions=questions,
        mapped_questions=sum(bool(q.concepts) for q in questions),
        topics=topic_rows,
        topics_left=topics_left,
        topics_wrong=topics_wrong,
        topics_strength=topics_strength,
        difficulty_flags=difficulty_flags,
        topics_carryover=topics_carryover,
        skip_wrong_comparison=skip_wrong_comparison,
        revision_priorities=priorities,
    )


@router.get("/{exam_id}/scorecards/{sheet_id}", response_model=StudentScorecard, response_model_exclude_unset=True)
def get_student_scorecard(
    exam_id: RecordId,
    sheet_id: RecordId,
    response: Response,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
) -> StudentScorecard:
    if not user_can(user, "reports", "view", db):
        raise HTTPException(403, "You do not have permission to view reports")
    response.headers["Cache-Control"] = "private, no-store"
    return load_student_scorecard(db, exam_id, sheet_id)
