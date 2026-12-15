import csv,json
from io import StringIO,BytesIO
from uuid import uuid4
import pytest
from openpyxl import Workbook,load_workbook
from fastapi.testclient import TestClient as RawClient
from conftest import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import Student,Exam
from app.report_models import HistoricalTest
from app.historical_marks import BULK_HEADERS

@pytest.fixture
def setup_old():
    client=TestClient(app)
    with SessionLocal() as db:
        students=[Student(roll_no='00'+uuid4().hex[:10],name='Existing '+str(i)) for i in range(2)]
        db.add_all(students);db.commit()
        saved=[(s.id,s.roll_no,s.name) for s in students]
    details={'external_id':'OLD-'+uuid4().hex,'name':'Old test','exam_date':'2023-06-01','exam_type':'NEET Mock','max_score':200,'syllabus':'Mechanics','comparison_group':'Batch 2023'}
    return client,saved,details

def file_rows(rows):
    stream=StringIO();w=csv.writer(stream);w.writerow(BULK_HEADERS);w.writerows(rows);return stream.getvalue().encode()

def preview(client,details,rows):
    return client.post('/api/historical-exams/preview',data={'details':json.dumps(details)},files={'file':('marks.csv',file_rows(rows),'text/csv')})

def commit(client,p,replace=False):
    return client.post('/api/historical-exams/import',json={'state':p['state'],'marks':p['marks'],'replace_existing':replace})

def test_bulk_history_links_existing_students_and_is_idempotent(setup_old):
    client,students,details=setup_old
    a,b=students
    rows=[[a[1],a[2],100,'Physics',40,100,'Mechanics'],[a[1],a[2],100,'Chemistry',60,100,'Atoms'],[b[1],b[2],125]]
    with SessionLocal() as db:before=(db.query(Student).count(),db.query(Exam).count())
    response=preview(client,details,rows);assert response.status_code==200,response.text
    p=response.json();assert p['valid'] and len(p['matches'])==2 and {m['student_id'] for m in p['matches']}=={a[0],b[0]}
    assert commit(client,p).json()=={'created':2,'updated':0,'unchanged':0}
    history=client.get(f'/api/students/{a[0]}/historical-tests').json()['tests']
    record=next(t for t in history if t['external_id']==details['external_id']);assert record['score']==100 and len(record['subjects'])==2
    again=preview(client,details,rows).json();assert commit(client,again).json()['unchanged']==2
    assert any(r['test_id']==details['external_id'] and r['students']==2 for r in client.get('/api/historical-exams').json())
    with SessionLocal() as db:assert before==(db.query(Student).count(),db.query(Exam).count())
    template=client.get('/api/historical-exams/template.xlsx');book=load_workbook(BytesIO(template.content));assert list(next(book.active.values))==BULK_HEADERS;book.close()

def test_unknown_roll_and_wrong_name_block_all_writes(setup_old):
    client,students,details=setup_old;a,b=students
    for bad in [['missing','',40],[b[1],'Wrong student',40]]:
        p=preview(client,details,[[a[1],a[2],100],bad]).json()
        assert not p['valid'] and p['errors']
        assert commit(client,p).status_code==400
        with SessionLocal() as db:assert db.query(HistoricalTest).filter(HistoricalTest.external_id==details['external_id'].casefold()).count()==0

def test_replacement_is_explicit_and_stale_preview_rejected(setup_old):
    client,students,details=setup_old;a=students[0]
    p=preview(client,details,[[a[1],a[2],100]]).json();assert commit(client,p).status_code==200
    correction=preview(client,details,[[a[1],a[2],110]]).json()
    assert commit(client,correction).status_code==409
    assert commit(client,correction,True).json()['updated']==1
    assert commit(client,correction,True).status_code==409

def test_invalid_subject_totals_and_formulas_rejected(setup_old):
    client,students,details=setup_old;a=students[0]
    rows=[[a[1],a[2],100,'Physics',50,100],[a[1],a[2],100,'Chemistry',60,100]]
    assert preview(client,details,rows).status_code==400
    book=Workbook();book.active.title='Data';book.active.append(BULK_HEADERS);book.active.append([a[1],a[2],'=10+20']);stream=BytesIO();book.save(stream);book.close()
    result=client.post('/api/historical-exams/preview',data={'details':json.dumps(details)},files={'file':('marks.xlsx',stream.getvalue())})
    assert result.status_code==400 and 'formulas' in result.text
    assert RawClient(app).post('/api/historical-exams/import',json={}).status_code==401
