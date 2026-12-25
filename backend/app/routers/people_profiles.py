"""Private profiles and read-only, subject-scoped student results."""
from datetime import date
from io import BytesIO
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Path, Query, Response, UploadFile
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, aliased, joinedload

from ..academic import AcademicClass, AcademicSection, lock_for_change, validate_assignment
from ..academic_models import StudentAccount
from ..database import get_db
from ..exam_roster import ExamRosterMember
from ..models import AppUser, Exam, ExamSheet, ExamSubjectMap, SheetQuestionResult, Student, Subject, UserSession
from ..people_profiles import StudentProfile, StudentSubject, TeacherProfile
from ..permissions import user_can
from ..profile_models import CohortSnapshot
from ..schemas import StudentIn
from ..scoring import rwl_bucket
from ..security import get_current_user
from ..teacher_models import Teacher, TeacherAssignment
from .student_portal import identity as student_identity
from .student_scorecards import load_student_scorecard


router = APIRouter(prefix='/api/people-profiles', tags=['people profiles'])
RecordId = Annotated[int, Path(gt=0, le=(1 << 63) - 1)]
SubjectId = Annotated[int, Field(strict=True, gt=0, le=(1 << 63) - 1)]
Avatar = Literal['initials', 'blue', 'green', 'violet', 'orange']
PHOTO_LIMIT = 200_000
RESULT_LIMIT = 20


class DetailsIn(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=200)
    dob: date | None = None
    contact_email: str = Field(default='', max_length=254)
    phone: str = Field(default='', max_length=40)
    avatar: Avatar = 'initials'

    @field_validator('dob')
    @classmethod
    def validate_dob(cls, value):
        if value is not None and not date(1900, 1, 1) <= value <= date.today():
            raise ValueError('Enter a date of birth between 1900 and today')
        return value

    @field_validator('phone')
    @classmethod
    def validate_phone(cls, value):
        if value and (not 7 <= sum(c in '0123456789' for c in value) <= 15
                      or any(c not in '0123456789+() -. ' for c in value)):
            raise ValueError('Enter a phone number with 7–15 digits')
        return value

    @field_validator('contact_email')
    @classmethod
    def validate_contact_email(cls, value):
        return StudentIn.valid_recovery_email(value)

    @field_validator('name')
    @classmethod
    def validate_name(cls, value):
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError('A name cannot contain control characters')
        return value


class StudentDetailsIn(DetailsIn):
    email: str = Field(default='', max_length=254)
    batch: str = Field(default='', max_length=40)
    class_name: str = Field(default='', max_length=40)
    section: str = Field(default='', max_length=20)
    subject_ids: list[SubjectId] = Field(default_factory=list, max_length=100)


class TeacherDetailsIn(DetailsIn):
    name: str = Field(min_length=1, max_length=160)
    email: str = Field(default='', max_length=80)


def deny():
    raise HTTPException(403, 'You do not have permission to manage this profile')


def not_found():
    raise HTTPException(404, 'Profile not found')


def private(response):
    response.headers['Cache-Control'] = 'private, no-store'


def personal(row):
    return {'dob': row.dob if row else None, 'avatar': row.avatar if row else 'initials',
            'has_photo': bool(row and row.photo_type)}


def teacher_for_account(db, user):
    return db.scalar(select(Teacher).where(Teacher.user_id == user.id, Teacher.is_active.is_(True)))


def assignment_scope(teacher_id, class_name, section):
    section_matches = select(AcademicSection.id).where(
        AcademicSection.id == TeacherAssignment.section_id,
        AcademicSection.class_id == TeacherAssignment.class_id,
        AcademicSection.name.collate('NOCASE') == section,
    ).correlate_except(AcademicSection).exists()
    return (select(TeacherAssignment.id).join(AcademicClass)
            .where(TeacherAssignment.teacher_id == teacher_id,
                   AcademicClass.name.collate('NOCASE') == class_name,
                   or_(TeacherAssignment.section_id.is_(None), section_matches))
            .correlate_except(TeacherAssignment, AcademicClass).exists())


def student_scope(db, user):
    if user.role == 'admin':
        return select(Student), None
    if user.role != 'teacher':
        deny()
    teacher = teacher_for_account(db, user)
    if not teacher or not teacher.subject_id or teacher.subject_id != user.teacher_subject_id:
        deny()
    students = select(Student).where(assignment_scope(teacher.id, Student.class_name, Student.section))
    # When a student has a subject list, only teachers of those subjects teach that student.
    any_subject = select(StudentSubject.student_id).where(StudentSubject.student_id == Student.id).exists()
    matching_subject = select(StudentSubject.student_id).where(
        StudentSubject.student_id == Student.id, StudentSubject.subject_id == teacher.subject_id,
    ).exists()
    return students.where(or_(~any_subject, matching_subject)), teacher


def scoped_student(db, user, student_id):
    query, teacher = student_scope(db, user)
    student = db.scalar(query.where(Student.id == student_id))
    if student is None:
        not_found()
    return student, teacher


def student_data(db, student, *, contacts=False, editable=False):
    profile = db.get(StudentProfile, student.id)
    subjects = db.scalars(select(Subject).join(StudentSubject).where(StudentSubject.student_id == student.id)
                         .order_by(Subject.name, Subject.id))
    data = {'id': student.id, 'name': student.name, 'roll_no': student.roll_no,
            'class_name': student.class_name, 'section': student.section, 'batch': student.session,
            'subjects': [{'id': item.id, 'name': item.name} for item in subjects], 'editable': editable,
            **personal(profile)}
    if contacts:
        data.update(email=student.email, phone=profile.phone if profile else '',
                    contact_email=profile.contact_email if profile else '')
    else:
        data.pop('dob')
    return data


def save_details(row, value):
    for name in ('dob', 'contact_email', 'avatar'):
        if name in value.model_fields_set:
            setattr(row, name, getattr(value, name))


def save_student_personal(db, student, value):
    student.name = value.name
    link = db.scalar(select(StudentAccount).where(StudentAccount.student_id == student.id))
    if link is not None:
        account = db.get(AppUser, link.user_id)
        if account and account.role == 'student':
            account.display_name = value.name
    profile = db.get(StudentProfile, student.id)
    if profile is None:
        profile = StudentProfile(student_id=student.id)
        db.add(profile)
    save_details(profile, value)
    if 'phone' in value.model_fields_set:
        profile.phone = value.phone


@router.get('/students')
def student_directory(response: Response, q: str = Query('', max_length=150),
                      batch: str = Query('', max_length=40), class_name: str = Query('', max_length=40),
                      section: str = Query('', max_length=20),
                      offset: int = Query(0, ge=0, le=1_000_000), db: Session = Depends(get_db),
                      user: AppUser = Depends(get_current_user)):
    private(response)
    query, _ = student_scope(db, user)
    # Build selectors only from the same permission-scoped directory.
    options = list(db.execute(query.with_only_columns(Student.session, Student.class_name, Student.section).distinct()))
    filters = {
        'batches': sorted({row[0] for row in options if row[0]}),
        'classes': sorted({row[1] for row in options if row[1] and (not batch or row[0] == batch)}),
        'sections': sorted({row[2] for row in options if row[2] and (not batch or row[0] == batch) and (not class_name or row[1] == class_name)}),
    }
    if batch:query = query.where(Student.session == batch)
    if class_name:query = query.where(Student.class_name == class_name)
    if section:query = query.where(Student.section == section)
    if q.strip():
        query = query.where(or_(Student.name.icontains(q.strip(), autoescape=True),
                                Student.roll_no.icontains(q.strip(), autoescape=True)))
    rows = list(db.scalars(query.order_by(Student.name, Student.id).offset(offset).limit(41)))
    return {'items': [{'id': row.id, 'name': row.name, 'roll_no': row.roll_no, 'class_name': row.class_name,
                       'section': row.section, 'batch': row.session} for row in rows[:40]],
            'has_more': len(rows) > 40, 'filters': filters}


@router.get('/students/{student_id}')
def student_profile(student_id: RecordId, response: Response, db: Session = Depends(get_db),
                    user: AppUser = Depends(get_current_user)):
    private(response)
    student, teacher = scoped_student(db, user, student_id)
    data = student_data(db, student, contacts=teacher is None, editable=teacher is None)
    if teacher:
        data['subjects'] = [row for row in data['subjects'] if row['id'] == teacher.subject_id]
    return data


@router.put('/students/{student_id}')
def edit_student(student_id: RecordId, payload: StudentDetailsIn, response: Response,
                 db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    if user.role != 'admin':
        deny()
    private(response)
    lock_for_change(db)
    student, _ = scoped_student(db, user, student_id)
    if {'class_name', 'section'}.intersection(payload.model_fields_set):
        student.class_name, student.section = validate_assignment(
            db, payload.class_name if 'class_name' in payload.model_fields_set else student.class_name,
            payload.section if 'section' in payload.model_fields_set else student.section,
        )
    if 'subject_ids' in payload.model_fields_set:
        selected = set(payload.subject_ids)
        if selected != set(db.scalars(select(Subject.id).where(Subject.id.in_(selected)))):
            raise HTTPException(400, 'Select only registered subjects')
        current = {row.subject_id: row for row in db.scalars(select(StudentSubject).where(StudentSubject.student_id == student_id))}
        for subject_id in current.keys() - selected:
            db.delete(current[subject_id])
        for subject_id in selected - current.keys():
            db.add(StudentSubject(student_id=student_id, subject_id=subject_id))
    if 'email' in payload.model_fields_set:
        try:
            student.email = StudentIn.valid_recovery_email(payload.email)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
    if 'batch' in payload.model_fields_set:
        student.session = payload.batch
    save_student_personal(db, student, payload)
    db.commit()
    return student_data(db, student, contacts=True, editable=True)


@router.get('/me/student')
def own_student(response: Response, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    private(response)
    return student_data(db, student_identity(db, user), contacts=True, editable=True)


@router.put('/me/student')
def edit_own_student(payload: DetailsIn, response: Response, db: Session = Depends(get_db),
                     user: AppUser = Depends(get_current_user)):
    private(response)
    lock_for_change(db)
    student = student_identity(db, user)
    save_student_personal(db, student, payload)
    db.commit()
    return student_data(db, student, contacts=True, editable=True)


def teacher_data(db, teacher, *, administrator=False):
    profile = db.get(TeacherProfile, teacher.id)
    return {'id': teacher.id, 'name': teacher.name, 'email': teacher.email, 'phone': teacher.phone,
            'contact_email': profile.contact_email if profile else '',
            'subjects': [{'id': teacher.subject.id, 'name': teacher.subject.name}] if teacher.subject else [],
            'editable': True, 'can_edit_email': administrator, **personal(profile)}


def teacher_record(db, user, teacher_id=None):
    if teacher_id is None:
        if user.role != 'teacher':
            deny()
        row = teacher_for_account(db, user)
    else:
        if user.role != 'admin':
            deny()
        row = db.get(Teacher, teacher_id)
    if row is None:
        not_found()
    return row


def save_teacher(db, row, payload):
    row.name = payload.name
    account = db.get(AppUser, row.user_id) if row.user_id else None
    if account is not None and account.role == 'teacher':
        account.display_name = row.name
    if 'email' in payload.model_fields_set:
        try:
            email = StudentIn.valid_recovery_email(payload.email)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        if email != row.email and account is not None:
            if not email or account.role != 'teacher':
                raise HTTPException(409, 'Keep a valid email for the linked teacher account')
            if db.scalar(select(AppUser.id).where(func.lower(AppUser.username) == email, AppUser.id != account.id)):
                raise HTTPException(409, 'That email address is already used by another login')
            account.username = email
            db.query(UserSession).filter_by(user_id=account.id).delete()
        row.email = email
    if 'phone' in payload.model_fields_set:
        row.phone = payload.phone
    profile = db.get(TeacherProfile, row.id)
    if profile is None:
        profile = TeacherProfile(teacher_id=row.id)
        db.add(profile)
    save_details(profile, payload)
    db.commit()


@router.get('/teachers/{teacher_id}')
def teacher_profile(teacher_id: RecordId, response: Response, db: Session = Depends(get_db),
                    user: AppUser = Depends(get_current_user)):
    private(response)
    return teacher_data(db, teacher_record(db, user, teacher_id), administrator=True)


@router.put('/teachers/{teacher_id}')
def edit_teacher(teacher_id: RecordId, payload: TeacherDetailsIn, response: Response,
                 db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    private(response)
    lock_for_change(db)
    row = teacher_record(db, user, teacher_id)
    save_teacher(db, row, payload)
    return teacher_data(db, row, administrator=True)


@router.get('/me/teacher')
def own_teacher(response: Response, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    private(response)
    return teacher_data(db, teacher_record(db, user))


@router.put('/me/teacher')
def edit_own_teacher(payload: DetailsIn, response: Response, db: Session = Depends(get_db),
                     user: AppUser = Depends(get_current_user)):
    if len(payload.name) > 160:
        raise HTTPException(400, 'A teacher name cannot exceed 160 characters')
    private(response)
    lock_for_change(db)
    row = teacher_record(db, user)
    save_teacher(db, row, payload)
    return teacher_data(db, row)


def sanitize_photo(file):
    content = file.file.read(PHOTO_LIMIT)
    if len(content) >= PHOTO_LIMIT:
        raise HTTPException(413, 'Choose a photo smaller than 200 KB')
    try:
        with Image.open(BytesIO(content), formats=('JPEG', 'PNG', 'WEBP')) as image:
            if image.width * image.height > 6_000_000 or getattr(image, 'n_frames', 1) != 1:
                raise ValueError('Image dimensions or frame count exceed the limit')
            image = ImageOps.exif_transpose(image).convert('RGBA')
            image.thumbnail((480, 480), Image.Resampling.LANCZOS)
            background = Image.new('RGB', image.size, 'white')
            background.paste(image, mask=image.getchannel('A'))
            output = BytesIO()
            background.save(output, 'JPEG', quality=82, optimize=True)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise HTTPException(422, 'Choose a valid still JPEG, PNG or WebP photo') from error
    if output.tell() >= PHOTO_LIMIT:
        raise HTTPException(413, 'Choose a smaller photo')
    return output.getvalue()


def photo_owner(db, user, kind, identifier, write):
    if kind == 'students':
        if identifier == 'me':
            student = student_identity(db, user)
        else:
            if write and user.role != 'admin':
                deny()
            student, _ = scoped_student(db, user, identifier)
        return StudentProfile, student.id, 'student_id'
    teacher = teacher_record(db, user, None if identifier == 'me' else identifier)
    return TeacherProfile, teacher.id, 'teacher_id'


def photo_id(identifier):
    if identifier == 'me':
        return identifier
    if not (len(identifier) <= 19 and identifier.isascii() and identifier.isdecimal()
            and 0 < int(identifier) <= (1 << 63) - 1):
        not_found()
    return int(identifier)


@router.get('/{kind}/{identifier}/photo')
def get_photo(kind: Literal['students', 'teachers'], identifier: str, db: Session = Depends(get_db),
              user: AppUser = Depends(get_current_user)):
    model, record_id, _ = photo_owner(db, user, kind, photo_id(identifier), False)
    row = db.get(model, record_id)
    if not row or row.photo_type != 'image/jpeg' or not row.photo:
        raise HTTPException(404, 'Photo not found')
    return Response(row.photo, media_type='image/jpeg', headers={'Cache-Control': 'private, no-store',
                                                               'X-Content-Type-Options': 'nosniff'})


@router.put('/{kind}/{identifier}/photo')
def set_photo(kind: Literal['students', 'teachers'], identifier: str, response: Response,
              file: UploadFile = File(...), db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    private(response)
    photo_owner(db, user, kind, photo_id(identifier), True)
    photo = sanitize_photo(file)
    lock_for_change(db)
    model, record_id, column = photo_owner(db, user, kind, photo_id(identifier), True)
    row = db.get(model, record_id)
    if row is None:
        row = model(**{column: record_id})
        db.add(row)
    row.photo = photo
    row.photo_type = 'image/jpeg'
    db.commit()
    return {'has_photo': True}


@router.delete('/{kind}/{identifier}/photo')
def remove_photo(kind: Literal['students', 'teachers'], identifier: str, response: Response,
                 db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    private(response)
    lock_for_change(db)
    model, record_id, _ = photo_owner(db, user, kind, photo_id(identifier), True)
    row = db.get(model, record_id)
    if row is not None:
        row.photo = row.photo_type = None
    db.commit()
    return {'has_photo': False}


def published_sheets(student, teacher):
    other = aliased(ExamSheet)
    duplicate = select(other.id).where(
        other.exam_id == ExamSheet.exam_id, other.student_id == ExamSheet.student_id,
        other.status == 'evaluated', other.id != ExamSheet.id,
    ).exists()
    query = (select(ExamSheet).join(Exam).where(ExamSheet.student_id == student.id,
                                             ExamSheet.status == 'evaluated', Exam.status == 'published', ~duplicate))
    if teacher is not None:
        query = query.outerjoin(CohortSnapshot, and_(CohortSnapshot.sheet_id == ExamSheet.id,
                                                    CohortSnapshot.student_id == student.id))
        roster_scope = select(ExamRosterMember.student_id).where(
            ExamRosterMember.exam_id == Exam.id, ExamRosterMember.student_id == student.id,
            assignment_scope(teacher.id, ExamRosterMember.class_name, ExamRosterMember.section),
        ).correlate_except(ExamRosterMember).exists()
        query = query.where(
            or_(and_(CohortSnapshot.sheet_id.is_(None), roster_scope),
                and_(CohortSnapshot.sheet_id.is_not(None),
                     assignment_scope(teacher.id, CohortSnapshot.class_name, CohortSnapshot.section))),
            select(ExamSubjectMap.id).where(ExamSubjectMap.exam_id == Exam.id,
                                           ExamSubjectMap.subject_id == teacher.subject_id).exists(),
        )
    return query


def read_snapshot(db):
    # SQLite's legacy transaction mode doesn't begin a snapshot on SELECT alone.
    connection = db.connection()
    if connection.dialect.name == 'sqlite' and not connection.connection.driver_connection.in_transaction:
        connection.exec_driver_sql('BEGIN')


@router.get('/students/{student_id}/results')
def student_results(student_id: RecordId, response: Response, offset: int = Query(0, ge=0, le=1_000_000),
                    db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    private(response)
    read_snapshot(db)
    student, teacher = scoped_student(db, user, student_id)
    if teacher is None and not user_can(user, 'reports', 'view', db):
        deny()
    rows = list(db.scalars(published_sheets(student, teacher).options(joinedload(ExamSheet.exam))
                          .order_by(Exam.exam_date.desc(), Exam.id.desc()).offset(offset).limit(RESULT_LIMIT + 1)))
    sheets = rows[:RESULT_LIMIT]
    by_sheet = {}
    if teacher is not None and sheets:
        parts = db.scalars(select(SheetQuestionResult).where(
            SheetQuestionResult.sheet_id.in_([sheet.id for sheet in sheets]),
            SheetQuestionResult.subject_id == teacher.subject_id,
        ).order_by(SheetQuestionResult.question_no))
        for row in parts:
            by_sheet.setdefault(row.sheet_id, []).append(row)
    items = []
    for sheet in sheets:
        exam = sheet.exam
        if teacher is None:
            score, possible = sheet.raw_score, sheet.max_score
            counts = dict(right=sheet.right_count, wrong=sheet.wrong_count, left=sheet.left_count,
                          invalid=sheet.invalid_count, partial=sheet.partial_count)
        else:
            questions = by_sheet.get(sheet.id, [])
            if not questions:
                continue
            try:
                bucket = rwl_bucket(questions, exam, teacher.subject.name, teacher.subject_id,
                                    questions[0].question_no, questions[-1].question_no)
            except (ValueError, TypeError, KeyError, AttributeError):
                continue  # Legacy incomplete results do not count as a zero score.
            score, possible = bucket['score'], bucket['max_score']
            counts = {key: bucket[key] for key in ('right', 'wrong', 'left', 'invalid', 'partial')}
        items.append({'exam_id': exam.id, 'name': exam.name, 'exam_date': exam.exam_date, 'sheet_id': sheet.id,
                      'score': score, 'max_score': possible, 'percentage': round(100 * score / possible, 2) if possible else None,
                      **counts})
    return {'items': items, 'has_more': len(rows) > RESULT_LIMIT, 'next_offset': offset + RESULT_LIMIT,
            'subject': teacher.subject.name if teacher else None}


@router.get('/students/{student_id}/reports/{sheet_id}')
def student_report(student_id: RecordId, sheet_id: RecordId, response: Response,
                   db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    private(response)
    read_snapshot(db)
    student, teacher = scoped_student(db, user, student_id)
    if teacher is None and not user_can(user, 'reports', 'view', db):
        deny()
    sheet = db.scalar(published_sheets(student, teacher).where(ExamSheet.id == sheet_id))
    if sheet is None:
        raise HTTPException(404, 'Published report not found')
    report = load_student_scorecard(db, sheet.exam_id, sheet.id)
    detail = report.model_dump(exclude_unset=True)
    if teacher is None:
        return detail
    subject = next((item for item in detail['subjects'] if item['subject_id'] == teacher.subject_id), None)
    if subject is None:
        raise HTTPException(404, 'Published report not found for your teaching subject')
    allowed_questions = set(db.scalars(select(SheetQuestionResult.question_no).where(
        SheetQuestionResult.sheet_id == sheet.id, SheetQuestionResult.subject_id == teacher.subject_id,
    )))
    return {'exam': detail['exam'], 'student': detail['student'], 'sheet_id': detail['sheet_id'],
            'overall': subject, 'subjects': [subject],
            'questions': [item for item in detail['questions'] if item['question_no'] in allowed_questions]}
