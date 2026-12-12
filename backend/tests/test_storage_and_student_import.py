from io import BytesIO
from pathlib import Path
import json,sqlite3,sys
from uuid import uuid4
from openpyxl import Workbook
import pytest
from conftest import TestClient
from app.main import app
from app.storage_location import data_root


def workbook(rows):
    wb=Workbook();ws=wb.active;ws.append(['Roll No','Student Name','Gender','Class','Section','Session'])
    for row in rows:ws.append(row)
    output=BytesIO();wb.save(output);wb.close();return output.getvalue()


@pytest.mark.parametrize('endpoint',['/import/preview','/import'])
def test_duplicate_rolls_give_row_numbers_and_never_partially_write(endpoint):
    client=TestClient(app);roll=uuid4().hex
    before=client.get('/api/students').json()
    data=workbook([[roll,'Student A'],[roll,'Student B']])
    response=client.post('/api/students'+endpoint,files={'file':('students.xlsx',data,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})
    assert response.status_code==400,response.text
    assert roll in response.json()['detail'] and 'Excel rows 2, 3' in response.json()['detail']
    assert client.get('/api/students').json()==before


def test_invalid_workbook_is_a_clear_client_error():
    client=TestClient(app)
    response=client.post('/api/students/import/preview',files={'file':('bad.xlsx',b'not a workbook','application/octet-stream')})
    assert response.status_code==400 and 'valid Excel' in response.json()['detail']


def test_valid_import_repeat_update_and_skip_preserve_student_id():
    client=TestClient(app);roll=uuid4().hex
    def upload(name,conflict='update'):
        return client.post('/api/students/import?on_conflict='+conflict,files={'file':('students.xlsx',workbook([[roll,name]]),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})
    try:
        assert upload('Original').json()['created']==1
        first=next(s for s in client.get('/api/students').json() if s['roll_no']==roll)
        assert upload('Updated').json()['updated']==1
        second=next(s for s in client.get('/api/students').json() if s['roll_no']==roll)
        assert second['id']==first['id'] and second['name']=='Updated'
        assert upload('Do not replace','skip').json()['skipped']==1
        assert next(s for s in client.get('/api/students').json() if s['roll_no']==roll)['name']=='Updated'
    finally:
        for student in client.get('/api/students').json():
            if student['roll_no']==roll:client.delete('/api/students/'+str(student['id']))


def test_path_text_is_read_again_on_each_start_and_supports_spaces(tmp_path,monkeypatch):
    for key in ['OMR_STORAGE_ROOT','OMR_DATA_DIR']:monkeypatch.delenv(key,raising=False)
    pointer=tmp_path/'OMR Data Path.txt'
    pointer.write_text(str(tmp_path/'Separate Data')+'\n',encoding='utf-8-sig')
    assert data_root(tmp_path)==tmp_path/'Separate Data'
    pointer.write_text('../Other Data\n',encoding='utf-8')
    assert data_root(tmp_path)==(tmp_path/'../Other Data').resolve()
    pointer.write_text('one\ntwo\n')
    with pytest.raises(RuntimeError,match='one data-folder'):data_root(tmp_path)


def test_moving_data_only_rebases_file_columns(tmp_path):
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'))
    from configure_data import rebase
    database=tmp_path/'omr.db';old='E:\\OMR Data';new=tmp_path/'Copied Data'
    with sqlite3.connect(database) as db:
        db.executescript('CREATE TABLE app_settings(logo_path,processed_images_dir,role_permissions_json); CREATE TABLE omr_layouts(sample_path); CREATE TABLE exams(sample_path,name); CREATE TABLE exam_sheets(stored_path,overlay_path); CREATE TABLE app_users(password_hash);')
        db.execute('INSERT INTO app_settings VALUES(?,?,?)',(old+'\\uploads\\branding\\school-logo.jpg',old+'\\processed','KEEP ACCESS'))
        db.execute('INSERT INTO omr_layouts VALUES(?)',(old+'\\uploads\\layout.png',))
        db.execute('INSERT INTO exams VALUES(?,?)',('', 'KEEP EXAM'))
        db.execute('INSERT INTO exam_sheets VALUES(?,?)',(old+'\\uploads\\scan.jpeg',old+'\\uploads\\overlay.png'))
        db.execute('INSERT INTO app_users VALUES(?)',('KEEP HASH',))
    assert len(rebase(database,old,new))==5
    assert rebase(database,old,new)==[]
    with sqlite3.connect(database) as db:
        assert db.execute('SELECT password_hash FROM app_users').fetchone()[0]=='KEEP HASH'
        assert db.execute('SELECT name FROM exams').fetchone()[0]=='KEEP EXAM'
        assert db.execute('SELECT role_permissions_json FROM app_settings').fetchone()[0]=='KEEP ACCESS'
        assert db.execute('SELECT stored_path FROM exam_sheets').fetchone()[0]==str(new/'uploads/scan.jpeg')
