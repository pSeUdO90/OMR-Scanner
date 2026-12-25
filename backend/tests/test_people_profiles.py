from datetime import date
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from app.academic import AcademicClass, AcademicSection
from app.academic_models import StudentAccount
from app.database import Base, get_db
from app.main import app
from app.models import AppUser, Exam, ExamSheet, ExamSubjectMap, OmrLayout, Student, Subject, UserSession
from app.people_profiles import StudentProfile, StudentSubject
from app.profile_models import CohortSnapshot
from app.scoring import score_sheet
from app.security import hash_password
from app.teacher_models import Teacher, TeacherAssignment


API = '/api/people-profiles'


def test_directory_filters_are_combined_and_permission_scoped(profiles):
    client, ids, headers, _ = profiles
    path = API + '/students'
    page = client.get(path, headers=headers['admin'], params={'batch':'2026','class_name':'11','section':'B'}).json()
    assert len(page['items']) == 1
    assert page['items'][0]['section'] == 'B'
    assert page['filters']['sections'] == ['A', 'B']
    scoped = client.get(path, headers=headers['teacher']).json()
    assert scoped['filters'] == {'batches':['2026'], 'classes':['11'], 'sections':['A']}
    assert client.get(path, headers=headers['teacher'], params={'section':'B'}).json()['items'] == []
    assert client.get(path, headers=headers['admin'], params={'batch':'missing'}).json()['items'] == []


@pytest.fixture
def profiles(tmp_path, monkeypatch):
    from app import main

    engine = create_engine('sqlite:///' + str(tmp_path / 'profiles.db'))

    @event.listens_for(engine, 'connect')
    def enable_foreign_keys(connection, _):
        connection.execute('PRAGMA foreign_keys=ON')

    Base.metadata.create_all(engine)
    ids = {}
    with Session(engine) as db:
        math = Subject(name='Mathematics')
        physics = Subject(name='Physics')
        grade = AcademicClass(name='11', name_key='11')
        db.add_all([math, physics, grade])
        db.flush()
        a = AcademicSection(class_id=grade.id, class_key=grade.id, name='A', name_key='a')
        b = AcademicSection(class_id=grade.id, class_key=grade.id, name='B', name_key='b')
        db.add_all([a, b])
        students = [Student(name=name, roll_no=str(i), class_name='11', section=section, session='2026', email='parent@example.test')
                    for i, (name, section) in enumerate((('Asha Student', 'A'), ('Bina Student', 'B'), ('Chitra Student', 'A')), 1)]
        password = hash_password('profile-test-password')
        admin = AppUser(username='profile-admin', display_name='Admin', role='admin', password_hash=password)
        teacher_user = AppUser(username='teacher@example.test', display_name='Teacher', role='teacher', teacher_subject_id=math.id, password_hash=password)
        pupil = AppUser(username='1', display_name=students[0].name, role='student', password_hash=password)
        db.add_all([*students, admin, teacher_user, pupil])
        db.flush()
        tokens = {'admin': 'profile-admin-token', 'teacher': 'profile-teacher-token', 'student': 'profile-student-token'}
        db.add_all([UserSession(token=tokens[role], user_id=user.id) for role, user in
                    [('admin', admin), ('teacher', teacher_user), ('student', pupil)]])
        teacher = Teacher(name='Teacher', phone='7000000000', email='teacher@example.test', subject_id=math.id,
                          user_id=teacher_user.id, assignments=[TeacherAssignment(class_id=grade.id, section_id=a.id)])
        db.add_all([teacher, StudentAccount(user_id=pupil.id, student_id=students[0].id),
                    StudentSubject(student_id=students[2].id, subject_id=physics.id)])
        layout = OmrLayout(slug='profile-layout', name='Profile layout', total_questions=2, options='ABCD', config_json='{}')
        db.add(layout)
        db.flush()

        def result(student, name, status, *, cohort_section=None):
            exam = Exam(name=name, exam_date=date(2026, 6, 12), exam_type='Unit test', layout_id=layout.id, answer_key_json='{"1":"A","2":"B"}',
                        status=status, correct_marks=4, wrong_marks=-1, unattempted_marks=0,
                        subject_maps=[ExamSubjectMap(subject_id=math.id, start_q=1, end_q=1),
                                      ExamSubjectMap(subject_id=physics.id, start_q=2, end_q=2)])
            db.add(exam)
            db.flush()
            sheet = ExamSheet(exam_id=exam.id, student_id=student.id, filename='test.png', stored_path='test.png')
            db.add(sheet)
            db.flush()
            score_sheet(db, exam, sheet, {'1': 'A', '2': 'C'}, student.roll_no)
            if cohort_section:
                snapshot = db.get(CohortSnapshot, sheet.id)
                snapshot.section = cohort_section
            db.flush()
            return sheet.id

        ids.update(student=students[0].id, outside=students[1].id, other_subject=students[2].id, teacher=teacher.id,
                   math=math.id, teacher_user=teacher_user.id, pupil=pupil.id, published=result(students[0], 'Published exam', 'published'),
                   draft=result(students[0], 'Unpublished exam', 'evaluated'),
                   former=result(students[0], 'Former class exam', 'published', cohort_section='B'),
                   outside_report=result(students[1], 'Other class exam', 'published'))
        db.commit()

    def session():
        return Session(engine)

    def dependency():
        with session() as db:
            yield db

    monkeypatch.setattr(main, 'SessionLocal', session)
    monkeypatch.setitem(app.dependency_overrides, get_db, dependency)
    with TestClient(app) as client:
        yield client, ids, {role: {'Authorization': 'Bearer ' + token} for role, token in tokens.items()}, session
    engine.dispose()


def test_teacher_reads_only_published_results_in_subject_and_assignment(profiles):
    client, ids, headers, _ = profiles
    denied = client.get(API + '/students', headers=headers['student'])
    assert denied.status_code == 403
    h = headers['teacher']
    rows = client.get(API + '/students', headers=h)
    assert rows.status_code == 200, rows.text
    assert [row['id'] for row in rows.json()['items']] == [ids['student']]
    person = API + '/students/' + str(ids['student'])
    profile = client.get(person, headers=h)
    assert profile.status_code == 200
    assert not profile.json()['editable']
    assert {'email', 'contact_email', 'phone', 'dob'}.isdisjoint(profile.json())
    assert client.get(API + '/students/' + str(ids['outside']), headers=h).status_code == 404
    assert client.put(person, headers=h, json={'name': 'Changed'}).status_code == 403
    assert client.get('/api/students/' + str(ids['student']), headers=h).status_code == 403

    results = client.get(person + '/results', headers=h)
    assert results.status_code == 200, results.text
    assert results.json()['subject'] == 'Mathematics'
    assert [(row['sheet_id'], row['score'], row['max_score']) for row in results.json()['items']] == [(ids['published'], 4, 4)]
    for key in ('draft', 'former', 'outside_report'):
        assert client.get(person + '/reports/' + str(ids[key]), headers=h).status_code == 404
    path = person + '/reports/' + str(ids['published'])
    report = client.get(path, headers=h)
    assert report.status_code == 200, report.text
    assert 'no-store' in report.headers['cache-control']
    assert [row['question_no'] for row in report.json()['questions']] == [1]
    assert report.json()['overall']['score'] == 4
    assert 'skip_wrong_comparison' not in report.json()
    full_report = client.get(path, headers=headers['admin'])
    assert full_report.status_code == 200, full_report.text
    assert [row['question_no'] for row in full_report.json()['questions']] == [1, 2]
    assert full_report.json()['overall']['score'] == 3


def test_profile_edit_separates_contact_and_account_identities(profiles):
    client, ids, headers, session = profiles
    own = API + '/me/student'
    student = headers['student']
    detail = client.put(own, headers=student, json={'name': 'Updated Student', 'dob': '2010-02-28',
                                                   'contact_email': 'Home@example.test', 'phone': '+91 7000000000', 'avatar': 'violet'})
    assert detail.status_code == 200, detail.text
    assert detail.json()['contact_email'] == 'home@example.test'
    assert detail.json()['email'] == 'parent@example.test'
    assert detail.json()['avatar'] == 'violet'
    assert client.put(own, headers=student, json={'name': 'Changed', 'email': 'wrong@example.test'}).status_code == 422
    assert client.put(own, headers=student, json={'name': 'Changed', 'class_name': '12'}).status_code == 422
    assert client.put(own, headers=student, json={'name': 'Changed', 'dob': '3000-01-01'}).status_code == 422
    assert client.put(API + '/me/teacher', headers=student, json={'name': 'Changed'}).status_code == 403

    admin_path = API + '/students/' + str(ids['student'])
    assert client.put(admin_path, headers=headers['admin'], json={'name': 'Changed', 'subject_ids': [99999]}).status_code == 400
    outcome = client.put(admin_path, headers=headers['admin'], json={'name': 'Updated Student', 'batch': '2027',
                         'class_name': '11', 'section': 'B', 'subject_ids': [ids['math']], 'email': 'new-parent@example.test'})
    assert outcome.status_code == 200, outcome.text
    assert outcome.json()['dob'] == '2010-02-28'
    assert outcome.json()['batch'] == '2027'
    assert outcome.json()['subjects'] == [{'id': ids['math'], 'name': 'Mathematics'}]
    assert client.get(admin_path, headers=headers['teacher']).status_code == 404

    teacher_path = API + '/me/teacher'
    teacher = headers['teacher']
    updated = client.put(teacher_path, headers=teacher, json={'name': 'Updated Teacher', 'dob': '1990-02-02',
                                                             'phone': '7000000001', 'contact_email': 'Contact@example.test'})
    assert updated.status_code == 200, updated.text
    assert updated.json()['email'] == 'teacher@example.test'
    assert updated.json()['contact_email'] == 'contact@example.test'
    assert client.put(teacher_path, headers=teacher, json={'name': 'Changed', 'email': 'new@example.test'}).status_code == 422
    result = client.put(API + '/teachers/' + str(ids['teacher']), headers=headers['admin'], json={
        'name': 'Updated Teacher', 'email': 'new-teacher@example.test'})
    assert result.status_code == 200, result.text
    assert client.get(teacher_path, headers=teacher).status_code == 401
    with session() as db:
        assert db.get(AppUser, ids['pupil']).display_name == 'Updated Student'
        assert db.get(AppUser, ids['pupil']).username == '1'
        assert db.get(AppUser, ids['teacher_user']).username == 'new-teacher@example.test'


def test_photos_are_bounded_authenticated_and_sanitized(profiles):
    client, ids, headers, session = profiles
    own = API + '/students/me/photo'
    h = headers['student']
    outsider = API + '/students/' + str(ids['outside']) + '/photo'
    assert client.get(own).status_code == 401
    assert client.get(outsider, headers=headers['teacher']).status_code == 404
    assert client.put(own, headers=h, files={'file': ('photo.png', b'x' * 200_000, 'image/png')}).status_code == 413
    assert client.put(own, headers=h, files={'file': ('upload.jpg', b'<svg/>', 'image/jpeg')}).status_code == 422
    image = BytesIO()
    Image.new('RGBA', (650, 500), (23, 44, 135, 180)).save(image, 'PNG')
    added = client.put(own, headers=h, files={'file': ('../../portrait.png', image.getvalue(), 'image/png')})
    assert added.status_code == 200, added.text
    current = client.get(own, headers=h)
    assert current.status_code == 200 and current.headers['content-type'] == 'image/jpeg'
    assert len(current.content) < 200_000 and 'no-store' in current.headers['cache-control']
    with Image.open(BytesIO(current.content)) as decoded:
        assert decoded.size == (480, 369)
        assert decoded.getexif() == {}
    assert client.get(API + '/students/' + str(ids['student']) + '/photo', headers=headers['teacher']).status_code == 200
    assert client.delete(own, headers=h).status_code == 200
    assert client.get(own, headers=h).status_code == 404

    # Disposable unlinked record exercises the parent cascade used by ordinary directory deletion.
    with session() as db:
        person = Student(name='Unlinked', roll_no='999')
        db.add(person)
        db.flush()
        record_id = person.id
        db.add(StudentProfile(student_id=record_id, contact_email='local@example.test'))
        db.commit()
        db.delete(person)
        db.commit()
        assert db.scalar(select(StudentProfile.student_id).where(StudentProfile.student_id == record_id)) is None
