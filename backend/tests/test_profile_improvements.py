import json
from datetime import date,timedelta
from io import BytesIO
import pytest
from openpyxl import load_workbook
from test_syllabus import setup_library,make_student_and_results,save
from app.database import SessionLocal
from app.models import Exam,Student,AppUser
from app.profile_models import StudentGoal,ConceptLearningState,QuestionReflection,CohortSnapshot,record_cohort
from app.profile_analytics import benchmark,interval
from app.permissions import default_permissions
from app.security import create_session,hash_password
from fastapi.testclient import TestClient
from app.main import app

def test_ties_small_cohorts_and_accuracy_uncertainty():
    result=benchmark(20,[10,20,20]);assert (result['rank'],result['ties'],result['percentile'])==(1,2,66.7)
    assert benchmark(20,[10,20])['percentile'] is None
    assert benchmark(1,[])['rank'] is None
    assert interval(2,2)[0]<interval(20,20)[0]
    assert interval(0,0) is None

def test_mapping_readiness_excludes_grace_and_is_score_neutral(setup_library):
    client,c,subjects,nodes,exams=setup_library;eid=exams[0]
    with SessionLocal() as db:
        exam=db.get(Exam,eid);exam.answer_key_json='{"1":"A","2":"GG"}';before=exam.correct_marks;db.commit()
    assert save(client,c['id'],eid,0,[{'question_no':1,'concept_ids':[nodes[2]['id']]}]).status_code==200
    doc=client.get(f'/api/exams/{eid}/question-mapping').json()
    assert (doc['eligible_questions'],doc['mapped_eligible'],doc['grace_questions'])==(1,1,[2])
    readiness=client.get('/api/exams/mapping/readiness');assert readiness.status_code==200,readiness.text
    assert next(r for r in readiness.json() if r['exam_id']==eid)['mapped_eligible']==1
    with SessionLocal() as db:assert db.get(Exam,eid).correct_marks==before

def test_valid_accuracy_teaching_states_goals_and_linked_evidence(setup_library):
    client,c,subjects,nodes,exams=setup_library
    sid,_=make_student_and_results(client,subjects,exams,[['R','I'],['W','L']])
    try:
        for eid in exams:
            assert save(client,c['id'],eid,0,[{'question_no':1,'concept_ids':[nodes[2]['id']]},{'question_no':2,'concept_ids':[nodes[2]['id'],nodes[5]['id']]}]).status_code==200
        response=client.put(f'/api/students/{sid}/performance/goal',json={'target_percentage':70,'subject_targets':{str(subjects[0]['id']):80}});assert response.status_code==200,response.text
        response=client.put(f'/api/students/{sid}/performance/concepts/{nodes[2]["id"]}',json={'teaching_status':'not_taught','importance':3});assert response.status_code==200,response.text
        data=client.get(f'/api/students/{sid}/performance').json()
        assert data['overall']['accuracy']==33.33 and data['analytics']['valid_accuracy']==50
        assert data['analytics']['mapping_percentage']==100
        assert data['analytics']['goals']['target_percentage']==70
        topic=next(t for t in data['topics'] if t['id']==nodes[2]['id'])
        assert topic['learning_status']=='Not taught' and topic['linked']['total']==2 and topic['direct']['total']==2
        assert data['history'][0]['target_score']==5.6
        assert not data['analytics']['revision_priorities']
        assert client.put(f'/api/students/{sid}/performance/goal',json={'target_percentage':101}).status_code==422
        assert client.put(f'/api/students/{sid}/performance/goal',json={'subject_targets':{'999999':80}}).status_code==400
        assert client.get(f'/api/students/{sid}/performance?cohort=unknown').status_code==422
    finally:
        assert client.delete(f'/api/students/{sid}').status_code==409
        for eid in exams: assert client.delete(f'/api/exams/{eid}').status_code==200
        assert client.delete(f'/api/students/{sid}').status_code==200
    with SessionLocal() as db:
        assert db.query(StudentGoal).filter_by(student_id=sid).count()==0
        assert db.query(ConceptLearningState).filter_by(student_id=sid).count()==0

def test_reflections_paginate_filter_export_and_never_change_scores(setup_library):
    client,c,subjects,nodes,exams=setup_library
    sid,_=make_student_and_results(client,subjects,exams,[['W','I'],['R','L']])
    try:
        before=client.get(f'/api/students/{sid}/performance').json()['score']
        body={'reason':'calculation','confidence':'unsure','note':'=Teacher-confirmed calculation slip'}
        url=f'/api/students/{sid}/performance/questions/{exams[0]}/1/reflection'
        assert client.put(url,json=body).status_code==200
        wrong=client.get(f'/api/students/{sid}/performance/questions?outcome=W&exam_id={exams[0]}').json()
        assert wrong['total']==1 and wrong['questions'][0]['reflection']==body
        assert client.put(f'/api/students/{sid}/performance/questions/{exams[0]}/999/reflection',json=body).status_code==400
        assert client.put(url,json={**body,'reason':'inferred_IQ'}).status_code==422
        assert client.get(f'/api/students/{sid}/performance').json()['score']==before
        result=client.get(f'/api/students/{sid}/performance.xlsx?cohort=class');assert result.status_code==200,result.text
        wb=load_workbook(BytesIO(result.content));assert {'Summary','Exam history','Question review','Revision plan','Learning status'}.issubset(wb.sheetnames)
        cell=wb['Question review']['G2'];assert cell.value==body['note'] and cell.data_type=='s';wb.close()
    finally:
        assert client.delete(f'/api/students/{sid}').status_code==409
        for eid in exams: assert client.delete(f'/api/exams/{eid}').status_code==200
        assert client.delete(f'/api/students/{sid}').status_code==200
    with SessionLocal() as db:assert db.query(QuestionReflection).filter_by(student_id=sid).count()==0

def test_comparable_trends_need_six_and_split_marking_rules(setup_library):
    client,c,subjects,nodes,exams=setup_library;extra=[]
    with SessionLocal() as db:layout=db.get(Exam,exams[0]).layout_id
    for i in range(4):
        result=client.post('/api/exams',json={'name':f'Trend QA {i}','exam_date':f'2026-12-{i+7:02d}','exam_type':'Mock','layout_id':layout,'syllabus_id':c['id']})
        assert result.status_code==200,result.text
        extra.append(result.json()['id'])
    sid,_=make_student_and_results(client,subjects,exams+extra,[['W','W']]*3+[['R','R']]*3)
    try:
        data=client.get(f'/api/students/{sid}/performance').json();groups=data['analytics']['trends']
        assert len(groups)==1 and groups[0]['change_points']==125
        with SessionLocal() as db:
            db.get(Exam,extra[-1]).wrong_marks=-2;db.commit()
        groups=client.get(f'/api/students/{sid}/performance').json()['analytics']['trends']
        assert sorted(g['tests'] for g in groups)==[1,5] and all(g['change_points'] is None for g in groups)
    finally:
        client.delete(f'/api/students/{sid}')
        for eid in extra:client.delete(f'/api/exams/{eid}')

def test_cohort_snapshots_preserve_membership_and_small_group_labels(setup_library):
    client,c,subjects,nodes,exams=setup_library;ids=[]
    try:
        for responses in [['R','R'],['R','W'],['W','W']]:
            sid,sheets=make_student_and_results(client,subjects,exams[:1],[responses]);ids.append(sid)
            with SessionLocal() as db:
                from app.models import ExamSheet
                s=db.get(Student,sid);s.class_name='12';s.section='A';s.session='2026-27';db.flush()
                record_cohort(db,db.get(ExamSheet,sheets[0]));db.commit()
        with SessionLocal() as db:
            db.get(Student,ids[1]).section='B';db.commit()
        data=client.get(f'/api/students/{ids[0]}/performance?cohort=section').json()
        compare=data['history'][0]['comparison']
        assert compare['size']==3 and compare['rank']==1 and compare['percentile']==83.3
        assert compare['membership_basis']=='Enrolment captured at evaluation'
    finally:
        for sid in ids:client.delete(f'/api/students/{sid}')

def test_repeated_direct_difficulties_create_priorities_without_parent_duplicates(setup_library):
    client,c,subjects,nodes,exams=setup_library
    sid,_=make_student_and_results(client,subjects,exams,[['W','R'],['W','R']])
    try:
        for eid in exams:assert save(client,c['id'],eid,0,[{'question_no':1,'concept_ids':[nodes[2]['id']]}]).status_code==200
        data=client.get(f'/api/students/{sid}/performance').json()
        assert [p['node_id'] for p in data['analytics']['revision_priorities']]==[nodes[2]['id']]
        assert data['analytics']['marks_recovery'][0]['wrong_to_correct_gain']==5
    finally:client.delete(f'/api/students/{sid}')

def test_read_only_student_role_cannot_save_learning_metadata(setup_library):
    client,c,subjects,nodes,exams=setup_library
    sid,_=make_student_and_results(client,subjects,exams[:1],[['R','W']])
    with SessionLocal() as db:
        from uuid import uuid4
        user=AppUser(username='profile-view-'+uuid4().hex,password_hash=hash_password('test'),role='user',is_active=True)
        db.add(user);db.flush();uid=user.id;token=create_session(db,user)
        from app.settings_store import get_settings
        settings=get_settings(db);before=settings.role_permissions_json;p=default_permissions();p['user']['students']=['view'];settings.role_permissions_json=json.dumps(p);db.commit()
    try:
        viewer=TestClient(app,headers={'Authorization':'Bearer '+token})
        assert viewer.get(f'/api/students/{sid}/performance').status_code==200
        assert viewer.put(f'/api/students/{sid}/performance/goal',json={'target_percentage':70}).status_code==403
        assert viewer.put(f'/api/students/{sid}/performance/concepts/{nodes[2]["id"]}',json={'teaching_status':'taught'}).status_code==403
    finally:
        with SessionLocal() as db:
            settings=get_settings(db);settings.role_permissions_json=before;db.delete(db.get(AppUser,uid));db.commit()
        client.delete(f'/api/students/{sid}')
