import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..academic import lock_for_change
from ..database import get_db
from ..permissions import require_resource_permission
from ..models import AppUser, ExamSubjectMap, OmrLayout, Subject
from ..syllabus_models import SyllabusNode
from ..teacher_models import Teacher
from ..schemas import SubjectIn, SubjectOut

router = APIRouter(prefix="/api/subjects", tags=["subjects"], dependencies=[Depends(require_resource_permission)])

ASSOCIATED_MESSAGE = "Subject Associated with Exam. Cannot be Deleted"


@router.get("", response_model=list[SubjectOut])
def list_subjects(db: Session = Depends(get_db)):
    return db.query(Subject).order_by(Subject.name).all()


def subject_fields(payload: SubjectIn) -> tuple[str, str]:
    name, code = payload.name.strip(), payload.code.strip()
    if not name or len(name) > 80:
        raise HTTPException(400, "Enter a subject name of 1 to 80 characters.")
    if len(code) > 20:
        raise HTTPException(400, "Subject codes can contain at most 20 characters.")
    return name, code


def check_subject_name(db: Session, name: str, *, exclude_id: int | None = None) -> None:
    if any(saved.casefold() == name.casefold() and subject_id != exclude_id
           for subject_id, saved in db.query(Subject.id, Subject.name)):
        raise HTTPException(400, "Subject already exists")


@router.post("", response_model=SubjectOut)
def create_subject(payload: SubjectIn, db: Session = Depends(get_db)):
    name, code = subject_fields(payload)
    lock_for_change(db)
    check_subject_name(db, name)
    subject = Subject(name=name, code=code)
    db.add(subject)
    db.commit()
    db.refresh(subject)
    return subject


@router.put("/{subject_id}", response_model=SubjectOut)
def update_subject(subject_id: int, payload: SubjectIn, db: Session = Depends(get_db)):
    name, code = subject_fields(payload)
    lock_for_change(db)
    subject = db.get(Subject, subject_id)
    if not subject:
        raise HTTPException(404, "Subject not found")
    if name != subject.name:
        check_subject_name(db, name, exclude_id=subject.id)
    if (name, code) != (subject.name, subject.code):
        # Exam, syllabus and teacher links use the stable ID. Legacy layout
        # defaults use the subject name, so keep those references in sync.
        for layout in db.query(OmrLayout).yield_per(50):
            try:
                config = json.loads(layout.config_json)
            except json.JSONDecodeError:
                continue
            maps = config.get("default_maps") if isinstance(config, dict) else None
            if not isinstance(maps, list):
                continue
            changed = False
            for entry in maps:
                if isinstance(entry, dict) and entry.get("subject") == subject.name:
                    entry.update(subject=name, code=code)
                    changed = True
            if changed:
                layout.config_json = json.dumps(config, ensure_ascii=False)
        subject.name = name
        subject.code = code
        db.commit()
        db.refresh(subject)
    return subject


@router.delete("/{subject_id}")
def delete_subject(subject_id: int, db: Session = Depends(get_db)):
    lock_for_change(db)
    subject = db.get(Subject, subject_id)
    if not subject:
        raise HTTPException(404, "Subject not found")
    attached = db.query(ExamSubjectMap).filter(ExamSubjectMap.subject_id == subject_id).first()
    if attached:
        raise HTTPException(409, ASSOCIATED_MESSAGE)
    if db.query(SyllabusNode).filter_by(subject_id=subject_id).first():
        raise HTTPException(409, "This subject is used by a syllabus and cannot be deleted. Archive its syllabus entries instead.")
    if db.query(AppUser).filter_by(teacher_subject_id=subject_id).first():
        raise HTTPException(409, "Reassign the teacher accounts using this subject before deleting it.")
    if db.query(Teacher.id).filter_by(subject_id=subject_id).first():
        raise HTTPException(409,'Reassign the teacher profiles using this subject before deleting it.')
    db.delete(subject)
    db.commit()
    return {"ok": True}
