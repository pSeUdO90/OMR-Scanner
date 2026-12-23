from uuid import uuid4
from pathlib import Path
import json
from app.main import app
from app.database import SessionLocal
from app.syllabus_models import ExamSyllabus, Curriculum
from conftest import TestClient


def make_layout(client):
    cases=json.loads((Path(__file__).resolve().parents[2]/'frontend/tests/layout-cases.json').read_text())
    result=client.post('/api/layouts/studio',json={'name':uuid4().hex,'total_questions':2,'options':'ABCD','blocks':cases[0]['blocks']})
    assert result.status_code==200,result.text
    return result.json()


def test_exam_syllabus_required_stored_and_safe_to_change():
    client=TestClient(app)
    name='Selection '+uuid4().hex
    curricula=[]
    for suffix in ['A','B']:
        response=client.post('/api/syllabus/curricula',json={'name':name+suffix,'version':'2026'})
        assert response.status_code==200,response.text
        curricula.append(response.json()['id'])
    layout=make_layout(client)
    payload={'name':name,'exam_date':'2026-12-14','layout_id':layout['id']}
    for value in ['missing',None,0,'1']:
        invalid=dict(payload)
        if value!='missing':invalid['syllabus_id']=value
        assert client.post('/api/exams',json=invalid).status_code==422
    assert client.post('/api/exams',json={**payload,'syllabus_id':99999999}).status_code==400
    with SessionLocal() as db:
        db.get(Curriculum,curricula[1]).archived=True;db.commit()
    assert client.post('/api/exams',json={**payload,'syllabus_id':curricula[1]}).status_code==400
    with SessionLocal() as db:
        db.get(Curriculum,curricula[1]).archived=False;db.commit()
    result=client.post('/api/exams',json={**payload,'syllabus_id':curricula[0]})
    assert result.status_code==200,result.text
    exam=result.json();eid=exam['id']
    assert exam['syllabus_id']==curricula[0]
    mapping=client.get(f'/api/exams/{eid}/question-mapping').json()
    assert mapping['curriculum_id']==curricula[0] and mapping['revision']==0
    subject=client.post('/api/subjects',json={'name':uuid4().hex,'code':'QA'}).json()
    node=client.post(f'/api/syllabus/curricula/{curricula[0]}/nodes',json={'subject_id':subject['id'],'name':'Chapter'}).json()
    tags={'curriculum_id':curricula[0],'expected_revision':0,'questions':[{'question_no':1,'concept_ids':[node['id']],'primary_concept_id':node['id']}]}
    # Assign a subject range so the mapped concept belongs to Q1.
    edit={**payload,'syllabus_id':curricula[0],'subject_maps':[{'subject_id':subject['id'],'start_q':1,'end_q':layout['total_questions']}]}
    assert client.put(f'/api/exams/{eid}',json=edit).status_code==200
    saved=client.put(f'/api/exams/{eid}/question-mapping',json=tags)
    assert saved.status_code==200,saved.text
    assert client.put(f'/api/exams/{eid}',json={**edit,'syllabus_id':curricula[1]}).status_code==409
    assert client.get(f'/api/exams/{eid}').json()['syllabus_id']==curricula[0]
    assert client.put(f'/api/exams/{eid}',json={**edit,'syllabus_id':None}).status_code==400
    template=client.post('/api/exam-templates',json={'name':name,'config':{'layout_id':layout['id'],'syllabus_id':curricula[0]}})
    assert template.status_code==200,template.text
    assert template.json()['config']['syllabus_id']==curricula[0]
    assert client.delete(f'/api/exam-templates/{template.json()["id"]}').status_code==200
    with SessionLocal() as db:
        db.query(ExamSyllabus).filter_by(exam_id=eid).delete()
        db.commit()
    assert client.delete(f'/api/exams/{eid}').status_code==200


def test_legacy_exam_without_selection_is_readable_and_editable():
    client=TestClient(app)
    cid=client.post('/api/syllabus/curricula',json={'name':uuid4().hex,'version':'2026'}).json()['id']
    layout=make_layout(client)
    payload={'name':'Legacy '+uuid4().hex,'exam_date':'2026-12-14','layout_id':layout['id']}
    response=client.post('/api/exams',json={**payload,'syllabus_id':cid})
    assert response.status_code==200,response.text
    eid=response.json()['id']
    with SessionLocal() as db:
        db.delete(db.get(ExamSyllabus,eid));db.commit()
    assert client.get(f'/api/exams/{eid}').json()['syllabus_id'] is None
    assert client.put(f'/api/exams/{eid}',json=payload).status_code==200
    assert client.put(f'/api/exams/{eid}',json={**payload,'syllabus_id':cid}).json()['syllabus_id']==cid
    assert client.delete(f'/api/exams/{eid}').status_code==200
