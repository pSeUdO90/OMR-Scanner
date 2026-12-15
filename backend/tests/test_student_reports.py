import csv
import json
from io import BytesIO, StringIO
from uuid import uuid4
from datetime import date, timedelta
import pytest
from openpyxl import Workbook, load_workbook
from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import Student, ExamSheet, AppUser
from app.historical_marks import HEADERS, HistoricalTestIn, parse_file
from app.report_models import HistoricalTest
from app.report_evidence import evidence_label
from app.permissions import default_permissions
from app.security import create_session, hash_password
from test_syllabus import setup_library, make_student_and_results


def csv_file(rows):
    stream = StringIO(); writer = csv.writer(stream); writer.writerow(HEADERS); writer.writerows(rows)
    return stream.getvalue().encode('utf-8')


def old_test(**values):
    return {'external_id': 'OLD-01', 'name': 'Previous mock', 'exam_date': '2026-01-01', 'exam_type': 'NEET',
            'score': 100, 'max_score': 200, 'syllabus': 'Mechanics', 'comparison_group': 'Full syllabus mock', 'subjects': [], **values}


def test_marks_parser_combines_subjects_and_keeps_syllabus():
    content = csv_file([['001','Mock','2026-01-01','NEET',100,200,'Physics',40,100,'Mechanics','Mock 200'],
                        ['001','Mock','2026-01-01','NEET',100,200,'Chemistry',60,100,'Atomic structure','Mock 200']])
    tests = parse_file(content, 'marks.csv')
    assert len(tests) == 1 and tests[0].external_id == '001'
    assert len(tests[0].subjects) == 2 and 'Atomic structure' in tests[0].syllabus
    assert tests[0].score == 100


@pytest.mark.parametrize('values', [dict(score=float('nan')),dict(max_score=0),dict(score=201),
    dict(exam_date=str(date.today()+timedelta(days=1))),dict(subjects=[{'name':'Physics','score':10,'max_score':200}])])
def test_invalid_historical_totals_are_rejected(values):
    with pytest.raises(ValueError):
        HistoricalTestIn(**old_test(**values))


def test_csv_conflicts_and_xlsx_formulas_are_rejected():
    with pytest.raises(ValueError, match='Repeated test IDs'):
        parse_file(csv_file([['X','Mock','2026-01-01','NEET',100,200],['X','Mock','2026-01-01','NEET',110,200]]),'marks.csv')
    wb=Workbook();ws=wb.active;ws.append(HEADERS);ws.append(['X','Mock','2026-01-01','NEET','=10+20',200]);stream=BytesIO();wb.save(stream);wb.close()
    with pytest.raises(ValueError, match='formulas'):
        parse_file(stream.getvalue(),'marks.xlsx')
    with pytest.raises(ValueError, match='500'):
        parse_file(csv_file([['X'+str(i),'Mock','2026-01-01','NEET',100,200] for i in range(501)]),'marks.csv')


def test_import_preview_idempotency_atomic_conflicts_and_stale_preview(setup_library):
    client,c,subjects,nodes,exams=setup_library
    sid,_=make_student_and_results(client,subjects,exams,[['R','W'],['L','I']])
    url=f'/api/students/{sid}/historical-tests'
    try:
        before=client.get(f'/api/students/{sid}/performance').json()
        template=client.get(url+'/template.xlsx');assert template.status_code==200
        wb=load_workbook(BytesIO(template.content));assert list(next(wb.active.values))==HEADERS;wb.close()
        preview=client.post(url+'/preview',files={'file':('old.csv',csv_file([['OLD-01','Previous mock','2026-01-01','NEET',100,200,'','','','Mechanics','Full syllabus mock']]),'text/csv')})
        assert preview.status_code==200,preview.text
        body=preview.json();assert body['changes'][0]['status']=='new'
        result=client.post(url+'/import',json={k:body[k] for k in ['state','tests']});assert result.json()['created']==1
        current=client.get(url).json()
        unchanged=client.post(url+'/import',json={'state':current['state'],'tests':body['tests']});assert unchanged.json()['unchanged']==1
        assert client.post(url+'/import',json={'state':body['state'],'tests':body['tests']}).status_code==409
        conflict=client.post(url+'/import',json={'state':current['state'],'tests':[old_test(external_id='NEW'),old_test(score=101)]})
        assert conflict.status_code==409
        assert len(client.get(url).json()['tests'])==1
        replaced=client.post(url+'/import',json={'state':current['state'],'tests':[old_test(score=101)],'replace_existing':True})
        assert replaced.status_code==200 and replaced.json()['updated']==1
        after=client.get(f'/api/students/{sid}/performance').json()
        assert after==before,'Historical marks must not change OMR scores, learning evidence or ranks'
        report=client.get(f'/api/students/{sid}/performance/report').json()
        assert report['coverage']['historical_tests']==1 and report['coverage']['accepted_tests']==2
        assert sum(t['source']=='Imported marks' for t in report['timeline'])==1
        assert report['coverage']['imported_question_evidence'] is False
        exported=client.get(f'/api/students/{sid}/performance.xlsx')
        assert exported.status_code==200
        wb=load_workbook(BytesIO(exported.content))
        assert {'Historical tests','Historical subjects','SWOT observations','Report review'}.issubset(wb.sheetnames)
        assert wb['Historical tests'].cell(2,5).value==101
        assert wb['Historical tests'].cell(2,10).value=='Imported totals; not question evidence'
        assert wb['Exam history'].max_row==3, 'Imports must not become official exam rows'
        wb.close()
        # A free-text syllabus must not satisfy a structured curriculum filter.
        filtered=client.get(f'/api/students/{sid}/performance/report?curriculum_id={c["id"]}').json()
        assert filtered['coverage']['historical_tests']==0
    finally:
        client.delete(f'/api/students/{sid}')


def test_review_stales_when_evidence_changes_and_counts_since_last_report(setup_library):
    client,c,subjects,nodes,exams=setup_library
    sid,sheets=make_student_and_results(client,subjects,exams,[['R','W'],['L','I']])
    base=f'/api/students/{sid}';url=base+'/performance/report'
    try:
        report=client.get(url).json();assert report['review'] is None
        payload={'fingerprint':report['fingerprint'],'items':{i['id']:{'text':i['text'],'include':True} for i in report['items']},'teacher_summary':'Focus on a short retest.'}
        assert client.put(base+'/performance/report-review',json=payload).status_code==200
        reviewed=client.get(url).json();assert reviewed['review']['current']
        current=client.get(base+'/historical-tests').json()
        assert client.post(base+'/historical-tests/import',json={'state':current['state'],'tests':[old_test()]}).status_code==200
        changed=client.get(url).json()
        assert not changed['review']['current'] and changed['since_review']['new_tests']==1
        assert client.put(base+'/performance/report-review',json=payload).status_code==409
        with SessionLocal() as db:
            sheet=db.get(ExamSheet,sheets[0]);sheet.raw_score-=1;db.commit()
        changed=client.get(url).json();assert changed['since_review']['changed_tests']==1
        assert client.get(url+'?cohort=section').json()['review'] is None
        assert client.get(url+'?cohort=invalid').status_code==400
    finally:
        client.delete(base)


def test_historical_groups_do_not_merge_different_syllabi_or_papers(setup_library):
    client,c,subjects,nodes,exams=setup_library
    sid,_=make_student_and_results(client,subjects,exams[:1],[['R','W']]);base=f'/api/students/{sid}'
    try:
        state=client.get(base+'/historical-tests').json()['state']
        tests=[old_test(external_id=f'T{i}',exam_date=f'2026-01-{i+1:02}',score=100+i) for i in range(6)]
        tests += [old_test(external_id='Different syllabus',syllabus='Optics'),old_test(external_id='Ungrouped',comparison_group='')]
        assert client.post(base+'/historical-tests/import',json={'state':state,'tests':tests}).status_code==200
        data=client.get(base+'/performance/report').json()
        assert len(data['historical_trends'])==2
        assert sorted(t['tests'] for t in data['historical_trends'])==[1,6]
        assert next(t for t in data['historical_trends'] if t['tests']==6)['change_points'] is not None
        assert data['coverage']['accepted_tests']==1 and data['coverage']['valid_answers']==2
    finally:
        client.delete(base)


def test_view_only_user_cannot_import_review_or_delete(setup_library):
    client,c,subjects,nodes,exams=setup_library
    sid,_=make_student_and_results(client,subjects,exams[:1],[['R','W']])
    with SessionLocal() as db:
        user=AppUser(username='report-view-'+uuid4().hex,password_hash=hash_password('test'),role='user',is_active=True)
        db.add(user);db.flush();uid=user.id;token=create_session(db,user)
        from app.settings_store import get_settings
        settings=get_settings(db);before=settings.role_permissions_json;p=default_permissions();p['user']['students']=['view'];settings.role_permissions_json=json.dumps(p);db.commit()
    try:
        viewer=TestClient(app,headers={'Authorization':'Bearer '+token})
        base=f'/api/students/{sid}'
        assert viewer.get(base+'/performance/report').status_code==200
        assert viewer.post(base+'/historical-tests/import',json={'state':'0'*64,'tests':[old_test()]}).status_code==403
        assert viewer.put(base+'/performance/report-review',json={'fingerprint':'0'*64}).status_code==403
        assert viewer.delete(base+'/historical-tests/1').status_code==403
    finally:
        with SessionLocal() as db:
            settings=get_settings(db);settings.role_permissions_json=before;db.delete(db.get(AppUser,uid));db.commit()
        client.delete(f'/api/students/{sid}')


def test_evidence_labels_do_not_claim_mastery_from_small_samples():
    assert evidence_label(0,10)=='No direct answers'
    assert evidence_label(100,1)=='Limited evidence'
    assert evidence_label(9,3)=='Limited evidence'
    assert evidence_label(10,3)=='Repeated evidence'


def test_swot_strength_requires_repeated_direct_evidence_and_respects_not_taught(setup_library):
    client,c,subjects,nodes,exams=setup_library
    from test_syllabus import save
    from app.models import Exam
    with SessionLocal() as db:
        layout=db.get(Exam,exams[0]).layout_id
    for i in range(4):
        response=client.post('/api/exams',json={'name':'Evidence '+uuid4().hex,'exam_date':'2026-01-01','exam_type':'Mock','layout_id':layout,'syllabus_id':c['id']})
        assert response.status_code==200
        exams.append(response.json()['id'])
    sid,_=make_student_and_results(client,subjects,exams,[['R','R'] for _ in exams])
    try:
        for eid in exams:
            assert save(client,c['id'],eid,0,[{'question_no':q,'concept_ids':[nodes[2]['id']]} for q in [1,2]]).status_code==200
        url=f'/api/students/{sid}/performance/report'
        report=client.get(url).json()
        strengths=[i for i in report['items'] if i['category']=='strengths']
        assert len(strengths)==1 and strengths[0]['node_id']==nodes[2]['id']
        assert '12 valid direct answers' in strengths[0]['evidence']
        assert 'Wilson interval' in strengths[0]['evidence']
        assert client.put(f'/api/students/{sid}/performance/concepts/{nodes[2]["id"]}',json={'teaching_status':'not_taught'}).status_code==200
        assert not any(i['category']=='strengths' for i in client.get(url).json()['items'])
        assert client.put(f'/api/students/{sid}/performance/concepts/{nodes[2]["id"]}',json={'teaching_status':'taught'}).status_code==200
        for eid in exams:
            assert save(client,c['id'],eid,1,[{'question_no':q,'concept_ids':[nodes[2]['id'],nodes[5]['id']]} for q in [1,2]]).status_code==200
        assert not any(i['category']=='strengths' for i in client.get(url).json()['items']), 'Linked answers cannot establish a direct concept strength'
    finally:
        client.delete(f'/api/students/{sid}')


def test_bad_workbook_and_oversized_csv_return_client_errors(setup_library):
    client,c,subjects,nodes,exams=setup_library
    sid,_=make_student_and_results(client,subjects,exams[:1],[['R','W']])
    try:
        url=f'/api/students/{sid}/historical-tests/preview'
        for name,content in [('bad.xlsx',b'not an Excel file'),('huge-field.csv',csv_file([['X'*150000,'Mock','2026-01-01','NEET',10,20]]))]:
            assert client.post(url,files={'file':(name,content)}).status_code==400
    finally:
        client.delete(f'/api/students/{sid}')
