import json
from io import BytesIO
from uuid import uuid4
from pathlib import Path
from openpyxl import Workbook
from conftest import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import Exam,Student,AppUser
from app.academic import seed_existing,AcademicClass,AcademicSection
from app.syllabus_models import SyllabusNode,MappingAudit,ExamSyllabus,StudyAction

def tag():return uuid4().hex[:10]
def group(client):
    row=client.post('/api/classes',json={'name':'Class '+tag()});assert row.status_code==200,row.text
    item=row.json();assert client.post(f'/api/classes/{item["id"]}/sections',json={'name':'A'}).status_code==200
    return item
def curriculum(client):
    result=client.post('/api/syllabus/curricula',json={'name':'Unused '+tag(),'class_name':'11','version':'QA'});assert result.status_code==200,result.text
    return result.json()['id']
def exam(client,group=None):
    blocks=json.loads((Path(__file__).resolve().parents[2]/'frontend/tests/layout-cases.json').read_text(encoding='utf-8'))[0]['blocks']
    layout=client.post('/api/layouts/studio',json={'name':'Workflow sheet '+tag(),'total_questions':2,'options':'ABCD','blocks':blocks}).json()
    result=client.post('/api/exams',json={'name':'Workflow '+tag(),'exam_date':'2026-12-09','layout_id':layout['id'],
        'class_name':group['name'] if group else '', 'section':'A' if group else ''})
    assert result.status_code==200,result.text
    return result.json()

def test_registry_rejects_unknown_classes_and_wrong_sections():
    client=TestClient(app);one=group(client);two=group(client)
    assert client.post(f'/api/classes/{two["id"]}/sections',json={'name':'B'}).status_code==200
    base={'roll_no':tag(),'name':'Registry QA','class_name':'Unknown '+tag(),'section':'A'}
    assert client.post('/api/students',json=base).status_code==400
    base.update(class_name=one['name'],section='B')
    assert client.post('/api/students',json=base).status_code==400
    base['section']='A';response=client.post('/api/students',json=base);assert response.status_code==200,response.text
    assert client.delete(f'/api/classes/{one["id"]}').status_code==409
    sections=client.get('/api/students/options').json()['by_class'][one['name']]['sections'];assert sections==['A']

def test_legacy_classes_seed_without_rewriting_student_records():
    roll=tag();name='Legacy '+tag()
    with SessionLocal() as db:
        row=Student(roll_no=roll,name='Legacy learner',class_name=name,section='B');db.add(row);db.commit();saved=(row.id,row.class_name,row.section)
        seed_existing(db);seed_existing(db)
        current=db.get(Student,saved[0]);assert (current.id,current.class_name,current.section)==saved
        registered=db.query(AcademicClass).filter_by(name=name).one()
        assert db.query(AcademicSection).filter_by(class_id=registered.id).count()==1

def test_invalid_student_import_does_not_partially_save():
    client=TestClient(app);known=group(client);roll=tag()
    workbook=Workbook();sheet=workbook.active;sheet.append(['Roll no','Student Name','Gender','Class','Section','Session'])
    sheet.append([roll,'Valid row','M',known['name'],'A','2026-27']);sheet.append([tag(),'Invalid row','F','Unregistered '+tag(),'A','2026-27'])
    data=BytesIO();workbook.save(data)
    result=client.post('/api/students/import',files={'file':('students.xlsx',data.getvalue(),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})
    assert result.status_code==400,result.text
    with SessionLocal() as db:assert db.query(Student).filter_by(roll_no=roll).first() is None

def test_templates_reuse_only_configuration_and_do_not_change_exams():
    client=TestClient(app);known=group(client);source=exam(client,known)
    config={key:source[key] for key in ['exam_type','duration_minutes','correct_marks','wrong_marks','unattempted_marks','layout_id','class_name','section','batch']}
    config['subject_maps']=[{key:row[key] for key in ['subject_id','start_q','end_q']} for row in source['subject_maps']]
    body={'name':'Template '+tag(),'description':'QA settings','config':config}
    result=client.post('/api/exam-templates',json=body);assert result.status_code==200,result.text
    template=result.json();assert template['config']==config
    assert 'answer_key' not in template['config'] and 'test_id' not in template['config'] and 'exam_date' not in template['config']
    target=client.post('/api/exams',json={**template['config'],'name':'New '+tag(),'exam_date':'2026-12-10'})
    assert target.status_code==200,target.text
    assert target.json()['id']!=source['id'] and target.json()['test_id']!=source['test_id']
    assert target.json()['answer_key']=={} and target.json()['sheet_count']==0
    assert client.get(f'/api/exams/{source["id"]}').json()['name']==source['name']
    body['config']['answer_key']={'1':'A'};assert client.post('/api/exam-templates',json=body).status_code==400
    assert client.delete(f'/api/exam-templates/{template["id"]}').status_code==200
    assert client.get(f'/api/exams/{source["id"]}').status_code==200

def test_unused_syllabus_and_its_tree_can_be_deleted():
    client=TestClient(app);cid=curriculum(client);subject=client.get('/api/subjects').json()[0]['id'];parent=None
    for level in ['Chapter','Topic','Sub-topic']:
        result=client.post(f'/api/syllabus/curricula/{cid}/nodes',json={'subject_id':subject,'parent_id':parent,'name':level})
        assert result.status_code==200,result.text;parent=result.json()['id']
    assert client.get(f'/api/syllabus/curricula/{cid}/usage').json()['can_delete']
    assert client.delete(f'/api/syllabus/curricula/{cid}').status_code==200
    with SessionLocal() as db:assert db.query(SyllabusNode).filter_by(curriculum_id=cid).count()==0

def test_mapped_syllabus_cannot_be_deleted_even_without_question_tags():
    client=TestClient(app);cid=curriculum(client);source=exam(client)
    with SessionLocal() as db:db.add(ExamSyllabus(exam_id=source['id'],curriculum_id=cid,revision=0));db.commit()
    result=client.delete(f'/api/syllabus/curricula/{cid}');assert result.status_code==409,result.text
    assert not client.get(f'/api/syllabus/curricula/{cid}/usage').json()['can_delete']

def test_syllabus_mapping_history_blocks_deletion():
    client=TestClient(app);cid=curriculum(client);source=exam(client)
    with SessionLocal() as db:
        db.add(MappingAudit(exam_id=source['id'],revision=1,user_id=db.query(AppUser).first().id,before_json='{}',after_json=json.dumps({'curriculum_id':cid,'questions':[]})));db.commit()
    assert client.delete(f'/api/syllabus/curricula/{cid}').status_code==409

def test_student_revision_evidence_blocks_syllabus_deletion():
    client=TestClient(app);cid=curriculum(client);subject=client.get('/api/subjects').json()[0]['id']
    node=client.post(f'/api/syllabus/curricula/{cid}/nodes',json={'subject_id':subject,'name':'Chapter'}).json()
    student=client.post('/api/students',json={'roll_no':tag(),'name':'Revision QA'}).json()
    with SessionLocal() as db:
        db.add(StudyAction(student_id=student['id'],node_id=node['id'],title='Keep this revision',created_by=db.query(AppUser).first().id));db.commit()
    assert client.delete(f'/api/syllabus/curricula/{cid}').status_code==409
