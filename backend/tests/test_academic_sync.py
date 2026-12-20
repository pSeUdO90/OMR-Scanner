"""Two independent disposable databases; never the connected academic dataset."""
import base64
from contextlib import contextmanager
import copy
import hashlib
import json
from pathlib import Path
import sqlite3

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine

from app import academic_sync as sync
from app.database import Base
from app.main import app

@pytest.fixture
def copies(tmp_path,monkeypatch):
 monkeypatch.setattr(sync,'EXPORTS',{})
 roots={}
 for name in ('local','website'):
  root=tmp_path/name;(root/'database').mkdir(parents=True);(root/'uploads').mkdir()
  engine=create_engine('sqlite:///'+str(root/'database/omr.db'));Base.metadata.create_all(engine)
  with engine.begin() as db:
   db.execute(Base.metadata.tables['app_users'].insert(),{'id':1,'username':'owner','password_hash':'test-only','role':'admin','is_active':True})
   db.execute(Base.metadata.tables['subjects'].insert(),{'id':1,'name':'Physics'})
  engine.dispose();roots[name]=root
 @contextmanager
 def use(name):
  root=roots[name]
  with monkeypatch.context() as patch:
   for key,value in {'DATA_DIR':root/'database','UPLOAD_DIR':root/'uploads','STORAGE_ROOT':root,'PRIVATE':root/'private/academic-sync'}.items():patch.setattr(sync,key,value)
   yield root
 yield use

def sql(text,args=()):
 with sync.connect_db() as db:db.execute(text,args)

def test_category_transaction_keeps_unselected_data_and_backups(copies):
 with copies('website'):
  sql("UPDATE subjects SET name='Physics' WHERE id=1")
  sql("INSERT INTO students (id,roll_no,name,gender,class_name,section,session) VALUES (1,'001','Student One','M','11','A','2026')")
  doc,_=sync.snapshot('masters')
 with copies('local') as root:
  before=sync.manifest(['masters'])['masters']['digest']
  result=sync.apply_documents([doc],{'masters':before})
  assert result['ok']
  with sync.connect_db() as db:
   assert db.execute('SELECT roll_no FROM students').fetchone()[0]=='001'
   assert db.execute('SELECT username FROM app_users').fetchone()[0]=='owner'
  assert (root/'private/academic-sync/backups'/result['backup']).is_file()
  assert sync.fingerprint(sync.snapshot('masters')[0])==sync.fingerprint(doc)

def test_changed_destination_stops_before_replacement(copies):
 with copies('website'):doc,_=sync.snapshot('masters')
 with copies('local'):
  previous=sync.manifest(['masters'])['masters']['digest'];sql("UPDATE subjects SET name='Chemistry' WHERE id=1")
  with pytest.raises(HTTPException,match='') as error:sync.apply_documents([doc],{'masters':previous})
  assert error.value.status_code==409
  with sync.connect_db() as db:assert db.execute('SELECT name FROM subjects').fetchone()[0]=='Chemistry'

def test_reused_student_id_never_reassigns_a_login(copies):
 for name,roll in [('website','001'),('local','002')]:
  with copies(name):sql("INSERT INTO students (id,roll_no,name,gender,class_name,section,session) VALUES (1,?,'Student','M','11','A','2026')",(roll,))
 with copies('website'):doc,_=sync.snapshot('masters')
 with copies('local'):
  before=sync.manifest(['masters'])['masters']['digest']
  with pytest.raises(HTTPException) as error:sync.apply_documents([doc],{'masters':before})
  assert 'identities differ' in error.value.detail
  with sync.connect_db() as db:assert db.execute('SELECT roll_no FROM students').fetchone()[0]=='002'

def test_related_identity_proofs_prevent_wrong_teacher_links(copies):
 with copies('website'):doc,_=sync.snapshot('teachers')
 with copies('local'):
  sql("UPDATE app_users SET username='other-owner' WHERE id=1")
  before=sync.manifest(['teachers'])['teachers']['digest']
  with pytest.raises(HTTPException) as error:sync.apply_documents([doc],{'teachers':before})
  assert 'Related record identities differ' in error.value.detail

def test_media_transfer_checks_hash_and_rejects_traversal(copies):
 content=b'pdf fixture, not confidential';reference=hashlib.sha256(content).hexdigest()+'.pdf'
 with copies('local'):
  result=sync.receive_chunk(reference,0,len(content),base64.b64encode(content[:5]).decode());assert not result['complete']
  result=sync.receive_chunk(reference,5,len(content),base64.b64encode(content[5:]).decode());assert result['complete']
  assert sync.media_path(reference).read_bytes()==content
  with pytest.raises(HTTPException):sync.media_path('../outside.pdf')
  bad='0'*64+'.pdf'
  with pytest.raises(HTTPException):sync.receive_chunk(bad,0,3,base64.b64encode(b'bad').decode())
  assert not sync.media_path(bad).exists()

def test_media_paths_are_portable_without_disclosing_local_paths(copies):
 with copies('website') as root:
  path=root/'uploads/sheet.png';path.write_bytes(b'fixture')
  files={};paths={};row=sync.portable({'sample_path':str(path)},files,paths,[root.resolve()])
  assert row['sample_path'].startswith('academic-file:')
  assert str(root) not in json.dumps([row,files])
  secret=root/'private/token.json';secret.parent.mkdir();secret.write_text('{}')
  with pytest.raises(HTTPException):sync.portable({'sample_path':str(secret)},{},{},[root.resolve()])

def test_account_import_revokes_sessions_and_preserves_passwords(copies):
 with copies('website'):
  sql("UPDATE app_users SET password_hash='new-test-hash' WHERE id=1");doc,_=sync.snapshot('accounts')
 with copies('local'):
  result=sync.apply_documents([doc],{'accounts':sync.manifest(['accounts'])['accounts']['digest']})
  assert result['relogin']
  with sync.connect_db() as db:assert db.execute('SELECT password_hash FROM app_users').fetchone()[0]=='new-test-hash'

def test_account_import_cannot_remove_last_admin(copies):
 with copies('website'):
  sql("UPDATE app_users SET role='teacher' WHERE id=1");doc,_=sync.snapshot('accounts')
 with copies('local'):
  with pytest.raises(HTTPException):sync.apply_documents([doc],{'accounts':sync.manifest(['accounts'])['accounts']['digest']})
  with sync.connect_db() as db:assert db.execute('SELECT role FROM app_users').fetchone()[0]=='admin'

def test_empty_or_unrecognized_categories_are_rejected():
 for value in [[],['private'],['accounts','accounts']]:
  with pytest.raises(HTTPException):sync.tables_for(value)

@pytest.mark.skipif(__import__('sys').platform!='win32',reason='Windows DPAPI')
def test_saved_session_uses_windows_user_protection():
 token='fixture-session-not-a-real-credential';protected=sync.encrypt_token(token)
 assert token not in protected and sync.decrypt_token(protected)==token

def test_sync_wire_endpoints_require_an_administrator():
 client=TestClient(app)
 assert client.get('/api/academic-sync/status').status_code==401
 assert client.post('/api/academic-sync/wire/manifest',json={'groups':['masters']}).status_code==401

def test_actual_two_way_sync_uses_baseline_and_stops_conflicts(copies,monkeypatch):
 class Website:
  def close(self):pass
  def request(self,method,path,body=None,**kwargs):
   with copies('website'):
    if path.endswith('/operation'):return {'operation_id':'0'*32}
    if path.endswith('/operation-status'):return {'ok':True}
    if path.endswith('/identity'):return {'instance':sync.instance_id(),'protocol':sync.PROTOCOL}
    if path.endswith('/manifest'):return {'instance':sync.instance_id(),'groups':sync.manifest(body['groups'])}
    if path.endswith('/snapshot'):return sync.snapshot(body['group'])[0]
    if path.endswith('/apply'):return sync.apply_documents(body['documents'],body['expected'])
    if path.endswith('/preflight'):return sync.apply_documents(body['documents'],body['expected'],dry_run=True)
    if path.endswith('/prepare-media'):return sync.prepare_media(body['documents'])
    raise AssertionError(path)
 with copies('website'):identity=sync.instance_id()
 with copies('local'):
  monkeypatch.setattr(sync,'remote_connection',lambda:(Website(),{'instance':identity}))
  first=sync.preview(['masters']);assert first['rows'][0]['action']=='same'
  sync.synchronize(first['id'],{})
  sql("INSERT INTO students (id,roll_no,name,gender,class_name,section,session) VALUES (1,'001','Student One','M','11','A','2026')")
  push=sync.preview(['masters']);assert push['rows'][0]['action']=='push'
  sync.synchronize(push['id'],{})
 with copies('website'):sql("UPDATE students SET name='Updated online' WHERE id=1")
 with copies('local'):
  pull=sync.preview(['masters']);assert pull['rows'][0]['action']=='pull'
  sync.synchronize(pull['id'],{})
  with sync.connect_db() as db:assert db.execute('SELECT name FROM students').fetchone()[0]=='Updated online'
  sql("UPDATE students SET name='Local concurrent change' WHERE id=1")
 with copies('website'):sql("UPDATE students SET name='Website concurrent change' WHERE id=1")
 with copies('local'):
  conflict=sync.preview(['masters']);assert conflict['rows'][0]['action']=='review'
  with pytest.raises(HTTPException):sync.synchronize(conflict['id'],{})
  with sync.connect_db() as db:assert db.execute('SELECT name FROM students').fetchone()[0]=='Local concurrent change'
  sync.synchronize(conflict['id'],{'masters':'pull'})
  with sync.connect_db() as db:assert db.execute('SELECT name FROM students').fetchone()[0]=='Website concurrent change'

def test_portable_layout_file_imports_and_hashes_match(copies):
 with copies('website') as root:
  image=root/'uploads/layout.png';image.write_bytes(b'layout-image-fixture')
  engine=create_engine('sqlite:///'+str(root/'database/omr.db'))
  with engine.begin() as db:db.execute(Base.metadata.tables['omr_layouts'].insert(),{'id':1,'slug':'portable','name':'Portable','total_questions':1,'options':'ABCD','config_json':'{}','sample_path':str(image)})
  engine.dispose();document,paths=sync.snapshot('exams');reference=next(iter(document['files']));content=paths[reference].read_bytes()
 with copies('local'):
  sync.receive_chunk(reference,0,len(content),base64.b64encode(content).decode())
  result=sync.apply_documents([document],{'exams':sync.manifest(['exams'])['exams']['digest']})
  assert result['ok']
  with sync.connect_db() as db:path=Path(db.execute('SELECT sample_path FROM omr_layouts').fetchone()[0])
  assert path.read_bytes()==content and path.is_relative_to(sync.UPLOAD_DIR)
  assert sync.fingerprint(sync.snapshot('exams')[0])==sync.fingerprint(document)

def test_account_deletion_requiring_other_records_rolls_back(copies):
 with copies('website'):document,_=sync.snapshot('masters')
 with copies('local'):
  sql("INSERT INTO students (id,roll_no,name,gender,class_name,section,session) VALUES (1,'001','Protected student','M','11','A','2026')")
  sql('INSERT INTO academic_student_accounts (user_id,student_id) VALUES (1,1)')
  before=sync.manifest(['masters'])['masters']['digest']
  with pytest.raises(HTTPException):sync.apply_documents([document],{'masters':before})
  assert sync.manifest(['masters'])['masters']['digest']==before

def test_import_cannot_install_an_arbitrary_computer_path(copies):
 with copies('website') as root:
  engine=create_engine('sqlite:///'+str(root/'database/omr.db'))
  with engine.begin() as db:db.execute(Base.metadata.tables['omr_layouts'].insert(),{'id':1,'slug':'portable','name':'Portable','total_questions':1,'options':'ABCD','config_json':'{}'})
  engine.dispose();document,_=sync.snapshot('exams')
  document['tables']['omr_layouts'][0]['sample_path']='C:/Windows/private-file.txt'
  with pytest.raises(HTTPException):sync.validate_document(document)

def test_remote_obeys_live_relay_protocol(monkeypatch):
 import httpx
 seen=[]
 def respond(request):
  seen.append(request)
  if len(seen)==1:
   assert request.headers['origin']==sync.DESTINATION
   assert request.headers['x-academic-fetch']=='1'
   assert request.headers['authorization']=='Bearer fixture-only'
   return httpx.Response(202,json={'academic_request':'fixture-request','ticket':'fixture-ticket'})
  assert request.url.params['bridge']=='result' and request.headers['x-academic-ticket']=='fixture-ticket'
  return httpx.Response(200,json={'ok':True})
 remote=sync.Remote('fixture-only');remote.client.close();remote.client=httpx.Client(transport=httpx.MockTransport(respond))
 monkeypatch.setattr(sync.time,'sleep',lambda _:None)
 try:assert remote.request('POST','/api/academic-sync/wire/manifest',{'groups':['masters']})=={'ok':True}
 finally:remote.close()
