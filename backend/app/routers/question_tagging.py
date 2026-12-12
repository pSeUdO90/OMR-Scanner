"""Subject-scoped question tagging and review of proposed syllabus concepts."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..academic import lock_for_change
from ..database import get_db
from ..models import AppUser, Subject
from ..question_bank_models import BankQuestion, QuestionTagRequest, utc_now
from ..security import get_current_user, require_admin
from ..syllabus_models import Curriculum, SyllabusNode
from ..syllabus_service import catalog, clean_name, norm
from .question_bank import (
    SQLITE_MAX_ID, QuestionId, QuestionOut, existing_question, question_detail, teacher_subject, validate_filing,
)

router = APIRouter(prefix="/api/question-tagging", tags=["question tagging"])
Id = Annotated[int, Field(strict=True, gt=0, le=SQLITE_MAX_ID)]
Level = Literal["chapter", "topic", "subtopic"]
RequestStatus = Literal["pending", "approved", "rejected"]


class TagIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_node_id: Id
    node_id: Id


class SuggestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    expected_node_id: Id
    level: Level
    parent_id: Id | None = None
    name: str = Field(min_length=1, max_length=160)


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=1000)


def _curricula(db: Session, subject_id: int):
    return select(Curriculum).where(
        select(SyllabusNode.id).where(
            SyllabusNode.curriculum_id == Curriculum.id, SyllabusNode.subject_id == subject_id
        ).exists()
    )


@router.get("/catalog")
def teacher_catalog(db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    subject = teacher_subject(db, user)
    curricula = db.scalars(_curricula(db, subject.id).order_by(Curriculum.name, Curriculum.version))
    return {
        "subjects": [{"id": subject.id, "name": subject.name}],
        "curricula": [
            {key: getattr(c, key) for key in ("id", "name", "class_name", "version", "description", "archived")}
            for c in curricula
        ],
    }


@router.get("/catalog/{curriculum_id}")
def teacher_nodes(curriculum_id: QuestionId, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    subject_id = teacher_subject(db, user).id
    if db.scalar(_curricula(db, subject_id).where(Curriculum.id == curriculum_id)) is None:
        raise HTTPException(404, "Syllabus not found for your teaching subject.")
    return catalog(db, curriculum_id, subject_id=subject_id)


def _question_for_tagging(db: Session, question_id: int, expected: int, subject_id: int):
    record = db.execute(select(BankQuestion, SyllabusNode).join(SyllabusNode).where(
        BankQuestion.id == question_id, SyllabusNode.subject_id == subject_id
    )).one_or_none()
    if record is None:
        raise HTTPException(404, "Question not found for the assigned subject.")
    row, node = record
    if row.archived:
        raise HTTPException(409, "Archived questions cannot be tagged.")
    if row.node_id != expected:
        raise HTTPException(409, "The question's tag changed. Reload the Question Bank before trying again.")
    return row, node


def _lock_teacher(db: Session, user: AppUser) -> Subject:
    lock_for_change(db)
    current = db.get(AppUser, user.id, populate_existing=True)
    if current is None:
        raise HTTPException(403, "This account no longer exists.")
    return teacher_subject(db, current)


@router.put("/questions/{question_id}", response_model=QuestionOut)
def tag_question(question_id: QuestionId, payload: TagIn,
                 db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    subject_id = _lock_teacher(db, user).id
    row, old_node = _question_for_tagging(db, question_id, payload.expected_node_id, subject_id)
    node = db.get(SyllabusNode, payload.node_id)
    if node is None or node.subject_id != subject_id or node.curriculum_id != old_node.curriculum_id:
        raise HTTPException(400, "Choose a concept in the question's syllabus and your teaching subject.")
    validate_filing(db, node.id)
    row.node_id = node.id
    db.flush()
    result = question_detail(db, question_id, subject_id)
    db.commit()
    return result


def _proposed_path(db: Session, old_node: SyllabusNode, level: Level, parent_id: int | None):
    curriculum = db.get(Curriculum, old_node.curriculum_id)
    if curriculum is None or curriculum.archived:
        raise HTTPException(409, "Choose an active syllabus before tagging this question.")
    if level == "chapter":
        if parent_id is not None:
            raise HTTPException(400, "A new chapter cannot have a parent.")
        return curriculum, db.get(Subject, old_node.subject_id).name
    expected_level = "chapter" if level == "topic" else "topic"
    parent = next((node for node in catalog(db, curriculum.id, subject_id=old_node.subject_id)
                   if node["id"] == parent_id), None)
    if not parent or parent["level"] != expected_level:
        raise HTTPException(400, f"Choose a {expected_level} in the question's syllabus and teaching subject.")
    if parent["effective_archived"]:
        raise HTTPException(409, "Choose an active parent concept.")
    return curriculum, parent["path"]


def _existing_concept(db: Session, node: SyllabusNode, parent_id: int | None, name: str):
    return db.scalar(select(SyllabusNode).filter_by(
        curriculum_id=node.curriculum_id, subject_id=node.subject_id, parent_key=parent_id or 0, name_key=norm(name)
    ))


def _request_out(row: QuestionTagRequest, prompt: str):
    return {
        "id": row.id, "question_id": row.question_id, "question_prompt": prompt,
        "name": row.name, "level": row.level, "path": row.path, "syllabus_label": row.syllabus_label,
        "submitted_by": row.submitted_by, "status": row.status,
        "review_note": row.review_note, "reviewed_by": row.reviewed_by, "approved_node_id": row.approved_node_id,
    }


@router.post("/questions/{question_id}/requests", status_code=201)
def suggest_tag(question_id: QuestionId, payload: SuggestionIn,
                db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    subject = _lock_teacher(db, user)
    question, node = _question_for_tagging(db, question_id, payload.expected_node_id, subject.id)
    name = clean_name(payload.name)
    curriculum, parent_path = _proposed_path(db, node, payload.level, payload.parent_id)
    if _existing_concept(db, node, payload.parent_id, name) is not None:
        raise HTTPException(409, "That concept already exists here. Select it from the syllabus or ask an admin to unarchive it.")
    if db.scalar(select(QuestionTagRequest.id).filter_by(
        question_id=question.id, original_node_id=node.id, status="pending"
    ).limit(1)) is not None:
        raise HTTPException(409, "This question already has a pending syllabus request for its current tag.")
    syllabus_label = " · ".join(filter(None, (curriculum.name, curriculum.class_name, curriculum.version)))
    row = QuestionTagRequest(
        question_id=question.id, original_node_id=node.id, curriculum_id=curriculum.id,
        subject_id=subject.id, parent_id=payload.parent_id, level=payload.level, name=name,
        path=f"{parent_path} > {name}", syllabus_label=syllabus_label,
        submitted_by_id=user.id, submitted_by=user.display_name or user.username,
    )
    db.add(row)
    db.flush()
    result = _request_out(row, question.prompt)
    db.commit()
    return result


@router.get("/requests")
def list_requests(
    status: RequestStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=SQLITE_MAX_ID)] = 0,
    db: Session = Depends(get_db), user: AppUser = Depends(get_current_user),
):
    filters = []
    if user.role != "admin":
        subject = teacher_subject(db, user)
        filters.extend((QuestionTagRequest.submitted_by_id == user.id, QuestionTagRequest.subject_id == subject.id))
    if status:
        filters.append(QuestionTagRequest.status == status)
    query = select(QuestionTagRequest, BankQuestion.prompt).join(BankQuestion).where(*filters)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.execute(query.order_by(QuestionTagRequest.id.desc()).offset(offset).limit(limit))
    return {"items": [_request_out(row, prompt) for row, prompt in rows], "total": total}


@router.put("/requests/{request_id}")
def review_request(request_id: QuestionId, payload: ReviewIn,
                   db: Session = Depends(get_db), user: AppUser = Depends(require_admin)):
    lock_for_change(db)
    row = db.get(QuestionTagRequest, request_id)
    if row is None:
        raise HTTPException(404, "Syllabus request not found.")
    if row.status != "pending":
        raise HTTPException(409, "This request has already been reviewed.")
    question = existing_question(db, row.question_id)
    if payload.decision == "approved":
        _, node = _question_for_tagging(db, row.question_id, row.original_node_id, row.subject_id)
        if node.curriculum_id != row.curriculum_id:
            raise HTTPException(409, "The question's syllabus changed after this request.")
        _proposed_path(db, node, row.level, row.parent_id)
        target = _existing_concept(db, node, row.parent_id, row.name)
        if target is None:
            total = db.scalar(select(func.count()).select_from(SyllabusNode).where(
                SyllabusNode.curriculum_id == node.curriculum_id
            ))
            if total >= 15000:
                raise HTTPException(409, "This syllabus already contains the maximum of 15,000 concepts.")
            target = SyllabusNode(curriculum_id=node.curriculum_id, subject_id=node.subject_id, parent_id=row.parent_id,
                                  parent_key=row.parent_id or 0, level=row.level, name=row.name, name_key=norm(row.name))
            db.add(target)
            try:
                db.flush()
            except IntegrityError as error:
                db.rollback()
                raise HTTPException(409, "The syllabus changed during approval. Refresh and retry.") from error
        validate_filing(db, target.id)
        question.node_id = row.approved_node_id = target.id
    row.status = payload.decision
    row.review_note = payload.note
    row.reviewed_by = user.display_name or user.username
    row.reviewed_at = utc_now()
    result = _request_out(row, question.prompt)
    db.commit()
    return result
