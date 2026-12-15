from typing import Annotated
from unicodedata import category

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from ..academic import AcademicClass, AcademicSection, key, lock_for_change
from ..database import get_db
from ..models import AppUser, Subject, UserSession
from ..permissions import user_can
from ..security import get_current_user, require_admin, hash_password
from ..teacher_models import Teacher, TeacherAssignment

router = APIRouter(prefix="/api/teachers", tags=["teachers"])

MAX_DATABASE_ID = (1 << 63) - 1
AcademicId = Annotated[int, Field(strict=True, gt=0, le=MAX_DATABASE_ID)]
TeacherId = Annotated[int, Path(gt=0, le=MAX_DATABASE_ID)]


class AssignmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    class_id: AcademicId
    section_id: AcademicId | None = None


class TeacherIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    staff_code: str | None = Field(default=None, max_length=40)
    subject_id: AcademicId | None = None
    phone: str = Field(min_length=7, max_length=40)
    email: str = Field(min_length=3, max_length=80)
    assignments: list[AssignmentIn] = Field(default_factory=list)

    @field_validator('email')
    @classmethod
    def email_format(cls, value):
        value=value.strip().lower()
        if not __import__('re').fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',value):
            raise ValueError('Enter a valid email address')
        return value

    @field_validator('phone')
    @classmethod
    def phone_format(cls, value):
        value=value.strip()
        if (not 7<=sum(c.isdigit() for c in value)<=15 or any(c not in '0123456789+() -. ' for c in value)):
            raise ValueError('Enter a phone number with 7–15 digits')
        return value

    @field_validator("name", "staff_code", mode="before")
    @classmethod
    def clean_labels(cls, value, info):
        if not isinstance(value, str):
            return value
        value = " ".join(value.split())
        if any(category(char) == "Cc" for char in value):
            raise ValueError("Text cannot contain control characters")
        return None if info.field_name == "staff_code" and not value else value


class TeacherStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: StrictBool


class AssignmentOut(BaseModel):
    class_id: int
    class_name: str
    section_id: int | None
    section_name: str | None


class TeacherOut(BaseModel):
    id: int
    name: str
    staff_code: str | None
    is_active: bool
    subject_id: int | None = None
    subject_name: str = ''
    phone: str = ''
    email: str = ''
    user_id: int | None = None
    username: str = ''
    login_active: bool = False
    must_change_password: bool = False
    assignments: list[AssignmentOut]


def require_teacher_view(
    user: AppUser = Depends(get_current_user), db: Session = Depends(get_db),
) -> None:
    if not user_can(user, "students", "view", db):
        raise HTTPException(403, "You do not have permission to view the teacher directory")


def require_teacher_edit(
    user: AppUser = Depends(get_current_user), db: Session = Depends(get_db),
) -> None:
    if not user_can(user, "settings", "edit", db):
        raise HTTPException(403, "You do not have permission to edit the teacher directory")


def _teachers():
    return select(Teacher).options(joinedload(Teacher.subject), joinedload(Teacher.login_user),
        selectinload(Teacher.assignments).options(
            joinedload(TeacherAssignment.academic_class),
            joinedload(TeacherAssignment.academic_section),
        )
    )


def _teacher(db: Session, teacher_id: int) -> Teacher:
    row = db.scalar(_teachers().where(Teacher.id == teacher_id))
    if row is None:
        raise HTTPException(404, "Teacher not found")
    return row


def _teacher_out(teacher: Teacher) -> TeacherOut:
    return TeacherOut(
        id=teacher.id,
        name=teacher.name,
        staff_code=teacher.staff_code,
        is_active=teacher.is_active,
        subject_id=teacher.subject_id,subject_name=teacher.subject.name if teacher.subject else '',
        phone=teacher.phone,email=teacher.email,user_id=teacher.user_id,
        username=teacher.login_user.username if teacher.login_user else '',
        login_active=bool(teacher.login_user and teacher.login_user.is_active),
        must_change_password=bool(teacher.login_user and teacher.login_user.must_change_password),
        assignments=[
            AssignmentOut(
                class_id=row.class_id,
                class_name=row.academic_class.name,
                section_id=row.section_id,
                section_name=row.academic_section.name if row.academic_section else None,
            )
            for row in teacher.assignments
        ],
    )


def _validate_assignments(db: Session, assignments: list[AssignmentIn]) -> list[tuple[int, int | None]]:
    scopes = [(assignment.class_id, assignment.section_id) for assignment in assignments]
    if len(scopes) != len(set(scopes)):
        raise HTTPException(400, "A class or section cannot be assigned twice")
    class_ids = {class_id for class_id, _ in scopes}
    if class_ids and set(db.scalars(select(AcademicClass.id).where(AcademicClass.id.in_(class_ids)))) != class_ids:
        raise HTTPException(400, "Select a registered class for every assignment")
    section_ids = {section_id for _, section_id in scopes if section_id is not None}
    if section_ids:
        section_classes = dict(db.execute(
            select(AcademicSection.id, AcademicSection.class_id).where(AcademicSection.id.in_(section_ids))
        ).tuples().all())
        if any(
            section_id is not None and section_classes.get(section_id) != class_id
            for class_id, section_id in scopes
        ):
            raise HTTPException(400, "Each assigned section must belong to its selected class")
    return scopes


def _save_teacher(db: Session, teacher: Teacher, payload: TeacherIn) -> TeacherOut:
    scopes = _validate_assignments(db, payload.assignments)
    code_key = key(payload.staff_code) or None
    if code_key:
        duplicates = select(Teacher.id).where(Teacher.staff_code_key == code_key)
        if teacher.id is not None:
            duplicates = duplicates.where(Teacher.id != teacher.id)
        if db.scalar(duplicates) is not None:
            raise HTTPException(409, "That staff code is already in use")

    if payload.subject_id is not None and not db.get(Subject,payload.subject_id):
        raise HTTPException(400,'Select an existing subject')
    if teacher.user_id:
        account=db.get(AppUser,teacher.user_id)
        if not payload.subject_id or account.role!='teacher':
            raise HTTPException(409,'Keep a teaching subject for the linked teacher login; manage other account roles in Users')
        if account.teacher_subject_id!=payload.subject_id:
            account.teacher_subject_id=payload.subject_id
            db.query(UserSession).filter_by(user_id=account.id).delete()
        if account.username!=payload.email:
            if db.scalar(select(AppUser.id).where(func.lower(AppUser.username)==payload.email,AppUser.id!=account.id)):
                raise HTTPException(409,'That email address is already used by another login')
            account.username=payload.email
            db.query(UserSession).filter_by(user_id=account.id).delete()
        account.display_name=payload.name
    teacher.subject_id=payload.subject_id;teacher.phone=payload.phone;teacher.email=payload.email
    teacher.name = payload.name
    teacher.staff_code = payload.staff_code
    teacher.staff_code_key = code_key
    existing = {(row.class_id, row.section_id): row for row in teacher.assignments}
    teacher.assignments = [
        existing[(class_id, section_id)] if (class_id, section_id) in existing
        else TeacherAssignment(class_id=class_id, section_id=section_id)
        for class_id, section_id in scopes
    ]
    db.add(teacher)
    try:
        db.flush()
        teacher_id = teacher.id
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "The staff code or assignment conflicts with an existing record") from error
    return _teacher_out(_teacher(db, teacher_id))


@router.get("", response_model=list[TeacherOut], dependencies=[Depends(require_teacher_view)])
def list_teachers(db: Session = Depends(get_db)):
    rows = db.scalars(_teachers().order_by(Teacher.is_active.desc(), func.lower(Teacher.name), Teacher.id))
    return [_teacher_out(row) for row in rows]


@router.post("", response_model=TeacherOut, status_code=201, dependencies=[Depends(require_teacher_edit)])
def create_teacher(payload: TeacherIn, db: Session = Depends(get_db)):
    lock_for_change(db)
    return _save_teacher(db, Teacher(), payload)


@router.put("/{teacher_id}", response_model=TeacherOut, dependencies=[Depends(require_teacher_edit)])
def update_teacher(teacher_id: TeacherId, payload: TeacherIn, db: Session = Depends(get_db)):
    lock_for_change(db)
    return _save_teacher(db, _teacher(db, teacher_id), payload)


@router.put("/{teacher_id}/status", response_model=TeacherOut, dependencies=[Depends(require_teacher_edit)])
def set_teacher_status(teacher_id: TeacherId, payload: TeacherStatusIn, db: Session = Depends(get_db)):
    lock_for_change(db)
    teacher = _teacher(db, teacher_id)
    teacher.is_active = payload.is_active
    result = _teacher_out(teacher)
    db.commit()
    return result


class TeacherLoginIn(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    link_existing: bool = False


@router.put('/{teacher_id}/login')
def teacher_login(teacher_id:TeacherId,payload:TeacherLoginIn,db:Session=Depends(get_db),admin:AppUser=Depends(require_admin)):
    lock_for_change(db)
    row=_teacher(db,teacher_id)
    if not row.subject_id:
        raise HTTPException(400,'Choose and save the teacher subject before configuring login')
    if row.user_id:
        raise HTTPException(409,'This teacher already has a login; use Users to edit it or Reset password below')
    if not row.email or not row.phone:
        raise HTTPException(400,'Save a valid mail ID and phone number before configuring login')
    username=row.email.strip().lower()
    account=db.query(AppUser).filter(func.lower(AppUser.username)==username).one_or_none()
    temporary=''
    if payload.link_existing:
        if not account or account.role!='teacher' or account.teacher_subject_id!=row.subject_id:
            raise HTTPException(400,'Choose an existing teacher login assigned to this subject')
        if db.query(Teacher.id).filter_by(user_id=account.id).first():raise HTTPException(409,'That account is linked to another teacher')
    else:
        if account:raise HTTPException(409,'Username already exists; link the matching teacher account or choose another username')
        temporary=row.phone
        account=AppUser(username=username,display_name=row.name,password_hash=hash_password(temporary),role='teacher',teacher_subject_id=row.subject_id,is_active=True,must_change_password=True)
        db.add(account);db.flush()
    row.user_id=account.id
    try:db.commit()
    except IntegrityError as exc:
        db.rollback();raise HTTPException(409,'This username or teacher login was linked while you were editing. Refresh and retry.') from exc
    return {'username':account.username,'password':temporary,'must_change_password':account.must_change_password}


@router.post('/{teacher_id}/login/reset')
def teacher_reset_password(teacher_id:TeacherId,db:Session=Depends(get_db),admin:AppUser=Depends(require_admin)):
    row=_teacher(db,teacher_id)
    if not row.user_id or not row.login_user or row.login_user.role!='teacher':raise HTTPException(409,'Link a teacher login first')
    if not row.phone:raise HTTPException(400,'Save the phone number before resetting the password')
    row.login_user.password_hash=hash_password(row.phone)
    row.login_user.must_change_password=True
    db.query(UserSession).filter_by(user_id=row.user_id).delete()
    db.commit()
    return {'ok':True,'username':row.login_user.username,'password':row.phone}


@router.get('/teaching-subjects',dependencies=[Depends(require_teacher_view)])
def teacher_subject_options(db:Session=Depends(get_db)):
    return [{'id':s.id,'name':s.name,'code':s.code} for s in db.query(Subject).order_by(Subject.name)]
