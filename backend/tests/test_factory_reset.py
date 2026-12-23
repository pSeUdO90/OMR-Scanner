"""Reset tests use isolated copies only; email is captured in memory."""
from types import SimpleNamespace
import sqlite3
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from app import factory_reset as reset
from app.database import Base

@pytest.fixture
def sandbox(tmp_path,monkeypatch):
 root=tmp_path/'receiver';(root/'database').mkdir(parents=True);(root/'uploads').mkdir();(root/'uploads/sheet.txt').write_text('private sample')
 engine=create_engine('sqlite:///'+str(root/'database/omr.db'));Base.metadata.create_all(engine)
 with engine.begin() as db:
  db.execute(Base.metadata.tables['app_users'].insert(),[{'id':1,'username':'owner','password_hash':'retained','role':'admin','is_active':True},{'id':2,'username':'student','password_hash':'old','role':'student','is_active':True}])
  db.execute(Base.metadata.tables['students'].insert(),{'id':1,'roll_no':'001','name':'Student'})
  db.execute(Base.metadata.tables['academic_student_accounts'].insert(),{'user_id':2,'student_id':1})
  db.execute(Base.metadata.tables['user_sessions'].insert(),[{'token':'owner-session','user_id':1},{'token':'student-session','user_id':2}])
 engine.dispose()
 monkeypatch.setattr(reset,'STORAGE_ROOT',root);monkeypatch.setattr(reset,'DATA_DIR',root/'database');monkeypatch.setattr(reset,'WRITES',0);monkeypatch.setattr(reset,'RESETTING',False)
 for key,value in {'ACADEMIC_FACTORY_RESET_ENABLED':'1','ACADEMIC_SUITE':'1','ACADEMIC_DESKTOP':'0','ACADEMIC_RESET_OWNER_ID':'1','ACADEMIC_RESET_EMAIL':'owner@example.test','ACADEMIC_RESET_DATA_DIR':str(root)}.items():monkeypatch.setenv(key,value)
 return SimpleNamespace(id=1,role='admin'),root

def issue(owner,categories):
 plan=reset.preview(owner,categories);codes=[]
 reset.request_otp(owner,plan['plan_id'],lambda email,code,labels:codes.append(code))
 return plan,codes[0]

def test_options_are_explicit_and_receiver_owner_only(sandbox,monkeypatch):
 owner,root=sandbox
 assert len(reset.options(owner)['options'])==13
 for user in [SimpleNamespace(id=2,role='admin'),SimpleNamespace(id=1,role='teacher')]:
  with pytest.raises(HTTPException):reset.options(user)
 monkeypatch.setenv('ACADEMIC_DESKTOP','1')
 with pytest.raises(HTTPException):reset.options(owner)
 assert (root/'database/omr.db').is_file()

def test_student_login_reset_preserves_students_owner_and_verified_backup(sandbox):
 owner,root=sandbox;plan,code=issue(owner,['student_logins'])
 assert code not in (reset.private()/'challenge.json').read_text()
 result=reset.execute(owner,plan['plan_id'],code,'RESET ACADEMIC WEBSITE')
 assert result['backup_verified'] and result['owner_retained']
 with reset.connection() as db:
  assert db.execute('SELECT username,password_hash FROM app_users').fetchall()[0][:]==('owner','retained')
  assert db.execute('SELECT COUNT(*) FROM students').fetchone()[0]==1
  assert db.execute('SELECT COUNT(*) FROM user_sessions').fetchone()[0]==0
 backup=next((root.parent/'academic-reset-backups').iterdir())
 assert (backup/'data/uploads/sheet.txt').read_text()=='private sample'
 with sqlite3.connect(backup/'data/database/omr.db') as db:assert db.execute('SELECT COUNT(*) FROM app_users').fetchone()[0]==2
 with pytest.raises(HTTPException):reset.execute(owner,plan['plan_id'],code,'RESET ACADEMIC WEBSITE')

def test_student_records_require_linked_login_reset(sandbox):
 owner,_=sandbox;plan=reset.preview(owner,['students'])
 assert not plan['can_reset'] and {'id':'student_logins','label':reset.OPTIONS['student_logins'][0]} in plan['required_options']

def test_wrong_code_limit_and_typed_confirmation(sandbox):
 owner,_=sandbox;plan,code=issue(owner,['student_logins']);wrong='111111' if code!='111111' else '222222'
 with pytest.raises(HTTPException):reset.execute(owner,plan['plan_id'],code,'reset')
 for _ in range(5):
  with pytest.raises(HTTPException):reset.execute(owner,plan['plan_id'],wrong,'RESET ACADEMIC WEBSITE')
 with pytest.raises(HTTPException):reset.execute(owner,plan['plan_id'],code,'RESET ACADEMIC WEBSITE')
 with reset.connection() as db:assert db.execute('SELECT COUNT(*) FROM app_users').fetchone()[0]==2

def test_changed_data_and_active_write_block_reset(sandbox):
 owner,_=sandbox;plan,code=issue(owner,['student_logins'])
 with reset.write_request():
  with pytest.raises(HTTPException):reset.execute(owner,plan['plan_id'],code,'RESET ACADEMIC WEBSITE')
 with reset.connection() as db:db.execute("UPDATE app_users SET display_name='Changed' WHERE id=2")
 with pytest.raises(HTTPException):reset.execute(owner,plan['plan_id'],code,'RESET ACADEMIC WEBSITE')

def test_expired_otp_and_failed_mail_do_not_reset(sandbox):
 owner,_=sandbox;plan=reset.preview(owner,['student_logins'])
 def fail(*args):raise RuntimeError('mail offline')
 with pytest.raises(RuntimeError):reset.request_otp(owner,plan['plan_id'],fail)
 assert reset.read('challenge.json') is None
 codes=[];reset.request_otp(owner,plan['plan_id'],lambda email,code,labels:codes.append(code))
 challenge=reset.read('challenge.json');challenge['expires']=0;reset.write('challenge.json',challenge)
 with pytest.raises(HTTPException):reset.execute(owner,plan['plan_id'],codes[0],'RESET ACADEMIC WEBSITE')

def test_backup_failure_leaves_records_untouched(sandbox,monkeypatch):
 owner,_=sandbox;plan,code=issue(owner,['student_logins'])
 def fail(*args,**kwargs):raise OSError('test backup failure')
 monkeypatch.setattr(reset.shutil,'copytree',fail)
 with pytest.raises(OSError):reset.execute(owner,plan['plan_id'],code,'RESET ACADEMIC WEBSITE')
 with reset.connection() as db:assert db.execute('SELECT COUNT(*) FROM app_users').fetchone()[0]==2
 assert not reset.RESETTING


def test_selecting_all_data_retains_only_owner_in_disposable_database(sandbox):
 owner,root=sandbox
 sync_private=root/'private/academic-sync';sync_private.mkdir(parents=True);(sync_private/'instance.json').write_text('{"id":"old-lineage"}')
 plan,code=issue(owner,list(reset.OPTIONS))
 assert plan['can_reset'],plan
 reset.execute(owner,plan['plan_id'],code,'RESET ACADEMIC WEBSITE')
 with reset.connection() as db:
  assert db.execute('SELECT COUNT(*) FROM students').fetchone()[0]==0
  assert db.execute('SELECT COUNT(*) FROM app_users').fetchone()[0]==1
  assert db.execute('PRAGMA foreign_key_check').fetchone() is None
 assert 'old-lineage' not in (sync_private/'instance.json').read_text()
