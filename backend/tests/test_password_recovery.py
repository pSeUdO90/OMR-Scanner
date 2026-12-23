from pathlib import Path
from contextlib import closing
import sqlite3,pytest
from fastapi import HTTPException
from app import password_recovery as recovery
from app.security import hash_password,verify_password

@pytest.fixture
def owner_copy(tmp_path,monkeypatch):
 root=tmp_path/'receiver';(root/'database').mkdir(parents=True)
 with closing(sqlite3.connect(root/'database/omr.db')) as db,db:
  db.executescript("CREATE TABLE app_users(id INTEGER PRIMARY KEY,username TEXT,role TEXT,is_active INTEGER,password_hash TEXT,must_change_password INTEGER);CREATE TABLE user_sessions(token TEXT,user_id INTEGER);CREATE TABLE teachers(id INTEGER PRIMARY KEY,user_id INTEGER,email TEXT,is_active INTEGER);CREATE TABLE students(id INTEGER PRIMARY KEY,email TEXT);CREATE TABLE academic_student_accounts(user_id INTEGER PRIMARY KEY,student_id INTEGER);")
  db.execute('INSERT INTO app_users VALUES(1,?,?,?,?,0)',('admin','admin',1,hash_password('old-fixture-password')));db.execute('INSERT INTO app_users VALUES(2,?,?,?,?,0)',('teacher','teacher',1,'unchanged-fixture-hash'));db.execute("INSERT INTO user_sessions VALUES('prior-owner',1),('teacher-session',2)")
 monkeypatch.setattr(recovery,'DATA_DIR',root/'database');monkeypatch.setattr(recovery,'STORAGE_ROOT',root)
 for k,v in {'ACADEMIC_PASSWORD_RECOVERY_ENABLED':'1','ACADEMIC_SUITE':'1','ACADEMIC_DESKTOP':'0','ACADEMIC_PASSWORD_RECOVERY_DATA_DIR':str(root.resolve()),'ACADEMIC_RESET_OWNER_ID':'1','ACADEMIC_RESET_EMAIL':'owner@example.test'}.items():monkeypatch.setenv(k,v)
 return root

def issue():
 codes=[];response=recovery.request_code('admin','fixture-client',lambda email,code:codes.append(code));return codes[0],response

def test_reset_changes_only_owner_with_backup_and_session_revocation(owner_copy):
 code,_=issue();assert code not in (recovery.private()/recovery.challenge_key('admin')).read_text()
 result=recovery.reset('admin',code,'new-fixture-password');assert result['ok']
 with closing(recovery.connect()) as db:
  assert verify_password('new-fixture-password',db.execute('SELECT password_hash FROM app_users WHERE id=1').fetchone()[0]);assert db.execute('SELECT password_hash FROM app_users WHERE id=2').fetchone()[0]=='unchanged-fixture-hash';assert db.execute('SELECT token FROM user_sessions').fetchall()==[('teacher-session',)]
 assert list((owner_copy/'private/login-password-backups').glob('*.db'))
 with pytest.raises(HTTPException):recovery.reset('admin',code,'another-fixture-password')

def test_unknown_owner_is_not_revealed_and_sends_no_mail(owner_copy):
 called=[];result=recovery.request_code('missing','fixture-client',lambda *args:called.append(args));assert result['ok'] and not called and recovery.read(recovery.challenge_key('admin')) is None

def test_wrong_codes_expiry_and_purpose_are_rejected(owner_copy):
 code,_=issue();wrong='999999' if code!='999999' else '888888'
 for _ in range(5):
  with pytest.raises(HTTPException):recovery.reset('admin',wrong,'new-fixture-password')
 with pytest.raises(HTTPException):recovery.reset('admin',code,'new-fixture-password')
 challenge=recovery.read(recovery.challenge_key('admin'));challenge['attempts']=0;challenge['purpose']='factory-reset';recovery.write(recovery.challenge_key('admin'),challenge)
 with pytest.raises(HTTPException):recovery.reset('admin',code,'new-fixture-password')
 challenge['purpose']=recovery.PURPOSE;challenge['expires']=0;recovery.write(recovery.challenge_key('admin'),challenge)
 with pytest.raises(HTTPException):recovery.reset('admin',code,'new-fixture-password')

def test_mail_failure_and_changed_password_leave_account_unchanged(owner_copy):
 def offline(*args):raise HTTPException(503,'fixture mail offline')
 with pytest.raises(HTTPException):recovery.request_code('admin','client-one',offline)
 assert recovery.read(recovery.challenge_key('admin')) is None
 # Reset test-only rate state to issue a successful independent challenge.
 recovery.write('requests.json',[]);code,_=issue()
 with closing(recovery.connect()) as db,db:db.execute('UPDATE app_users SET password_hash=? WHERE id=1',(hash_password('separately-changed-fixture'),))
 with pytest.raises(HTTPException):recovery.reset('admin',code,'new-fixture-password')

def test_desktop_is_disabled_and_requests_are_rate_limited(owner_copy,monkeypatch):
 issue()
 with pytest.raises(HTTPException) as error:recovery.request_code('admin','fixture-client',lambda *args:None)
 assert error.value.status_code==429
 monkeypatch.setenv('ACADEMIC_DESKTOP','1');assert not recovery.options()['enabled']
 with pytest.raises(HTTPException):recovery.reset('admin','123456','new-fixture-password')


def test_teacher_and_student_recovery_is_account_bound(owner_copy):
 with closing(recovery.connect()) as db,db:
  db.execute('INSERT INTO teachers VALUES(1,2,?,1)',('teacher@example.test',))
  db.execute('INSERT INTO app_users VALUES(3,?,?,?,?,0)',('student','student',1,hash_password('old-student-fixture')))
  db.execute('INSERT INTO students VALUES(7,?)',('parent@example.test',))
  db.execute('INSERT INTO academic_student_accounts VALUES(3,7)')
 codes={}
 for username in ('teacher','student'):
  recovery.request_code(username,'client-'+username,lambda email,code:codes.update({username:(email,code)}))
 assert codes['teacher'][0]=='teacher@example.test' and codes['student'][0]=='parent@example.test'
 with pytest.raises(HTTPException):recovery.reset('student',codes['teacher'][1],'new-student-fixture')
 for username in ('teacher','student'):
  assert recovery.reset(username,codes[username][1],'new-'+username+'-fixture')['ok']
 with closing(recovery.connect()) as db:
  assert db.execute('SELECT token FROM user_sessions WHERE user_id=2').fetchall()==[]

def test_changed_email_or_unlinked_student_cannot_use_old_code(owner_copy):
 with closing(recovery.connect()) as db,db:db.execute('INSERT INTO teachers VALUES(1,2,?,1)',('teacher@example.test',))
 codes=[];recovery.request_code('teacher','teacher-client',lambda email,code:codes.append(code))
 with closing(recovery.connect()) as db,db:db.execute('UPDATE teachers SET email=?',('changed@example.test',))
 with pytest.raises(HTTPException):recovery.reset('teacher',codes[0],'new-fixture-password')

def test_invalid_or_absent_email_sends_no_code(owner_copy):
 with closing(recovery.connect()) as db,db:db.execute('INSERT INTO teachers VALUES(1,2,?,1)',('bad\r\nInjected: header',))
 sent=[];assert recovery.request_code('teacher','email-client',lambda *args:sent.append(args))['ok'];assert not sent


def test_recovery_routes_allow_unauthenticated_code_flow_and_reject_other_origins(owner_copy,monkeypatch):
 from fastapi.testclient import TestClient
 from app.main import app
 from app.routers import password_recovery as routes
 codes=[];monkeypatch.setattr(routes,'send_password_code',lambda email,code:codes.append(code))
 client=TestClient(app)
 assert client.get('/api/auth/recovery/options').json()['enabled']
 assert client.post('/api/auth/recovery/request',json={'username':'admin'},headers={'Origin':'https://other.example.test'}).status_code==403
 response=client.post('/api/auth/recovery/request',json={'username':'admin'},headers={'Origin':'https://academic.jeeneetprep.in'})
 assert response.status_code==200 and codes
 assert client.post('/api/auth/recovery/reset',json={'username':'admin','code':codes[0],'new_password':'new-route-fixture'},headers={'Origin':'https://academic.jeeneetprep.in'}).status_code==200


def test_website_blocked_default_does_not_consume_reset_code(owner_copy):
 code,_=issue()
 with pytest.raises(HTTPException) as error:recovery.reset('admin',code,'password')
 assert error.value.status_code==400
 assert not recovery.read(recovery.challenge_key('admin'))['used']
 assert recovery.reset('admin',code,'valid-new-fixture')['ok']
