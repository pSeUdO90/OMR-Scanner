import json
from io import BytesIO
from pathlib import Path
from uuid import uuid4
import pytest
from openpyxl import load_workbook
from conftest import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import AppUser, Exam, Subject, ExamSheet, SheetQuestionResult
from app.permissions import default_permissions
from app.security import create_session, hash_password
from app.syllabus_models import Curriculum, SyllabusNode, ExamSyllabus, QuestionMapping, QuestionConcept, MappingAudit


@pytest.fixture
def setup_library():
    client=TestClient(app)
    from app.models import Student
    with SessionLocal() as db: initial_students={row.id for row in db.query(Student)}
    name='Syllabus QA '+uuid4().hex[:8]
    subjects=[]
    for suffix in ['Physics','Chemistry']:
        response=client.post('/api/subjects',json={'name':name+' '+suffix,'code':suffix[:3]});assert response.status_code==200,response.text
        subjects.append(response.json())
    c=client.post('/api/syllabus/curricula',json={'name':name,'class_name':'12','version':'2026-27'})
    assert c.status_code==200,c.text
    cid=c.json()['id'];nodes=[]
    for subject in subjects:
        parent=None
        for title in ['Chapter A','Topic A','Subtopic A']:
            response=client.post(f'/api/syllabus/curricula/{cid}/nodes',json={'subject_id':subject['id'],'parent_id':parent,'name':title})
            assert response.status_code==200,response.text
            node=response.json();nodes.append(node);parent=node['id']
    cases=json.loads((Path(__file__).resolve().parents[2]/'frontend/tests/layout-cases.json').read_text())
    response=client.post('/api/layouts/studio',json={'name':name,'total_questions':2,'options':'ABCD','blocks':cases[0]['blocks']})
    assert response.status_code==200,response.text
    layout_id=response.json()['id']
    exams=[]
    for _ in range(2):
        response=client.post('/api/exams',json={'name':name+' '+uuid4().hex[:4],'exam_date':'2026-12-06','exam_type':'Mock','layout_id':layout_id,'syllabus_id':cid})
        assert response.status_code==200,response.text
        exams.append(response.json()['id'])
    yield client,c.json(),subjects,nodes,exams
    for eid in exams:client.delete(f'/api/exams/{eid}')
    with SessionLocal() as db: created_students=[row.id for row in db.query(Student) if row.id not in initial_students]
    for sid in created_students:
        response=client.delete(f'/api/students/{sid}')
        assert response.status_code==200,response.text
    client.delete(f'/api/layouts/{layout_id}')
    with SessionLocal() as db:
        db.query(SyllabusNode).filter_by(curriculum_id=cid).delete();db.query(Curriculum).filter_by(id=cid).delete();db.commit()
    for subject in subjects:client.delete(f'/api/subjects/{subject["id"]}')


def save(client,cid,eid,revision,rows):
    return client.put(f'/api/exams/{eid}/question-mapping',json={'curriculum_id':cid,'expected_revision':revision,'questions':rows})


def test_linked_concepts_are_cross_subject_optional_primary_atomic_and_score_neutral(setup_library):
    client,c,subjects,nodes,exams=setup_library;eid=exams[0]
    with SessionLocal() as db:before={col.name:getattr(db.get(Exam,eid),col.name) for col in Exam.__table__.columns}
    result=save(client,c['id'],eid,0,[{'question_no':1,'concept_ids':[nodes[2]['id'],nodes[5]['id']],'skill':'analytical'}, {'question_no':2,'concept_ids':[nodes[1]['id']]}])
    assert result.status_code==200,result.text
    data=result.json();assert (data['mapped'],data['linked'],data['revision'])==(2,1,1)
    assert data['questions'][0]['primary_concept_id'] is None
    assert data['questions'][1]['primary_concept_id']==nodes[1]['id']
    with SessionLocal() as db:
        assert {col.name:getattr(db.get(Exam,eid),col.name) for col in Exam.__table__.columns}==before
    assert save(client,c['id'],eid,0,[{'question_no':3,'concept_ids':[nodes[0]['id']]}]).status_code==409
    bad=save(client,c['id'],eid,1,[{'question_no':3,'concept_ids':[nodes[0]['id']]},{'question_no':999,'concept_ids':[nodes[0]['id']]}])
    assert bad.status_code==400
    assert client.get(f'/api/exams/{eid}/question-mapping').json()==data
    assert len(client.get(f'/api/exams/{eid}/question-mapping/history').json())==1
    assert client.delete(f'/api/subjects/{subjects[0]["id"]}').status_code==409


def test_whole_chapter_saves_all_questions_in_one_revision_and_preserves_metadata(setup_library):
    client, syllabus, _, nodes, exams = setup_library
    exam_id = exams[0]
    with SessionLocal() as db:
        exam = db.get(Exam, exam_id)
        exam.layout.total_questions = 301
        exam.status = 'published'
        exam.answer_key_json = json.dumps({'1': 'A', '301': 'B'})
        db.commit()

    assert save(client, syllabus['id'], exam_id, 0, [{
        'question_no': 1, 'concept_ids': [nodes[2]['id'], nodes[5]['id']],
        'difficulty': 'hard', 'skill': 'analytical', 'note': 'Retain this note',
    }]).status_code == 200
    prefix = f'/api/exams/{exam_id}/question-mapping'
    payload = {'curriculum_id': syllabus['id'], 'expected_revision': 1, 'chapter_id': nodes[0]['id']}
    response = client.post(f'{prefix}/whole-chapter', json={**payload, 'chapter_id': nodes[1]['id']})
    assert response.status_code == 400, response.text
    assert client.get(prefix).json()['revision'] == 1

    response = client.post(f'{prefix}/whole-chapter', json=payload)
    assert response.status_code == 200, response.text
    data = response.json()
    assert (data['mapped'], data['linked'], data['revision']) == (301, 0, 2)
    assert [row['question_no'] for row in data['questions']] == list(range(1, 302))
    assert all(row['concept_ids'] == [nodes[0]['id']] and row['primary_concept_id'] == nodes[0]['id']
               for row in data['questions'])
    assert {key: data['questions'][0][key] for key in ('difficulty', 'skill', 'note')} == {
        'difficulty': 'hard', 'skill': 'analytical', 'note': 'Retain this note',
    }
    assert client.get(f'{prefix}/history').json()[0]['source'] == 'whole_chapter'
    assert client.post(f'{prefix}/whole-chapter', json=payload).status_code == 409
    assert client.get(prefix).json() == data
    with SessionLocal() as db:
        exam = db.get(Exam, exam_id)
        assert exam.status == 'published'
        assert json.loads(exam.answer_key_json) == {'1': 'A', '301': 'B'}

    assert client.post(f'{prefix}/restore/1', json={'expected_revision': 2}).json()['mapped'] == 1
    restored = client.post(f'{prefix}/restore/2', json={'expected_revision': 3})
    assert restored.status_code == 200, restored.text
    assert restored.json()['mapped'] == 301


def test_whole_chapter_rejects_users_without_exam_edit_permission(setup_library):
    _, syllabus, _, nodes, exams = setup_library
    with SessionLocal() as db:
        user = AppUser(username='chapter-map-teacher-'+uuid4().hex, password_hash=hash_password('test123'),
                       display_name='QA', role='teacher', is_active=True)
        db.add(user);db.commit();token=create_session(db,user);uid=user.id
    client = TestClient(app)
    client.headers['Authorization'] = 'Bearer '+token
    try:
        response = client.post(f'/api/exams/{exams[0]}/question-mapping/whole-chapter', json={
            'curriculum_id': syllabus['id'], 'expected_revision': 0, 'chapter_id': nodes[0]['id'],
        })
        assert response.status_code == 403, response.text
    finally:
        with SessionLocal() as db:
            from app.models import UserSession
            db.query(UserSession).filter_by(user_id=uid).delete()
            db.delete(db.get(AppUser,uid));db.commit()


@pytest.mark.parametrize('kind',['duplicate','ancestor','primary','foreign','boolean','duplicate-question'])
def test_invalid_links_never_partially_save(setup_library,kind):
    client,c,_,nodes,exams=setup_library
    row={'question_no':1,'concept_ids':[nodes[2]['id']]}
    if kind=='duplicate':row['concept_ids']*=2
    if kind=='ancestor':row['concept_ids']=[nodes[0]['id'],nodes[2]['id']]
    if kind=='primary':row['primary_concept_id']=nodes[5]['id']
    if kind=='foreign':row['concept_ids']=[999999]
    if kind=='boolean':row['concept_ids']=[True]
    rows=[row,row] if kind=='duplicate-question' else [row]
    response=save(client,c['id'],exams[0],0,rows)
    assert response.status_code in (400,422),response.text
    assert client.get(f'/api/exams/{exams[0]}/question-mapping').json()['revision']==0


def test_archive_preserves_existing_tags_and_restore_is_audited(setup_library):
    client,c,_,nodes,exams=setup_library;eid=exams[0];node=nodes[2]
    assert save(client,c['id'],eid,0,[{'question_no':1,'concept_ids':[node['id']]}]).status_code==200
    assert client.put(f'/api/syllabus/nodes/{node["id"]}',json={'name':node['name'],'description':'','archived':True}).status_code==200
    assert save(client,c['id'],eid,1,[{'question_no':2,'concept_ids':[node['id']]}]).status_code==409
    cleared=save(client,c['id'],eid,1,[{'question_no':1,'concept_ids':[]}]);assert cleared.status_code==200
    restored=client.post(f'/api/exams/{eid}/question-mapping/restore/1',json={'expected_revision':2})
    assert restored.status_code==200,restored.text
    assert restored.json()['revision']==3 and restored.json()['mapped']==1
    assert client.put(f'/api/syllabus/curricula/{c["id"]}',json={k:v for k,v in {**c,'version':'new'}.items() if k!='id'}).status_code==409


def test_library_import_preview_is_idempotent_and_invalid_batch_does_not_write(setup_library):
    client,c,subjects,nodes,_=setup_library;prefix=f'/api/syllabus/curricula/{c["id"]}/import'
    content=f'Subject,Chapter,Topic,Subtopic\n{subjects[0]["name"]},New Chapter,New Topic,New Subtopic\n'
    def upload(data,preview):return client.post(prefix+f'?preview={str(preview).lower()}',files={'file':('syllabus.csv',data.encode(),'text/csv')})
    initial=client.get(f'/api/syllabus/curricula/{c["id"]}/nodes').json()
    preview=upload(content,True);assert preview.status_code==200 and preview.json()['new_concepts']==3
    assert client.get(f'/api/syllabus/curricula/{c["id"]}/nodes').json()==initial
    invalid=upload(content+'Unknown,Chapter,Topic,Subtopic\n',False)
    assert invalid.status_code==200 and not invalid.json()['valid'] and not invalid.json()['imported']
    assert client.get(f'/api/syllabus/curricula/{c["id"]}/nodes').json()==initial
    assert upload(content,False).json()['imported']
    assert upload(content,False).json()['new_concepts']==0


def test_edit_chapter_context_preserves_exam_links_and_updates_import_key(setup_library):
    client,c,subjects,nodes,exams=setup_library
    chapter,topic,subtopic=nodes[:3]
    eid=exams[0]
    base=f'/api/syllabus/curricula/{c["id"]}'
    def edit(node,**changes):
        body={key:node[key] for key in ('name','description','archived')}
        return client.put(f'/api/syllabus/nodes/{node["id"]}',json={**body,**changes})

    mapped=save(client,c['id'],eid,0,[{'question_no':1,'concept_ids':[subtopic['id']]}])
    assert mapped.status_code==200,mapped.text
    context={'class_name':'12','unit':'Unit 7','branch':'Mechanics > Statics'}
    edited=edit(chapter,**context)
    assert edited.status_code==200,edited.text
    catalogue={n['id']:n for n in client.get(base+'/nodes').json()}
    for node in (chapter,topic,subtopic):
        current=catalogue[node['id']]
        assert {k:current[k] for k in context}==context
        assert current['ancestors']==node['ancestors'] and current['parent_id']==node['parent_id']
        assert 'Class 12 > Mechanics > Statics > Unit 7' in current['path']
    assert client.get(f'/api/exams/{eid}/question-mapping').json()==mapped.json()

    exported=client.get(base+'/export.xlsx')
    preview=client.post(base+'/import',files={'file':('round-trip.xlsx',exported.content)})
    assert preview.json()['valid'] and preview.json()['new_concepts']==0,preview.text
    duplicate=client.post(base+'/nodes',json={'subject_id':subjects[0]['id'],'name':chapter['name']})
    assert duplicate.status_code==200,duplicate.text
    assert edit(duplicate.json(),**context).status_code==409
    assert edit(topic,unit='Unit 9').status_code==400
    assert edit(chapter,branch='').status_code==200
    again={n['id']:n for n in client.get(base+'/nodes').json()}
    assert again[subtopic['id']]['branch']=='' and again[subtopic['id']]['unit']=='Unit 7'
    assert again[duplicate.json()['id']]['unit']==''
    assert client.get(f'/api/exams/{eid}/question-mapping').json()==mapped.json()


def test_excel_mapping_roundtrip_copy_and_deletion_cleanup(setup_library):
    client,c,_,nodes,exams=setup_library;eid=exams[0]
    assert save(client,c['id'],eid,0,[{'question_no':1,'concept_ids':[nodes[2]['id'],nodes[5]['id']],'primary_concept_id':nodes[2]['id'],'difficulty':'hard','skill':'analytical','note':'Linked concepts'}]).status_code==200
    workbook=client.get(f'/api/exams/{eid}/question-mapping/template.xlsx')
    assert workbook.status_code==200
    wb=load_workbook(BytesIO(workbook.content));assert len(wb.worksheets)==2;wb.close()
    prefix=f'/api/exams/{exams[1]}/question-mapping/import?curriculum_id={c["id"]}&expected_revision=0'
    preview=client.post(prefix+'&preview=true',files={'file':('mapping.xlsx',workbook.content,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})
    assert preview.status_code==200 and preview.json()['valid'],preview.text
    imported=client.post(prefix+'&preview=false',files={'file':('mapping.xlsx',workbook.content,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})
    assert imported.status_code==200 and imported.json()['imported'],imported.text
    q=client.get(f'/api/exams/{exams[1]}/question-mapping').json()['questions'][0]
    assert q['concept_ids']==sorted([nodes[2]['id'],nodes[5]['id']]) and q['skill']=='analytical'
    assert client.delete(f'/api/exams/{exams[1]}').status_code==200
    with SessionLocal() as db:
        assert db.query(QuestionMapping).filter_by(exam_id=exams[1]).count()==0
        assert db.query(ExamSyllabus).filter_by(exam_id=exams[1]).count()==0
        assert db.query(MappingAudit).filter_by(exam_id=exams[1]).count()==0


def test_copy_keeps_target_metadata_where_source_is_blank(setup_library):
    client,c,_,nodes,exams=setup_library
    source,target=exams
    assert save(client,c['id'],source,0,[{'question_no':1,'concept_ids':[nodes[2]['id']]},{'question_no':2}]).status_code==200
    assert save(client,c['id'],target,0,[{'question_no':2,'concept_ids':[nodes[5]['id']],'note':'Keep this question'}]).status_code==200
    copied=client.post(f'/api/exams/{target}/question-mapping/copy',json={'source_exam_id':source,'expected_revision':1})
    assert copied.status_code==200,copied.text
    rows={q['question_no']:q for q in copied.json()['questions']}
    assert copied.json()['revision']==2 and rows[1]['concept_ids']==[nodes[2]['id']]
    assert rows[2]['concept_ids']==[nodes[5]['id']] and rows[2]['note']=='Keep this question'
    assert client.post(f'/api/exams/{target}/question-mapping/copy',json={'source_exam_id':source,'expected_revision':1}).status_code==409
    assert save(client,c['id'],source,1,[{'question_no':1}]).status_code==200
    assert client.post(f'/api/exams/{target}/question-mapping/copy',json={'source_exam_id':source,'expected_revision':2}).status_code==400


def test_existing_permissions_apply_to_library_and_question_mapping(setup_library):
    client,c,_,nodes,exams=setup_library
    with SessionLocal() as db:
        user=AppUser(username='syllabus-'+uuid4().hex,password_hash=hash_password('test123'),display_name='QA',role='user',is_active=True)
        db.add(user);db.commit();token=create_session(db,user);uid=user.id
    limited=TestClient(app);limited.headers['Authorization']='Bearer '+token
    try:
        assert limited.get('/api/syllabus/curricula').status_code==200
        assert limited.post('/api/syllabus/curricula',json={'name':'Forbidden','version':'1'}).status_code==403
        assert save(limited,c['id'],exams[0],0,[{'question_no':1,'concept_ids':[nodes[2]['id']]}]).status_code==200
    finally:
        with SessionLocal() as db:
            from app.models import UserSession
            db.query(MappingAudit).filter_by(user_id=uid).delete()
            db.query(UserSession).filter_by(user_id=uid).delete()
            db.delete(db.get(AppUser,uid));db.commit()


def make_student_and_results(client,subjects,exams,outcomes):
    student=client.post('/api/students',json={'roll_no':'QA'+uuid4().hex[:12],'name':'Performance QA'})
    assert student.status_code==200,student.text
    sid=student.json()['id'];sheet_ids=[]
    with SessionLocal() as db:
        for index,(eid,values) in enumerate(zip(exams,outcomes)):
            exam=db.get(Exam,eid);exam.status='published';exam.answer_key_json=json.dumps({'1':'A','2':'B'})
            sheet=ExamSheet(exam_id=eid,student_id=sid,filename='result-'+str(index),stored_path='',status='evaluated',
                            raw_score=sum({'R':4,'W':-1,'L':0,'I':-1}[v] for v in values),max_score=8,
                            right_count=values.count('R'),wrong_count=values.count('W'),left_count=values.count('L'),invalid_count=values.count('I'))
            db.add(sheet);db.flush();sheet_ids.append(sheet.id)
            for q,value in enumerate(values,1):db.add(SheetQuestionResult(sheet_id=sheet.id,question_no=q,subject_id=subjects[0]['id'],marked='A' if value=='R' else '',correct='A',rwl=value))
        db.commit()
    return sid,sheet_ids


def test_performance_combines_counts_and_keeps_shared_concepts_separate(setup_library):
    client,c,subjects,nodes,exams=setup_library
    sid,_=make_student_and_results(client,subjects,exams,[['R','W'],['L','I']])
    try:
        for eid,single in zip(exams,[nodes[2]['id'],nodes[5]['id']]):
            response=save(client,c['id'],eid,0,[{'question_no':1,'concept_ids':[nodes[2]['id'],nodes[5]['id']]},{'question_no':2,'concept_ids':[single]}])
            assert response.status_code==200,response.text
        data=client.get(f'/api/students/{sid}/performance').json()
        assert (data['tests'],data['score'],data['max_score'],data['percentage'])==(2,2,16,12.5)
        assert (data['overall']['total'],data['overall']['accuracy'],data['overall']['attempt_rate'])==(4,33.33,75)
        assert (data['mapped_questions'],data['linked_questions'])==(4,2)
        physics=next(t for t in data['topics'] if t['id']==nodes[2]['id'])
        chemistry=next(t for t in data['topics'] if t['id']==nodes[5]['id'])
        assert physics['direct']['wrong']==1 and physics['linked']['total']==2
        assert chemistry['direct']['invalid']==1 and chemistry['linked']['total']==2
        assert physics['evidence']=='Limited direct evidence'
        drill=client.get(f'/api/students/{sid}/performance/questions?node_id={nodes[2]["id"]}&evidence=linked').json()
        assert drill['total']==2 and all(q['linked'] for q in drill['questions'])
        assert client.get(f'/api/students/{sid}/performance.xlsx').status_code==200
        assert client.get(f'/api/students/{sid}/performance?from_date=2026-12-07&to_date=2026-12-01').status_code==400
        assert client.get(f'/api/students/{sid}/performance?exam_type=Does-not-exist').json()['tests']==0
    finally:client.delete(f'/api/students/{sid}')


def test_topic_rollup_counts_a_linked_question_once_per_common_ancestor(setup_library):
    client,c,subjects,nodes,exams=setup_library
    second=client.post(f'/api/syllabus/curricula/{c["id"]}/nodes',json={'subject_id':subjects[0]['id'],'parent_id':nodes[1]['id'],'name':'Subtopic B'}).json()
    sid,_=make_student_and_results(client,subjects,exams[:1],[['R','W']])
    try:
        assert save(client,c['id'],exams[0],0,[{'question_no':1,'concept_ids':[nodes[2]['id'],second['id']]},{'question_no':2,'concept_ids':[nodes[2]['id']]}]).status_code==200
        data=client.get(f'/api/students/{sid}/performance').json()
        for node_id in [nodes[0]['id'],nodes[1]['id']]:
            topic=next(t for t in data['topics'] if t['id']==node_id)
            assert topic['linked']['total']==1 and topic['direct']['total']==1
        assert data['overall']['total']==2
    finally:client.delete(f'/api/students/{sid}')


@pytest.mark.parametrize('grace_source',['manual','GG'])
def test_grace_and_pending_sheets_are_excluded_from_learning_not_awarded_scores(setup_library,grace_source):
    client,c,subjects,nodes,exams=setup_library
    sid,sheets=make_student_and_results(client,subjects,exams[:1],[['R','R']])
    try:
        with SessionLocal() as db:
            if grace_source=='manual':db.get(Exam,exams[0]).grace_questions_json='[2]'
            else:db.get(Exam,exams[0]).answer_key_json='{"1":"A","2":"GG"}'
            pending=ExamSheet(exam_id=exams[1],student_id=sid,filename='pending',stored_path='',status='unmatched',raw_score=8,max_score=8)
            db.add(pending);db.commit()
        data=client.get(f'/api/students/{sid}/performance').json()
        assert data['tests']==1 and data['overall']['total']==1 and data['score']==8
        assert data['excluded_grace_questions']==1 and len(data['pending_sheets'])==1
        assert data['mapped_questions']==0
    finally:client.delete(f'/api/students/{sid}')


def test_duplicate_attempts_require_explicit_choice_and_do_not_inflate_totals(setup_library):
    client,c,subjects,nodes,exams=setup_library
    sid,sheets=make_student_and_results(client,subjects,exams[:1],[['R','R']])
    try:
        with SessionLocal() as db:
            extra=ExamSheet(exam_id=exams[0],student_id=sid,filename='duplicate',stored_path='',status='evaluated',raw_score=-2,max_score=8)
            db.add(extra);db.flush();extra_id=extra.id;db.commit()
        data=client.get(f'/api/students/{sid}/performance').json();assert data['tests']==0 and len(data['duplicate_attempts'])==1
        response=client.put(f'/api/students/{sid}/performance/attempt',json={'exam_id':exams[0],'sheet_id':sheets[0]})
        assert response.status_code==200,response.text
        data=client.get(f'/api/students/{sid}/performance').json()
        assert (data['tests'],data['score'],data['overall']['total'])==(1,8,2)
        assert data['duplicate_attempts'][0]['selected_sheet_id']==sheets[0]
        assert client.put(f'/api/students/{sid}/performance/attempt',json={'exam_id':exams[1],'sheet_id':sheets[0]}).status_code==400
    finally:client.delete(f'/api/students/{sid}')


def test_revision_tasks_link_to_retest_evidence_and_preserve_marks(setup_library):
    client,c,subjects,nodes,exams=setup_library
    sid,_=make_student_and_results(client,subjects,exams,[['W','W'],['R','R']])
    try:
        for eid in exams:assert save(client,c['id'],eid,0,[{'question_no':1,'concept_ids':[nodes[2]['id']]},{'question_no':2,'concept_ids':[nodes[2]['id']]}]).status_code==200
        body={'node_id':nodes[2]['id'],'title':'Practise and retest','note':'Teacher-observed calculation error','due_date':'2026-12-20','status':'planned','retest_exam_id':exams[1]}
        response=client.post(f'/api/students/{sid}/study-actions',json=body);assert response.status_code==200,response.text
        action_id=response.json()['id']
        assert client.put(f'/api/students/{sid}/study-actions/{action_id}',json={**body,'status':'completed'}).status_code==200
        data=client.get(f'/api/students/{sid}/performance').json()
        assert data['actions'][0]['status']=='completed' and data['actions'][0]['retest']['right']==2
        assert data['score']==6
        assert client.post(f'/api/students/{sid}/study-actions',json={**body,'title':'   '}).status_code==400
        assert client.put(f'/api/students/{sid+99999}/study-actions/{action_id}',json=body).status_code==404
    finally:client.delete(f'/api/students/{sid}')
