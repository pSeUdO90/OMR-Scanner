import copy,json
from pathlib import Path
import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from app import academic_sync as sync
from app.database import Base
from test_academic_sync import copies,sql

def mock_remote(monkeypatch,responder):
 original=sync.Remote
 def create(token):
  remote=original(token);remote.client.close();remote.client=httpx.Client(transport=httpx.MockTransport(responder));return remote
 monkeypatch.setattr(sync,'Remote',create)

def test_connection_identifies_offline_computer_without_waiting_for_queue(copies,monkeypatch):
 calls=[]
 def respond(request):
  calls.append(request);return httpx.Response(200,json={'online':False})
 mock_remote(monkeypatch,respond)
 with copies('local'):result=sync.test_connection()
 assert not result['ok'] and result['website_reachable'] and not result['backend_ready'] and len(calls)==1

def test_connection_ready_without_saved_login(copies,monkeypatch):
 def respond(request):return httpx.Response(200,json={'online':True} if request.url.path.startswith('/connection/') else {'ok':True})
 mock_remote(monkeypatch,respond)
 with copies('local'):result=sync.test_connection()
 assert result['ok'] and result['backend_ready'] and not result['signed_in'] and result['elapsed_ms']>=0

def test_connection_timeout_reports_failure_instead_of_hanging(copies,monkeypatch):
 def respond(request):raise httpx.ConnectTimeout('fixture timeout')
 mock_remote(monkeypatch,respond)
 with copies('local'):result=sync.test_connection()
 assert not result['ok'] and 'timed out' in result['message']

def test_valid_preflight_rolls_back_all_records_and_creates_no_backup(copies):
 with copies('website'):
  sql("INSERT INTO students (id,roll_no,name,gender,class_name,section,session) VALUES (1,'001','New student','M','11','A','2026')");doc,_=sync.snapshot('masters')
 with copies('local'):
  before=sync.manifest(['masters'])['masters']['digest'];result=sync.apply_documents([doc],{'masters':before},dry_run=True)
  assert result['preflight'] and sync.manifest(['masters'])['masters']['digest']==before
  assert not (sync.PRIVATE/'backups').exists()

def test_preflight_blocks_account_removal_before_media_or_backup(copies):
 with copies('website'):document,_=sync.snapshot('accounts')
 with copies('local'):
  sql("INSERT INTO app_users (id,username,password_hash,display_name,role,is_active,must_change_password,created_at) VALUES (2,'student-login','fixture','Student','student',1,0,'2026-12-20')")
  before=sync.manifest(['accounts'])['accounts']['digest']
  with pytest.raises(HTTPException) as error:sync.apply_documents([document],{'accounts':before},dry_run=True)
  assert 'will not remove existing accounts' in error.value.detail and not (sync.PRIVATE/'backups').exists()
  assert sync.manifest(['accounts'])['accounts']['digest']==before

def test_existing_original_media_is_reused_without_network_transfer(copies,monkeypatch):
 documents=[]
 for name in ('website','local'):
  with copies(name) as root:
   path=root/'uploads'/('original-'+name+'.png');path.write_bytes(b'identical existing scan')
   engine=create_engine('sqlite:///'+str(root/'database/omr.db'))
   with engine.begin() as db:db.execute(Base.metadata.tables['omr_layouts'].insert(),{'id':1,'slug':'same-layout','name':'Same layout','total_questions':1,'options':'ABCD','config_json':'{}','sample_path':str(path)})
   engine.dispose();documents.append(sync.snapshot('exams')[0])
 with copies('local'):
  prepared=sync.prepare_media([documents[0]])
  assert prepared['missing']==0 and len(prepared['present'])==1
  class NoUpload:
   def request(self,*args,**kwargs):raise AssertionError('Existing file was uploaded')
  sync.transfer(None,NoUpload(),documents[0],paths={},present=prepared['present'])

def test_download_chunks_do_not_rehash_entire_category(copies,monkeypatch):
 with copies('website') as root:
  path=root/'uploads/layout.png';path.write_bytes(b'chunk fixture')
  engine=create_engine('sqlite:///'+str(root/'database/omr.db'))
  with engine.begin() as db:db.execute(Base.metadata.tables['omr_layouts'].insert(),{'id':1,'slug':'same-layout','name':'Same layout','total_questions':1,'options':'ABCD','config_json':'{}','sample_path':str(path)})
  engine.dispose();original=sync.snapshot;calls=[]
  def counted(group,*args,**kwargs):calls.append(group);return original(group,*args,**kwargs)
  monkeypatch.setattr(sync,'snapshot',counted)
  document=sync.export_snapshot('exams');reference=next(iter(document['files']));digest=sync.fingerprint(document)
  assert sync.export_media('exams',digest,reference,0)
  assert sync.export_media('exams',digest,reference,4)
  assert calls==['exams']
