from uuid import uuid4
from conftest import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import AppUser,Exam
from app.teacher_models import Teacher
from app.security import hash_password
from app import online_tagging
from test_exam_syllabus_selection import make_layout

def fixture():
    client=TestClient(app);subject=client.post('/api/subjects',json={'name':'Allot '+uuid4().hex[:8]}).json()
    curriculum=client.post('/api/syllabus/curricula',json={'name':'Allot syllabus '+uuid4().hex[:8],'version':'2026'}).json()
    with SessionLocal() as db:
        email=uuid4().hex+'@example.org';user=AppUser(username=email,display_name='Physics teacher',password_hash=hash_password('test-password'),role='teacher',teacher_subject_id=subject['id'],is_active=True)
        db.add(user);db.flush();teacher=Teacher(name='Physics teacher',email=email,phone='9876543210',user_id=user.id,subject_id=subject['id'],is_active=True);db.add(teacher);db.commit();tid=teacher.id
    body={'name':'Allot exam','exam_date':'2026-12-14','layout_id':make_layout(client)['id'],'syllabus_id':curriculum['id'],'subject_maps':[{'subject_id':subject['id'],'start_q':1,'end_q':2}],'teacher_ids':[tid]}
    return client,body,tid,email

def test_allotment_survives_edit_and_exports_only_assigned_email(monkeypatch):
    client,body,tid,email=fixture();response=client.post('/api/exams',json=body);assert response.status_code==200,response.text
    exam=response.json();assert exam['teacher_ids']==[tid];assert exam['tagging_status'][0]['status']=='incomplete'
    with SessionLocal() as db:
        row=next(e for e in online_tagging.build_catalog(db)['exams'] if e['id']==exam['id'])
        assert row['assigned_teacher_emails']==[email]
    monkeypatch.setattr(online_tagging,'fetch_tagging_status',lambda:{f"{exam['id']}:{body['syllabus_id']}":[1,2]})
    status=client.get(f"/api/exams/{exam['id']}/tagging-status").json()['teachers'][0]
    assert status['status']=='complete' and status['tagged']==2
    edited=client.put(f"/api/exams/{exam['id']}",json={k:v for k,v in body.items() if k!='teacher_ids'})
    assert edited.status_code==200,edited.text
    assert edited.json()['teacher_ids']==[tid]
    cleared=client.put(f"/api/exams/{exam['id']}",json={**body,'teacher_ids':[]});assert cleared.json()['teacher_ids']==[]

def test_invalid_and_wrong_subject_assignments_rejected():
    client,body,tid,email=fixture()
    assert client.post('/api/exams',json={**body,'teacher_ids':[999999]}).status_code==400
    assert client.post('/api/exams',json={**body,'teacher_ids':[tid,tid]}).status_code==400
    with SessionLocal() as db:
        t=db.get(Teacher,tid);t.is_active=False;db.commit()
    assert client.post('/api/exams',json=body).status_code==400
