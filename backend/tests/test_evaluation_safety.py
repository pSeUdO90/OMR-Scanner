import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import cv2
import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.database import SessionLocal
from app.exam_validation import parse_key_text, validate_key, validate_marking, validate_subject_maps
from app.models import Exam, ExamSheet, OmrLayout, Student
from app.omr.processor import read_choice, read_digit_grid
from app.omr.processor import align_sheet
from app.omr.de_skew_engine import OMRAlignmentError
from app.omr.layouts import gyana_vikash_180
from app.scoring import bind_sheet_student, build_analytics, find_student_by_roll, parse_question_numbers, score_sheet
from conftest import TestClient
from app.main import app
from app.models import AppUser


@pytest.mark.parametrize("fills,expected", [([1, .7], "MULTI"), ([.6, 1], "MULTI"), ([1, 1], "MULTI"), ([1, 0], "A"), ([0, 0], None)])
def test_bubbles_on_pixels(fills, expected):
    image = np.full((200, 200), 255, dtype=np.uint8)
    options = []
    for i, fill in enumerate(fills):
        cx, cy = 50 + 100 * i, 100
        # Inner sampling radius is 11px. Fill a fraction of its area.
        cv2.circle(image, (cx, cy), int(11 * fill ** .5), 0, -1) if fill else None
        options.append(dict(label="AB"[i], x=cx / 200, y=cy / 200, r=.1))
    assert read_choice(image, options)[0] == expected


@pytest.mark.parametrize("middle,expected", [(None, "1?3"), ("MULTI", "1?3"), ("2", "123")])
def test_digit_positions_are_preserved(monkeypatch, middle, expected):
    choices = iter(["1", middle, "3"])
    monkeypatch.setattr("app.omr.processor.read_choice", lambda *a, **kw: (next(choices), {}))
    assert read_digit_grid(None, {"cols": 3, "bubbles": []}) == expected


@pytest.fixture
def db():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_roll_matching_never_guesses(db):
    students = [Student(roll_no=r, name=r) for r in ("00123456", "ABC123456", "9123456")]
    db.add_all(students)
    db.commit()
    assert find_student_by_roll(db, "00123456").id == students[0].id
    for roll in ("123456", "12345?", "?0123456", ""):
        assert find_student_by_roll(db, roll) is None


def make_exam(db, key=None, grace=None):
    layout = OmrLayout(slug=uuid4().hex, name="Safety", total_questions=2, options="ABCDE", config_json="{}")
    exam = Exam(name="Safety", exam_date=date.today(), exam_type="Unit Test", layout=layout,
                answer_key_json=json.dumps({"1": "A", "2": "E"} if key is None else key),
                grace_questions_json=json.dumps(grace or []), correct_marks=4, wrong_marks=-1,
                unattempted_marks=0, status="draft")
    sheet = ExamSheet(exam=exam, filename="scan.png", stored_path="scan.png", status="uploaded")
    db.add(exam)
    db.commit()
    return exam, sheet


def test_incomplete_key_does_not_change_existing_results(db):
    exam, sheet = make_exam(db, key={"1": "A"})
    sheet.raw_score = 99
    with pytest.raises(ValueError, match="Complete the answer key"):
        score_sheet(db, exam, sheet, {"1": "A", "2": "B"}, "123")
    assert sheet.raw_score == 99
    assert sheet.answers_json == "{}"


def test_grace_is_included_in_maximum_and_reports(db):
    exam, sheet = make_exam(db, key={"1": "A"}, grace=[2])
    student = Student(roll_no="00123456", name="Student")
    db.add(student)
    db.commit()
    score_sheet(db, exam, sheet, {"1": "A", "2": ""}, student.roll_no)
    db.commit()
    assert (sheet.raw_score, sheet.max_score, sheet.right_count) == (8, 8, 2)
    assert build_analytics(exam)["results"][0]["percentage"] == 100


def test_unknown_answer_is_invalid_and_e_is_supported(db):
    exam, sheet = make_exam(db)
    score_sheet(db, exam, sheet, {"1": "Z", "2": "E"}, "1?3")
    assert (sheet.invalid_count, sheet.right_count, sheet.raw_score) == (1, 1, 3)
    assert sheet.status == "unmatched" and sheet.student_id is None
    assert "ambiguous" in sheet.error_message


def test_manual_assignment_is_preserved(db):
    exam, sheet = make_exam(db)
    student = Student(roll_no="123456", name="Manual")
    db.add(student)
    db.flush()
    sheet.student_id, sheet.assigned_manually = student.id, True
    assert bind_sheet_student(db, exam, sheet, "1?3", scored=True)
    assert sheet.student_id == student.id and sheet.status == "evaluated"


def test_new_complete_roll_conflict_requires_a_fresh_manual_confirmation(db):
    exam,sheet=make_exam(db)
    student=Student(roll_no='2680077',name='Manual');db.add(student);db.flush()
    sheet.student_id=student.id;sheet.assigned_manually=True
    score_sheet(db,exam,sheet,{'1':'A','2':'E'},'2689977',alignment={'reliable':True})
    assert sheet.raw_score==8 and sheet.student_id==student.id
    assert sheet.status=='unmatched' and '2689977' in sheet.error_message and '2680077' in sheet.error_message
    assert build_analytics(exam)['appeared']==0
    meta=json.loads(sheet.alignment_json)
    assert meta['roll_review']['status']=='pending'
    meta['manual_roll_confirmation']={'student_id':student.id,'detected_roll':'2689977'}
    sheet.alignment_json=json.dumps(meta)
    score_sheet(db,exam,sheet,{'1':'A','2':'E'},'2689977',alignment={'reliable':True})
    assert sheet.status=='evaluated' and 'roll_review' not in json.loads(sheet.alignment_json)
    score_sheet(db,exam,sheet,{'1':'A','2':'E'},'2689978',alignment={'reliable':True})
    assert sheet.status=='unmatched'


@pytest.mark.parametrize("key", [{"0": "A"}, {"3": "A"}, {"01": "A"}, {"1": "AB"}, {"1": "Z"}])
def test_rejects_invalid_key(key):
    with pytest.raises(ValueError):
        validate_key(key, SimpleNamespace(total_questions=2, options="ABCDE"))


@pytest.mark.parametrize("value", ["1,bad", "0", "3", "1-999999999", "1-2-3", [1, 3]])
def test_rejects_invalid_grace(value):
    with pytest.raises(ValueError):
        parse_question_numbers(value, max_question=2)


@pytest.mark.parametrize("marks", [(0, -1, 0), (4, 5, 0), (4, -1, 5), (float('nan'), -1, 0)])
def test_rejects_invalid_marking(marks):
    with pytest.raises(ValueError):
        validate_marking(*marks)


def test_key_text_does_not_discard_invalid_characters():
    assert parse_key_text("a b\nE", "ABCDE") == {"1": "A", "2": "B", "3": "E"}
    assert parse_key_text("question,answer\n1,E", "ABCDE") == {"1": "E"}
    for text in ("ABZCD", "answer is ABCD", "1,A\n1,B", "1,A,extra"):
        with pytest.raises(ValueError):
            parse_key_text(text, "ABCDE")


@pytest.mark.parametrize('text',['A GG E','AGGE','question,answer\n1,A\n2,gg\n3,E'])
def test_gg_is_one_grace_entry_in_key_text(text):
    assert parse_key_text(text,'ABCDE')=={'1':'A','2':'GG','3':'E'}


@pytest.mark.parametrize('marked',['','A','MULTI'])
def test_gg_awards_full_marks_for_any_response(db,marked):
    exam,sheet=make_exam(db,key={'1':'GG','2':'E'})
    student=Student(roll_no=uuid4().hex,name='Grace');db.add(student);db.flush()
    score_sheet(db,exam,sheet,{'1':marked,'2':'E'},student.roll_no)
    assert (sheet.raw_score,sheet.right_count,sheet.wrong_count,sheet.left_count,sheet.invalid_count)==(8,2,0,0,0)
    assert json.loads(exam.answer_key_json)['1']=='GG'


def test_gg_import_and_replacement_do_not_leave_sticky_grace(api_exam):
    client,prefix,_=api_exam
    response=client.post(prefix+'/answer-key/upload',files={'file':('key.csv',b'question,answer\n1,A\n2,gg\n','text/csv')})
    assert response.status_code==200,response.text
    assert response.json()['answer_key']=={'1':'A','2':'GG'} and response.json()['grace_questions']==[2]
    assert client.put(prefix+'/grace',json={'questions':[2]}).json()['grace_questions']==[2]
    replaced=client.put(prefix+'/answer-key',json={'answer_key':{'1':'A','2':'E'}})
    assert replaced.status_code==200 and replaced.json()['grace_questions']==[]
    assert client.put(prefix+'/grace',json={'questions':[1]}).status_code==200
    assert client.put(prefix+'/answer-key',json={'key_string':'A GG'}).json()['grace_questions']==[1,2]
    assert client.put(prefix+'/answer-key',json={'key_string':'AE'}).json()['grace_questions']==[1]


def test_subject_ranges_are_validated():
    for maps in ([dict(subject_id=1, start_q=0, end_q=2)],
                 [dict(subject_id=99, start_q=1, end_q=2)],
                 [dict(subject_id=1, start_q=1, end_q=2), dict(subject_id=2, start_q=2, end_q=2)]):
        with pytest.raises(ValueError):
            validate_subject_maps(maps, 2, {1, 2})


@pytest.fixture
def api_exam():
    client = TestClient(app)
    layout = client.post('/api/layouts/design', json={"name": uuid4().hex, "total_questions": 2, "columns": 1, "options": "ABCDE"}).json()
    payload = dict(name=uuid4().hex, exam_date="2026-11-28", layout_id=layout['id'])
    response = client.post_exam(json=payload)
    assert response.status_code == 200, response.text
    prefix = f"/api/exams/{response.json()['id']}"
    yield client, prefix, payload
    client.delete(prefix)
    client.delete(f"/api/layouts/{layout['id']}")


def test_api_blocks_incomplete_key_and_empty_evaluation(api_exam):
    client, prefix, _ = api_exam
    assert client.put(prefix+'/answer-key', json={"key_string": "A"}).status_code == 200
    assert client.post(prefix+'/evaluate').status_code == 400
    assert client.put(prefix+'/answer-key', json={"key_string": "AE"}).status_code == 200
    assert client.post(prefix+'/evaluate').status_code == 400
    assert client.post(prefix+'/publish').status_code == 400
    assert client.get(prefix).json()['status'] == 'draft'
    for key in ("AZ", "AEX", "Answer: AE"):
        assert client.put(prefix+'/answer-key', json={"key_string": key}).status_code == 400
    assert client.get(prefix).json()['answer_key'] == {"1": "A", "2": "E"}


def test_api_validates_grace_and_ranges(api_exam):
    client, prefix, payload = api_exam
    assert client.put(prefix+'/grace', json={"questions": "1-999999999"}).status_code == 400
    assert client.put(prefix, json={**payload, 'subject_maps': [dict(subject_id=999999, start_q=1, end_q=2)]}).status_code == 400
    assert client.put(prefix+'/answer-key', json={"key_string": "A"}).status_code == 200
    assert client.put(prefix+'/grace', json={"questions": [2]}).status_code == 200


def test_assignment_confirms_roll_conflict_but_not_ambiguous_orientation(api_exam):
    from app.database import SessionLocal
    client,prefix,_=api_exam
    student=client.post('/api/students',json={'roll_no':uuid4().hex,'name':'Confirm review'}).json()
    with SessionLocal() as db:
        sheet=ExamSheet(exam_id=int(prefix.rsplit('/',1)[1]),filename='review.png',stored_path='',
            detected_roll='2689977',status='unmatched',answers_json='{"1":"A","2":"E"}',
            alignment_json=json.dumps({'reliable':True,'roll_review':{'status':'pending'}}))
        db.add(sheet);db.commit();sid=sheet.id
    try:
        response=client.put(prefix+f'/sheets/{sid}/assign',json={'student_id':student['id']})
        assert response.status_code==200 and response.json()['status']=='evaluated'
        with SessionLocal() as db:
            row=db.get(ExamSheet,sid);meta=json.loads(row.alignment_json)
            assert meta['manual_roll_confirmation']=={'student_id':student['id'],'detected_roll':'2689977'}
            assert 'roll_review' not in meta
            row.alignment_json=json.dumps({'reliable':False,'orientation_confident':False,'orientation_note':'Page orientation needs review'})
            db.commit()
        response=client.put(prefix+f'/sheets/{sid}/assign',json={'student_id':student['id']})
        assert response.json()['status']=='unmatched' and 'orientation' in response.json()['error_message']
    finally:client.delete('/api/students/'+str(student['id']))


def test_unaligned_image_cannot_be_scored():
    layout = gyana_vikash_180()
    blank = np.full((layout['page_height'], layout['page_width'], 3), 255, dtype=np.uint8)
    with pytest.raises(OMRAlignmentError):
        align_sheet(blank, layout)


def test_api_all_failed_sheets_remain_draft(api_exam):
    client, prefix, _ = api_exam
    client.put(prefix+'/answer-key', json={"key_string": "AE"})
    blank = np.full((200, 150, 3), 255, dtype=np.uint8)
    _, encoded = cv2.imencode('.png', blank)
    uploaded = client.post(prefix+'/sheets', files=[('files', ('blank.png', encoded.tobytes(), 'image/png'))])
    assert uploaded.json()[0]['status'] == 'error'
    key_upload = client.post(prefix+'/answer-key/upload', files={'file': ('blank.png', encoded.tobytes(), 'image/png')})
    assert key_upload.status_code == 400
    response = client.post(prefix+'/evaluate')
    assert response.status_code == 200, response.text
    assert response.json()['evaluated'] == 0 and len(response.json()['errors']) == 1
    assert client.get(prefix).json()['status'] == 'draft'
    assert client.post(prefix+'/publish').status_code == 400


def test_evaluation_progress_counts_failures_and_is_private(api_exam, monkeypatch):
    from fastapi.testclient import TestClient as RawClient
    from app.database import SessionLocal
    from app.routers import exams

    client, prefix, _ = api_exam
    exam_id = int(prefix.rsplit("/", 1)[1])
    assert client.put(prefix + "/answer-key", json={"key_string": "AE"}).status_code == 200
    with SessionLocal() as db:
        sheets = [ExamSheet(exam_id=exam_id, filename=name, stored_path=name, status="uploaded")
                  for name in ("first.png", "second.png")]
        db.add_all(sheets)
        db.commit()
        ids = [sheet.id for sheet in sheets]

    username = uuid4().hex
    other_user = client.post("/api/users", json={"username": username, "password": "pass123", "role": "admin"}).json()
    other = RawClient(app)
    auth = other.post("/api/auth/login", json={"username": username, "password": "pass123"})
    assert auth.status_code == 200
    other.headers["Authorization"] = "Bearer " + auth.json()["token"]

    job = uuid4()
    progress_url = f"{prefix}/evaluate/progress/{job}"
    paused = Event()
    release = Event()
    def read_image(path):
        if path == "second.png":
            paused.set()
            release.wait(timeout=15)
        raise ValueError(f"{path} could not be read")

    monkeypatch.setattr(exams, "load_image", read_image)
    try:
        assert client.get(progress_url).json() is None
        assert RawClient(app).get(progress_url).status_code == 401
        with ThreadPoolExecutor(max_workers=1) as pool:
            request = pool.submit(client.post, f"{prefix}/evaluate?progress_id={job}", json={"ids": ids})
            try:
                assert paused.wait(timeout=10)
                response = client.get(progress_url)
                assert response.json() == {"completed": 1, "total": 2}
                assert response.headers["cache-control"] == "no-store"
                assert other.get(progress_url).json() is None
                assert client.get(f"/api/exams/{exam_id + 1}/evaluate/progress/{job}").json() is None
                assert client.post(f"{prefix}/evaluate?progress_id={job}", json={"ids": ids}).status_code == 409
            finally:
                release.set()
            finished = request.result(timeout=10)
        assert finished.status_code == 200
        assert finished.json() == {"evaluated": 0, "errors": [
            {"sheet_id": ids[0], "error": "first.png could not be read"},
            {"sheet_id": ids[1], "error": "second.png could not be read"},
        ]}
        assert client.get(progress_url).json() is None
        assert client.post(f"{prefix}/evaluate?progress_id={job}", json={"ids": []}).status_code == 400
        assert client.get(progress_url).json() is None
    finally:
        client.delete(f"/api/users/{other_user['id']}")


def test_publish_requires_confirmed_unique_students(api_exam):
    client, prefix, _ = api_exam
    client.put(prefix+'/answer-key', json={"key_string": "AE"})
    student = client.post('/api/students', json={"roll_no": uuid4().hex, "name": "Confirmed"}).json()
    try:
        sheet = client.post(prefix+'/sample-sheet', data={"roll": "12345678"}).json()
        assert client.post(prefix+'/evaluate').json()['evaluated'] == 1
        assert client.get(prefix+'/results').json()['appeared'] == 0
        assert client.post(prefix+'/publish').status_code == 400
        client.put(prefix+f"/sheets/{sheet['id']}/assign", json={"student_id": student['id']})
        assert client.post(prefix+'/publish').status_code == 200
        client.put(prefix+'/answer-key', json={"key_string": "EA"})
        assert client.get(prefix).json()['status'] == 'evaluated'
        assert client.put(prefix+'/answer-key', json={"key_string": "A"}).status_code == 400
        assert client.post(prefix+'/publish').status_code == 200
        duplicate = client.post(prefix+'/sample-sheet', data={"roll": "12345678"}).json()
        assert client.get(prefix).json()['status'] != 'published'
        client.post(prefix+'/evaluate')
        client.put(prefix+f"/sheets/{duplicate['id']}/assign", json={"student_id": student['id']})
        report = client.get(prefix+'/results').json()
        assert report['appeared'] == 0 and report['excluded_sheets'] == 2
        assert client.post(prefix+'/publish').status_code == 400
    finally:
        client.delete('/api/students/'+str(student['id']))


def test_backend_enforces_view_edit_delete_permissions(api_exam):
    from fastapi.testclient import TestClient as RawClient
    client, prefix, _ = api_exam
    username = uuid4().hex
    user = client.post('/api/users', json={"username": username, "password": "pass123", "role": "user"}).json()
    matrix = client.get('/api/settings').json()['role_permissions']
    original = json.loads(json.dumps(matrix))
    matrix['user'] = {tab: ['view'] for tab in matrix['user']}
    client.put('/api/settings', json={'role_permissions': matrix})
    raw = RawClient(app)
    token = raw.post('/api/auth/login', json={'username': username, 'password': 'pass123'}).json()['token']
    raw.headers['Authorization'] = 'Bearer '+token
    try:
        assert raw.get('/api/students').status_code == 200
        for path, payload in [('/api/students', {'roll_no': '123456', 'name': 'Forbidden'}),
                              ('/api/subjects', {'name': 'Forbidden'}),
                              ('/api/layouts/design', {'name': 'Forbidden'}),
                              ('/api/exams', {'name': 'Forbidden'})]:
            assert raw.post(path, json=payload).status_code == 403
        for path in (prefix, '/api/students/999999', '/api/subjects/999999', '/api/layouts/999999'):
            assert raw.delete(path).status_code == 403
        assert raw.put('/api/subjects/999999', json={'name': 'Forbidden'}).status_code == 403
        assert raw.put(prefix+'/answer-key', json={'key_string': 'AE'}).status_code == 403
        assert raw.post(prefix+'/sheets/bulk-delete', json={'ids': []}).status_code == 403
        assert raw.post(prefix+'/publish').status_code == 403
        matrix['user'] = {tab: [] for tab in matrix['user']}
        client.put('/api/settings', json={'role_permissions': matrix})
        assert raw.get('/api/students').status_code == 403
        assert raw.get(prefix+'/results').status_code == 403
    finally:
        client.put('/api/settings', json={'role_permissions': original})
        client.delete('/api/users/'+str(user['id']))


def test_last_admin_cannot_be_deactivated():
    client = TestClient(app)
    admin = client.get('/api/auth/me').json()
    with SessionLocal() as db:
        other_admins = db.query(AppUser).filter(
            AppUser.role == 'admin', AppUser.id != admin['id'], AppUser.is_active.is_(True)
        ).all()
        other_admin_ids = [row.id for row in other_admins]
        for row in other_admins:
            row.is_active = False
        db.commit()
    try:
        response = client.put('/api/users/'+str(admin['id']), json={
            'username': admin['username'], 'role': 'admin', 'is_active': False,
        })
        assert response.status_code == 400
        assert client.get('/api/auth/me').status_code == 200
    finally:
        with SessionLocal() as db:
            for row in db.query(AppUser).filter(AppUser.id.in_(other_admin_ids)).all():
                row.is_active = True
            db.commit()
