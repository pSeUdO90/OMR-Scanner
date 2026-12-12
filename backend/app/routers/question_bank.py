from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StringConstraints, model_validator
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, aliased

from ..academic import lock_for_change
from ..database import get_db
from ..models import AppUser, Subject
from ..permissions import user_can
from ..question_bank_models import BankQuestion
from ..security import get_current_user
from ..syllabus_models import Curriculum, SyllabusNode
from ..syllabus_service import norm

Difficulty = Literal["easy", "medium", "hard"]
QuestionStatus = Literal["active", "archived", "all"]
OptionText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
SQLITE_MAX_ID = 2**63 - 1
QuestionId = Annotated[int, Path(gt=0, le=SQLITE_MAX_ID)]
FilterId = Annotated[int | None, Query(gt=0, le=SQLITE_MAX_ID)]


def require_bank_permission(
    request: Request,
    user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    action = "view" if request.method in ("GET", "HEAD") else "edit"
    if user.role == "teacher" and action == "view":
        teacher_subject(db, user)
        return
    if not user_can(user, "exams", action, db):
        raise HTTPException(403, f"You do not have permission to {action} the question bank")


def teacher_subject(db: Session, user: AppUser) -> Subject:
    if user.role != "teacher" or not user.is_active or user.must_change_password:
        raise HTTPException(403, "Use an active teacher account to tag questions.")
    subject = db.get(Subject, user.teacher_subject_id) if user.teacher_subject_id is not None else None
    if subject is None:
        raise HTTPException(403, "Ask an administrator to assign your teaching subject.")
    return subject


router = APIRouter(
    prefix="/api/question-bank",
    tags=["question bank"],
    dependencies=[Depends(require_bank_permission)],
)


class QuestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    node_id: StrictInt = Field(gt=0, le=SQLITE_MAX_ID)
    prompt: str = Field(min_length=1, max_length=8000)
    options: list[OptionText] = Field(min_length=2, max_length=6)
    correct_option: StrictInt = Field(ge=0, le=5)
    explanation: str | None = Field(default=None, max_length=8000)
    difficulty: Difficulty | None = None

    @model_validator(mode="after")
    def validate_choice(self):
        if self.correct_option >= len(self.options):
            raise ValueError("Choose a correct answer from the supplied options.")
        if len({norm(option) for option in self.options}) != len(self.options):
            raise ValueError("Each answer option must be distinct.")
        return self


class ArchiveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    archived: StrictBool


class TaxonomyPart(BaseModel):
    id: int
    name: str


class FilingPath(BaseModel):
    curriculum: TaxonomyPart
    class_name: str
    version: str
    subject: TaxonomyPart
    chapter: TaxonomyPart
    topic: TaxonomyPart | None
    subtopic: TaxonomyPart | None
    archived: bool


class QuestionOut(QuestionIn):
    id: int
    taxonomy: FilingPath
    archived: bool
    created_at: datetime
    updated_at: datetime


class QuestionPage(BaseModel):
    items: list[QuestionOut]
    total: int


parent = aliased(SyllabusNode, name="bank_parent")
grandparent = aliased(SyllabusNode, name="bank_grandparent")
chapter_node_id = case(
    (SyllabusNode.level == "chapter", SyllabusNode.id),
    (SyllabusNode.level == "topic", parent.id),
    else_=grandparent.id,
)
topic_node_id = case(
    (SyllabusNode.level == "topic", SyllabusNode.id),
    (SyllabusNode.level == "subtopic", parent.id),
)


def question_query():
    return (
        select(BankQuestion, SyllabusNode, parent, grandparent, Curriculum, Subject)
        .join(SyllabusNode, BankQuestion.node_id == SyllabusNode.id)
        .outerjoin(parent, SyllabusNode.parent_id == parent.id)
        .outerjoin(grandparent, parent.parent_id == grandparent.id)
        .join(Curriculum, Curriculum.id == SyllabusNode.curriculum_id)
        .join(Subject, Subject.id == SyllabusNode.subject_id)
    )


def question_out(result) -> QuestionOut:
    row, node, parent_node, grandparent_node, curriculum, subject = result
    levels = {part.level: TaxonomyPart(id=part.id, name=part.name)
              for part in (node, parent_node, grandparent_node) if part is not None}
    return QuestionOut(
        id=row.id,
        node_id=row.node_id,
        prompt=row.prompt,
        options=row.options,
        correct_option=row.correct_option,
        difficulty=row.difficulty,
        explanation=row.explanation,
        archived=row.archived,
        created_at=row.created_at.replace(tzinfo=timezone.utc),
        updated_at=row.updated_at.replace(tzinfo=timezone.utc),
        taxonomy=FilingPath(
            curriculum=TaxonomyPart(id=curriculum.id, name=curriculum.name),
            class_name=curriculum.class_name,
            version=curriculum.version,
            subject=TaxonomyPart(id=subject.id, name=subject.name),
            chapter=levels["chapter"],
            topic=levels.get("topic"),
            subtopic=levels.get("subtopic"),
            archived=curriculum.archived or any(
                part.archived for part in (node, parent_node, grandparent_node) if part is not None
            ),
        ),
    )


def validate_filing(db: Session, node_id: int) -> None:
    node = db.get(SyllabusNode, node_id)
    if node is None:
        raise HTTPException(400, "Choose an existing syllabus concept.")
    curriculum = db.get(Curriculum, node.curriculum_id)
    if curriculum is None or db.get(Subject, node.subject_id) is None:
        raise HTTPException(409, "This syllabus path requires repair.")

    expected_levels = ("subtopic", "topic", "chapter")
    if node.level not in expected_levels:
        raise HTTPException(409, "This syllabus path requires repair.")
    archived = curriculum.archived
    current = node
    for level in expected_levels[expected_levels.index(node.level):]:
        if (current is None or current.level != level or current.subject_id != node.subject_id
                or current.curriculum_id != node.curriculum_id):
            raise HTTPException(409, "This syllabus path requires repair.")
        archived = archived or current.archived
        current = db.get(SyllabusNode, current.parent_id) if current.parent_id is not None else None
    if current is not None:
        raise HTTPException(409, "This syllabus path requires repair.")
    if archived:
        raise HTTPException(409, "Choose an active syllabus path. This concept or one of its parents is archived.")
    has_children = db.scalar(select(SyllabusNode.id).where(
        SyllabusNode.parent_id == node_id, SyllabusNode.archived.is_(False)
    ).limit(1))
    if has_children is not None:
        raise HTTPException(400, "Choose a more specific concept under this chapter or topic.")


def save_question(db: Session, row: BankQuestion, payload: QuestionIn) -> QuestionOut:
    if row.node_id != payload.node_id:
        validate_filing(db, payload.node_id)
    # Keep an existing filing intact when the syllabus is archived or gains children.
    for key, value in payload.model_dump().items():
        setattr(row, key, value)
    row.explanation = row.explanation or None
    row.search_text = norm("\n".join([row.prompt, *row.options, row.explanation or ""]))
    db.add(row)
    db.flush()
    result = question_detail(db, row.id)
    db.commit()
    return result


@router.get("", response_model=QuestionPage)
def list_questions(
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
    curriculum_id: FilterId = None,
    subject_id: FilterId = None,
    chapter_id: FilterId = None,
    topic_id: FilterId = None,
    subtopic_id: FilterId = None,
    difficulty: Difficulty | Literal["unspecified"] | None = None,
    status: QuestionStatus = "active",
    q: Annotated[str, Query(max_length=200)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=SQLITE_MAX_ID)] = 0,
):
    query = question_query()
    if user.role == "teacher":
        query = query.where(SyllabusNode.subject_id == teacher_subject(db, user).id)
    for column, value in (
        (SyllabusNode.curriculum_id, curriculum_id),
        (SyllabusNode.subject_id, subject_id),
        (chapter_node_id, chapter_id),
        (topic_node_id, topic_id),
    ):
        if value is not None:
            query = query.where(column == value)
    if subtopic_id is not None:
        query = query.where(SyllabusNode.level == "subtopic", SyllabusNode.id == subtopic_id)
    if difficulty is not None:
        query = query.where(BankQuestion.difficulty == (None if difficulty == "unspecified" else difficulty))
    if status != "all":
        query = query.where(BankQuestion.archived.is_(status == "archived"))
    for term in norm(q).split():
        query = query.where(BankQuestion.search_text.contains(term, autoescape=True))
    total = db.scalar(select(func.count()).select_from(query.with_only_columns(BankQuestion.id).subquery()))
    items = db.execute(query.order_by(BankQuestion.id.desc()).offset(offset).limit(limit))
    return QuestionPage(total=total, items=[question_out(item) for item in items])


def question_detail(db: Session, question_id: int, subject_id: int | None = None) -> QuestionOut:
    query = question_query().where(BankQuestion.id == question_id)
    if subject_id is not None:
        query = query.where(SyllabusNode.subject_id == subject_id)
    result = db.execute(query).one_or_none()
    if result is None:
        raise HTTPException(404, "Question not found")
    return question_out(result)


@router.get("/{question_id}", response_model=QuestionOut)
def get_question(question_id: QuestionId, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    return question_detail(db, question_id, teacher_subject(db, user).id if user.role == "teacher" else None)


@router.post("", response_model=QuestionOut, status_code=201)
def create_question(payload: QuestionIn, db: Session = Depends(get_db)):
    lock_for_change(db)
    return save_question(db, BankQuestion(), payload)


def existing_question(db: Session, question_id: int) -> BankQuestion:
    row = db.get(BankQuestion, question_id)
    if row is None:
        raise HTTPException(404, "Question not found")
    return row


@router.put("/{question_id}", response_model=QuestionOut)
def update_question(question_id: QuestionId, payload: QuestionIn, db: Session = Depends(get_db)):
    lock_for_change(db)
    return save_question(db, existing_question(db, question_id), payload)


@router.put("/{question_id}/archive", response_model=QuestionOut)
def set_archive(question_id: QuestionId, payload: ArchiveIn, db: Session = Depends(get_db)):
    lock_for_change(db)
    row = existing_question(db, question_id)
    row.archived = payload.archived
    db.flush()
    result = question_detail(db, question_id)
    db.commit()
    return result
