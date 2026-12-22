from io import BytesIO
from uuid import uuid4
import pytest
from openpyxl import Workbook,load_workbook
from fastapi.testclient import TestClient as RawClient
from conftest import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import AppUser,Subject
from app.teacher_models import Teacher
from app.security import verify_password
from test_syllabus import setup_library


def test_combined_sheet_and_header_alias_preserve_context_and_round_trip(setup_library):
    client,c,subjects,nodes,exams=setup_library
    wb=Workbook();wb.active.title='Physics';wb.active.append(['Wrong first worksheet'])
    ws=wb.create_sheet('Combined');ws.append(['Subject','Class','Branch','NMC Unit','Chapter','Topic','Sub-Topic'])
    for class_name in [11,12]:ws.append([subjects[0]['name'],class_name,'Mechanics','Unit 1','Measurements','Units','SI units'])
    stream=BytesIO();wb.save(stream);wb.close()
    url=f'/api/syllabus/curricula/{c["id"]}/import'
    preview=client.post(url,files={'file':('expanded.xlsx',stream.getvalue())})
    assert preview.status_code==200 and preview.json()['valid'],preview.text
    assert preview.json()['rows']==2 and preview.json()['new_concepts']==6
    result=client.post(url+'?preview=false',files={'file':('expanded.xlsx',stream.getvalue())})
    assert result.json()['imported']
    catalogue=client.get(f'/api/syllabus/curricula/{c["id"]}/nodes').json()
    imported=[n for n in catalogue if n['branch']=='Mechanics']
    assert len(imported)==6 and {n['class_name'] for n in imported}=={'11','12'}
    assert all(n['unit']=='Unit 1' and 'Class '+n['class_name'] in n['path'] for n in imported)
    exported=client.get(f'/api/syllabus/curricula/{c["id"]}/export.xlsx')
    book=load_workbook(BytesIO(exported.content));assert book.active.title=='Combined'
    assert list(next(book.active.values))==['Subject','Class','Branch','Unit','Chapter','Topic','Sub-Topic','Chapter Periods','Topic Periods'];book.close()
    again=client.post(url,files={'file':('round-trip.xlsx',exported.content)})
    assert again.json()['valid'] and again.json()['new_concepts']==0,again.text


@pytest.mark.parametrize('subtopic,is_formula',[
    ('AM >= GM >= HM inequality and weighted AM-GM',False),
    ('=1>=0',True),
])
def test_syllabus_xlsx_distinguishes_inequality_text_from_formula(setup_library,subtopic,is_formula):
    client,c,subjects,_,_=setup_library
    base=f'/api/syllabus/curricula/{c["id"]}'
    wb=Workbook()
    ws=wb.active;ws.title='Combined'
    ws.append(['Subject','Class','Branch','Unit','Chapter','Topic','Sub-Topic'])
    ws.append([subjects[0]['name'],11,'','Unit 3','Sequences and Series','Special Series and Inequalities',subtopic])
    stream=BytesIO();wb.save(stream);wb.close()
    upload={'file':('syllabus.xlsx',stream.getvalue())}
    preview=client.post(base+'/import',files=upload)
    if is_formula:
        assert preview.status_code==400 and 'Use values rather than formulas' in preview.json()['detail']
        rejected=client.post(base+'/import?preview=false',files=upload)
        assert rejected.status_code==400
        assert all(n['unit']!='Unit 3' for n in client.get(base+'/nodes').json())
        return

    assert preview.status_code==200 and preview.json()['valid'],preview.text
    assert preview.json()['new_concepts']==3
    imported=client.post(base+'/import?preview=false',files=upload)
    assert imported.status_code==200 and imported.json()['imported'],imported.text
    nodes={n['id']:n for n in client.get(base+'/nodes').json()}
    leaf=next(n for n in nodes.values() if n['name']==subtopic)
    assert leaf['level']=='subtopic' and leaf['unit']=='Unit 3'
    assert [nodes[i]['name'] for i in leaf['ancestors']]==['Sequences and Series','Special Series and Inequalities']
    exported=client.get(base+'/export.xlsx')
    wb=load_workbook(BytesIO(exported.content))
    try:
        cell=next(row[6] for row in wb['Combined'].iter_rows() if row[6].value==subtopic)
        assert cell.data_type=='s'
    finally:
        wb.close()
    again=client.post(base+'/import',files={'file':('round-trip.xlsx',exported.content)})
    assert again.json()['valid'] and again.json()['new_concepts']==0,again.text


def test_syllabus_import_keeps_identical_display_paths_distinct(setup_library):
    client,c,subjects,_,_=setup_library
    base=f'/api/syllabus/curricula/{c["id"]}'
    subject=subjects[0]['name']
    content=(
        'Subject,Branch,Unit,Chapter,Topic,Subtopic\n'
        f'{subject},,,A > B,C,\n'
        f'{subject},,,A,B,C\n'
        f'{subject},Unit 3,,D,,\n'
        f'{subject},,Unit 3,D,,\n'
    )
    upload={'file':('syllabus.csv',content.encode())}
    imported=client.post(base+'/import?preview=false',files=upload)
    assert imported.status_code==200 and imported.json()['imported'],imported.text
    assert imported.json()['new_concepts']==7
    nodes={n['id']:n for n in client.get(base+'/nodes').json()}
    matching=[n for n in nodes.values() if n['path']==f'{subject} > A > B > C']
    assert {n['level']:nodes[n['parent_id']]['name'] for n in matching}=={'topic':'A > B','subtopic':'B'}
    matching=[n for n in nodes.values() if n['path']==f'{subject} > Unit 3 > D']
    assert {(n['branch'],n['unit']) for n in matching}=={('Unit 3',''),('','Unit 3')}
    repeated=client.post(base+'/import?preview=false',files=upload)
    assert repeated.json()['imported'] and repeated.json()['new_concepts']==0,repeated.text


def test_teacher_profile_login_link_and_password_reset_preserve_assignments():
    client=TestClient(app)
    subject=client.post('/api/subjects',json={'name':'Teacher subject '+uuid4().hex,'code':'TST'}).json()
    teacher=client.post('/api/teachers',json={'name':'Profile Teacher','subject_id':subject['id'],'phone':'+91 9876543210','email':'teacher@example.org','assignments':[]})
    assert teacher.status_code==201,teacher.text
    row=teacher.json();tid=row['id'];username='teacher@example.org'
    try:
        assert row['subject_name']==subject['name'] and row['email']=='teacher@example.org'
        login=client.put(f'/api/teachers/{tid}/login',json={})
        assert login.status_code==200,login.text
        assert login.json()['password']=='+91 9876543210' and login.json()['must_change_password']
        current=next(t for t in client.get('/api/teachers').json() if t['id']==tid)
        assert current['username']==username and 'password' not in current
        with SessionLocal() as db:
            account=db.get(AppUser,current['user_id']);assert verify_password(login.json()['password'],account.password_hash)
        reset=client.post(f'/api/teachers/{tid}/login/reset')
        assert reset.status_code==200 and reset.json()['password']=='+91 9876543210'
        with SessionLocal() as db:
            account=db.get(AppUser,current['user_id']);assert account.must_change_password
            assert verify_password(reset.json()['password'],account.password_hash)
        denied=RawClient(app).put(f'/api/teachers/{tid}/login',json={'username':'unauthorised'})
        assert denied.status_code in (401,403)
        assert client.delete(f'/api/subjects/{subject["id"]}').status_code==409
    finally:
        with SessionLocal() as db:
            teacher=db.get(Teacher,tid);uid=teacher.user_id;db.delete(teacher);db.flush()
            if uid:db.delete(db.get(AppUser,uid))
            db.commit()
        client.delete(f'/api/subjects/{subject["id"]}')


@pytest.mark.parametrize('field,value',[('phone','ABC123'),('email','not-an-email'),('email',''),('phone','')])
def test_teacher_contact_validation(field,value):
    client=TestClient(app)
    assert client.post('/api/teachers',json={'name':'Invalid profile','email':'valid@example.org','phone':'9876543210',field:value,'assignments':[]}).status_code==422


def test_teacher_missing_credentials_rejected():
    client=TestClient(app)
    for payload in [{'name':'Missing both'},{'name':'No email','phone':'9876543210'},{'name':'No phone','email':'valid@example.org'}]:
        assert client.post('/api/teachers',json=payload).status_code==422
