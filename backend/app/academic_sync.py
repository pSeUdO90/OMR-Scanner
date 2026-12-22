"""Administrator-operated, category-level, two-way Academic Studio synchronization.

Copies retain separate databases. A shared baseline detects concurrent edits;
there is no automatic last-writer-wins merge. Media is content addressed and
never replaces an existing file. Sessions and machine configuration stay local.
"""
from __future__ import annotations

import base64
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import threading
import time
from uuid import uuid4
from contextvars import ContextVar

import httpx
from fastapi import HTTPException

from .database import Base, DATA_DIR, STORAGE_ROOT, UPLOAD_DIR

DESTINATION = 'https://academic.jeeneetprep.in'
GROUPS = {
 'masters': ('Academic masters and students', ['subjects','students','academic_classes','academic_sections']),
 'accounts': ('Student and teacher login accounts', ['app_users','academic_student_accounts']),
 'teachers': ('Teachers and allocations', ['teachers','teacher_assignments']),
 'syllabus': ('Syllabus library', ['syllabus_curricula','syllabus_nodes']),
 'exams': ('Exam catalog, rosters and OMR layouts', ['omr_layouts','exams','exam_subject_maps','exam_syllabi','exam_templates','exam_rosters','exam_roster_members','exam_audit_events']),
 'teaching': ('Syllabus workspace, question bank, tags and menu visibility', ['academic_documents','exam_question_mappings','question_concepts','question_mapping_audit','question_bank_questions','question_tag_requests','online_tag_snapshots','online_tag_reviews']),
 'results': ('Sheets, results and student learning records', ['exam_sheets','sheet_question_results','student_historical_tests','student_report_reviews','student_profile_goals','student_concept_states','student_question_reflections','sheet_cohort_snapshots','student_study_actions','student_performance_attempts']),
 'analytics': ('Analytics settings, reports and follow-up', ['analytics_settings_versions','analytics_exam_overrides','analytics_report_jobs','analytics_interventions','analytics_diagnoses','analytics_targets','analytics_guidance_entries','analytics_notes']),
}
PRIVATE = STORAGE_ROOT / 'private' / 'academic-sync'
LOCK = threading.RLock()
PROGRESS_ID = ContextVar('academic_sync_progress_id', default=None)
CHUNK = 2 * 1024 * 1024
MAX_FILE = 512 * 1024 * 1024
PROTOCOL = 2
EXPORTS = {}
EXPORT_LOCK = threading.Lock()
SUFFIXES = {'.png','.jpg','.jpeg','.webp','.gif','.pdf','.csv','.xlsx','.svg','.json','.txt'}
# A reused numeric ID must never silently link another student's result/account.
IDENTITIES = {'students':('roll_no',), 'app_users':('username',), 'subjects':('name',),
 'academic_classes':('name',), 'academic_sections':('class_id','name'),
 'syllabus_curricula':('identity_key',), 'syllabus_nodes':('curriculum_id','subject_id','parent_key','name_key'),
 'omr_layouts':('slug',), 'exams':('name','exam_date'), 'teachers':('user_id',)}
DEPENDENCIES={'masters':[], 'accounts':['masters'], 'teachers':['masters','accounts'],
 'syllabus':['masters'], 'exams':['masters','accounts','teachers','syllabus'],
 'teaching':['masters','accounts','teachers','syllabus','exams'],
 'results':['masters','accounts','teachers','syllabus','exams'],
 'analytics':['masters','accounts','teachers','syllabus','exams','results']}

def fail(message, status=409):
 raise HTTPException(status,message)

def canonical(value):
 return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()

def fingerprint(value):
 return hashlib.sha256(canonical(value)).hexdigest()

def file_hash(path):
 with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def read_private(name, default=None):
 try:return json.loads((PRIVATE/name).read_text(encoding='utf-8'))
 except FileNotFoundError:return default

def write_private(name, value):
 PRIVATE.mkdir(parents=True,exist_ok=True)
 temporary=PRIVATE/(name+'.'+uuid4().hex+'.tmp')
 temporary.write_bytes(canonical(value));temporary.replace(PRIVATE/name)

def instance_id():
 with LOCK:
  value=read_private('instance.json')
  if not value:value={'id':str(uuid4())};write_private('instance.json',value)
  return value['id']

def tables_for(groups):
 if not groups or len(groups)!=len(set(groups)) or any(g not in GROUPS for g in groups):fail('Choose one or more supported sync categories.',400)
 return [t for g in groups for t in GROUPS[g][1] if t in Base.metadata.tables]

class ClosingConnection(sqlite3.Connection):
 def __exit__(self,*args):
  try:return super().__exit__(*args)
  finally:self.close()

def connect_db():
 connection=sqlite3.connect(DATA_DIR/'omr.db',timeout=30,factory=ClosingConnection)
 connection.row_factory=sqlite3.Row
 return connection

def portable(row, files, paths, roots):
 result=dict(row)
 for key,value in result.items():
  if not isinstance(value,str) or not key.endswith('_path') or not value:continue
  path=Path(value)
  if not path.is_absolute():
   candidates=[UPLOAD_DIR/path,STORAGE_ROOT/path,Path(__file__).resolve().parents[2]/path]
   path=next((candidate for candidate in candidates if candidate.is_file()),candidates[0])
  path=path.resolve()
  if (not any(path.is_relative_to(root) for root in roots) or path.suffix.lower() not in SUFFIXES
      or path.is_relative_to((STORAGE_ROOT/'private').resolve()) or path.is_relative_to(DATA_DIR.resolve())):
   fail('A selected record references media outside the permitted data folders. Review its file location first.')
  if not path.is_file():fail('A selected record has a missing media file. Restore it before synchronizing.')
  size=path.stat().st_size
  if size>MAX_FILE:fail('A selected file exceeds the 512 MB sync limit.')
  digest=file_hash(path);suffix=path.suffix.lower();reference=digest+suffix
  files[reference]={'sha256':digest,'size':size,'suffix':suffix};paths[reference]=path
  result[key]='academic-file:'+reference
 return result

def snapshot(group, connection=None):
 tables=tables_for([group]);owned=connection is None;db=connection or connect_db()
 try:
  if owned:db.execute('BEGIN')
  rows={};files={};paths={}
  roots=[UPLOAD_DIR.resolve(),STORAGE_ROOT.resolve()]
  setting=db.execute('SELECT processed_images_dir FROM app_settings LIMIT 1').fetchone()
  if setting and setting[0]:roots.append(Path(setting[0]).resolve())
  for name in tables:
   table=Base.metadata.tables[name];order=','.join('"'+c.name+'"' for c in table.primary_key)
   rows[name]=[portable(row,files,paths,roots) for row in db.execute(f'SELECT * FROM "{name}" ORDER BY {order}')]
  identities={}
  for dependency in DEPENDENCIES[group]:
   for name in GROUPS[dependency][1]:
    if name not in IDENTITIES or name not in Base.metadata.tables:continue
    keys=[c.name for c in Base.metadata.tables[name].primary_key]
    fields=list(dict.fromkeys(keys+list(IDENTITIES[name])))
    identities[name]=[dict(row) for row in db.execute('SELECT '+','.join('"'+k+'"' for k in fields)+' FROM "'+name+'" ORDER BY '+','.join('"'+k+'"' for k in keys))]
  document={'schema':1,'group':group,'tables':rows,'files':files,'identities':identities}
  return document,paths
 finally:
  if owned:db.close()

def summarize(doc):
 return {'digest':fingerprint(doc),'records':sum(map(len,doc['tables'].values())), 'files':len(doc['files'])}

def manifest(groups, connection=None):
 return {group:summarize(snapshot(group,connection)[0]) for group in groups}

def validate_document(document):
 if not isinstance(document,dict) or document.get('schema')!=1:fail('Unsupported sync snapshot.',400)
 group=document.get('group');names=tables_for([group])
 if set(document.get('tables',{}))!=set(names) or not isinstance(document.get('files'),dict) or not isinstance(document.get('identities'),dict):fail('Snapshot categories do not match.',400)
 for name,rows in document['tables'].items():
  columns={c.name for c in Base.metadata.tables[name].columns}
  if not isinstance(rows,list) or any(not isinstance(r,dict) or set(r)!=columns for r in rows):fail('Snapshot columns differ. Update both applications first.',400)
  for row in rows:
   for key,value in row.items():
    if key.endswith('_path') and value:
     if not isinstance(value,str) or not value.startswith('academic-file:') or value.removeprefix('academic-file:') not in document['files']:
      fail('Media paths must reference verified files in this snapshot.',400)
 for reference,info in document['files'].items():
  if (not re.fullmatch(r'[a-f0-9]{64}\.[a-z0-9]+',reference) or info.get('suffix') not in SUFFIXES
      or reference!=info.get('sha256','')+info.get('suffix','') or not isinstance(info.get('size'),int)
      or not 0<=info['size']<=MAX_FILE):fail('Invalid media manifest.',400)

def media_path(reference):
 if not isinstance(reference,str) or not re.fullmatch(r'[a-f0-9]{64}\.[a-z0-9]+',reference) or Path(reference).suffix not in SUFFIXES:fail('Invalid media reference.',400)
 return UPLOAD_DIR/'academic-sync-media'/reference

def receive_chunk(reference, offset, total, data):
 destination=media_path(reference)
 if type(offset)!=int or type(total)!=int or not 0<=offset<=total<=MAX_FILE:fail('Invalid media chunk.',400)
 try:content=base64.b64decode(data,validate=True)
 except Exception:fail('Invalid media encoding.',400)
 if len(content)>CHUNK or offset+len(content)>total:fail('Media chunk exceeds its boundary.',400)
 with LOCK:
  if destination.is_file() and destination.stat().st_size==total and file_hash(destination)==reference.split('.')[0]:return {'complete':True,'offset':total}
  PRIVATE.mkdir(parents=True,exist_ok=True);temporary=PRIVATE/(reference+'.part')
  if offset==0:temporary.write_bytes(b'')
  if not temporary.exists() or temporary.stat().st_size!=offset:fail('Media transfer changed; retry the preview.')
  with temporary.open('ab') as stream:stream.write(content)
  end=offset+len(content)
  if end==total:
   if file_hash(temporary)!=reference.split('.')[0]:temporary.unlink();fail('Media checksum did not match.',400)
   destination.parent.mkdir(parents=True,exist_ok=True);temporary.replace(destination)
  return {'complete':end==total,'offset':end}

def result_account_references(document):
 """Keep the Results wire format; scope account validation on the receiver."""
 references={}
 for name,rows in document['tables'].items():
  table=Base.metadata.tables[name]
  for column in table.columns:
   if not any(fk.target_fullname=='app_users.id' for fk in column.foreign_keys):continue
   for row in rows:
    value=row[column.name]
    if value is None:continue
    if type(value) is not int:fail('A Results record contains an invalid login account ID.',400)
    record=', '.join(f'{key.name}={row[key.name]}' for key in table.primary_key)
    references.setdefault((value,),f'{name} ({record})')
 return references


def apply_documents(documents, expected, *, dry_run=False):
 if not isinstance(documents,list) or any(not isinstance(d,dict) or not isinstance(d.get('group'),str) for d in documents) or len(documents)!=len({d.get('group') for d in documents}):fail('Invalid category selection.',400)
 for doc in documents:validate_document(doc)
 groups=[d['group'] for d in documents];tables=tables_for(groups)
 if set(expected)!=set(groups):fail('A sync preview is required.',400)
 with LOCK,connect_db() as db:
  db.execute('PRAGMA foreign_keys=ON');db.execute('BEGIN IMMEDIATE');db.execute('PRAGMA defer_foreign_keys=ON')
  try:
   current=manifest(groups,db)
   if any(current[g]['digest']!=expected[g] for g in groups):fail('These records changed after preview. Preview again.')
   # A destination backup is complete before its first row changes.
   backup=None
   if not dry_run:
    backup_dir=PRIVATE/'backups';backup_dir.mkdir(parents=True,exist_ok=True)
    backup=backup_dir/(datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid4().hex[:8]+'.db')
    with connect_db() as source,sqlite3.connect(backup) as target:source.backup(target)
   incoming={name:rows for doc in documents for name,rows in doc['tables'].items()}
   catalog_roots={'omr_layouts','exams','exam_templates'} if 'exams' in groups else set()
   incoming_exam_ids={row['id'] for row in incoming.get('exams',[])}
   retained_catalog={name:len({row[0] for row in db.execute('SELECT id FROM "'+name+'"')}-{row['id'] for row in incoming[name]}) for name in catalog_roots}
   if 'app_users' in incoming:
    existing_users={row[0] for row in db.execute('SELECT id FROM app_users')}
    if existing_users-{row['id'] for row in incoming['app_users']}:
     fail('The receiving copy has login accounts missing from the selected source. Sync will not remove existing accounts. Choose the copy containing those accounts as the source, or leave Accounts unselected.')
   for doc in documents:
    allowed={name for dependency in DEPENDENCIES[doc['group']] for name in GROUPS[dependency][1] if name in IDENTITIES}
    if set(doc['identities'])!=allowed:fail('Snapshot record identities are incomplete.',400)
    from .sync_exam_dependencies import scope_exam_dependencies
    required=scope_exam_dependencies(doc,incoming,db,fail)
    result_accounts=result_account_references(doc) if doc['group']=='results' else None
    for name,proofs in doc['identities'].items():
     keys=[c.name for c in Base.metadata.tables[name].primary_key];fields=set(keys)|set(IDENTITIES[name])
     if not isinstance(proofs,list) or any(not isinstance(p,dict) or set(p)!=fields for p in proofs):fail('Invalid record identity proof.',400)
     checking_results_accounts=name=='app_users' and result_accounts is not None
     if checking_results_accounts:
      provided={tuple(proof[k] for k in keys) for proof in proofs}
      missing=set(result_accounts)-provided
      if missing:
       account=min(missing)
       fail(f'Results record {result_accounts[account]} is missing identity proof for login account #{account[0]}.',400)
      proofs=[proof for proof in proofs if tuple(proof[k] for k in keys) in result_accounts]
     elif required is not None:
      needed=required.get(name,set())
      provided={tuple(proof[k] for k in keys) for proof in proofs}
      if not needed<=provided:fail('An incoming exam is missing identity proof for a referenced '+name+' record. Include its related category in the sync.')
      proofs=[proof for proof in proofs if tuple(proof[k] for k in keys) in needed]
     destination={tuple(row[k] for k in keys):row for row in incoming.get(name,[]) } if name in incoming else {tuple(row[k] for k in keys):dict(row) for row in db.execute('SELECT * FROM "'+name+'"')}
     for proof in proofs:
      identity=tuple(proof[k] for k in keys)
      row=destination.get(identity)
      if row is None or any(row[k]!=proof[k] for k in fields):
       if checking_results_accounts:
        fail(f'Results record {result_accounts[identity]} refers to login account #{identity[0]}, which is missing or different on the receiving copy. Reconcile that account before syncing; no records were replaced.')
       fail('Related record identities differ ('+name+'). Sync those categories together or reconcile the copies first.')
   for name,rows in incoming.items():
    keys=[c.name for c in Base.metadata.tables[name].primary_key]
    for row in rows:
     where=' AND '.join('"'+key+'"=?' for key in keys)
     existing=db.execute(f'SELECT * FROM "{name}" WHERE {where}',[row[k] for k in keys]).fetchone()
     if existing and 'exams' in groups and name in GROUPS['exams'][1] and 'exam_id' in row and existing['exam_id']!=row['exam_id'] and existing['exam_id'] not in incoming_exam_ids:
      fail('An incoming catalog row conflicts with a website-only exam. Reconcile that row before syncing; no records were replaced.')
     if existing and any(existing[k]!=row[k] for k in IDENTITIES.get(name,())):
      fail('Record identities differ between copies ('+name+'). Reconcile them before syncing; nothing was replaced.')
   if not dry_run:
    for doc in documents:
     for reference,info in doc['files'].items():
      path=media_path(reference)
      if not path.is_file() or path.stat().st_size!=info['size'] or file_hash(path)!=info['sha256']:fail('A required media file has not finished transferring.')
   # UPSERT keeps referenced IDs stable; deletes are deferred until every new row exists.
   for table in Base.metadata.sorted_tables:
    name=table.name
    if name not in incoming:continue
    keys=[c.name for c in table.primary_key];columns=[c.name for c in table.columns]
    quoted=','.join('"'+c+'"' for c in columns);placeholders=','.join('?' for _ in columns)
    updates=','.join('"'+c+'"=excluded."'+c+'"' for c in columns if c not in keys)
    conflict=','.join('"'+k+'"' for k in keys)
    sql=f'INSERT INTO "{name}" ({quoted}) VALUES ({placeholders}) ON CONFLICT ({conflict}) '+('DO UPDATE SET '+updates if updates else 'DO NOTHING')
    for row in incoming[name]:
     values=[]
     for c in columns:
      value=row[c]
      if isinstance(value,str) and c.endswith('_path') and value.startswith('academic-file:'):
       value=str(media_path(value.removeprefix('academic-file:')))
      values.append(value)
     db.execute(sql,values)
   for table in reversed(Base.metadata.sorted_tables):
    if table.name not in incoming:continue
    if table.name in catalog_roots:continue
    keys=[c.name for c in table.primary_key];keep={tuple(r[k] for k in keys) for r in incoming[table.name]}
    for row in db.execute('SELECT * FROM "'+table.name+'"').fetchall():
     if 'exams' in groups and table.name in GROUPS['exams'][1] and 'exam_id' in row.keys() and row['exam_id'] not in incoming_exam_ids:continue
     row_key=tuple(row[k] for k in keys)
     if row_key not in keep:
      if table.name in IDENTITIES and set(groups)!=set(GROUPS):fail('Removing master identities requires all categories in the same receiving transaction, to protect related records.')
      db.execute('DELETE FROM "'+table.name+'" WHERE '+' AND '.join('"'+k+'"=?' for k in keys),row_key)
   if 'accounts' in groups:
    # Old sessions cannot acquire another account's identity after an import.
    db.execute('DELETE FROM user_sessions');db.execute('DELETE FROM academic_receipts')
    if not db.execute("SELECT 1 FROM app_users WHERE role='admin' AND is_active=1 LIMIT 1").fetchone():fail('At least one active administrator must remain.')
   if db.execute('PRAGMA foreign_key_check').fetchone():fail('Related records are missing. Select their sync categories as well; no records were replaced.')
   if dry_run:
    db.rollback();return {'ok':True,'preflight':True,'groups':groups,'retained_catalog':retained_catalog}
   catalog_version=manifest(['exams'],db)['exams']['digest'] if 'exams' in groups else None
   db.commit()
   return {'ok':True,'groups':groups,'backup':backup.name,'relogin':'accounts' in groups,'catalog_version':catalog_version,'retained_catalog':retained_catalog}
  except sqlite3.IntegrityError:
   db.rollback();fail('The copies have conflicting record links. Reconcile them before syncing; nothing was replaced.')
  except BaseException:
   db.rollback();raise

class Remote:
 def __init__(self, token):
  self.token=token;self.operation_id=None;self.client=httpx.Client(trust_env=False,follow_redirects=False,timeout=75)
 def request(self,method,path,body=None,authenticated=True,*,wait_timeout=180):
  if not path.startswith('/api/'):fail('Invalid academic API request.',400)
  if self.operation_id and isinstance(body,dict) and path.startswith('/api/academic-sync/wire/') and not path.endswith('/operation'):
   body={**body,'operation_id':self.operation_id}
  headers={'Origin':DESTINATION,'X-Academic-Fetch':'1','Accept':'application/json'}
  if authenticated:headers['Authorization']='Bearer '+self.token
  deadline=time.monotonic()+wait_timeout
  response=self.client.request(method,DESTINATION+path,json=body,headers=headers,timeout=min(75,wait_timeout))
  while response.status_code==202:
   pending=response.json()
   if not pending.get('academic_request') or not pending.get('ticket'):break
   if time.monotonic()>deadline:fail('The academic computer did not respond within the time limit. Check the connection, then preview again; do not repeat an uncertain record replacement.',503)
   time.sleep(.4)
   response=self.client.get(DESTINATION+'/connection/academic-rpc.php',params={'bridge':'result','id':pending['academic_request']},headers={'X-Academic-Ticket':pending['ticket']},timeout=max(.1,min(15,deadline-time.monotonic())))
  if response.status_code>=400:
   try:detail=response.json().get('detail','Academic connection failed.')
   except ValueError:detail='Academic connection failed.'
   fail(str(detail),response.status_code if response.status_code in (400,401,403,409,413,503) else 502)
  return response.json()
 def close(self):self.client.close()

def encrypt_token(token):
 # Windows protects the saved session for this Windows user; no password is saved.
 import ctypes
 from ctypes import wintypes
 class Blob(ctypes.Structure):_fields_=[('size',wintypes.DWORD),('data',ctypes.POINTER(ctypes.c_byte))]
 raw=token.encode();buffer=ctypes.create_string_buffer(raw);source=Blob(len(raw),ctypes.cast(buffer,ctypes.POINTER(ctypes.c_byte)));target=Blob()
 if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(source),'Academic Studio',None,None,None,1,ctypes.byref(target)):raise ctypes.WinError()
 try:return base64.b64encode(ctypes.string_at(target.data,target.size)).decode()
 finally:ctypes.windll.kernel32.LocalFree(target.data)

def decrypt_token(value):
 import ctypes
 from ctypes import wintypes
 class Blob(ctypes.Structure):_fields_=[('size',wintypes.DWORD),('data',ctypes.POINTER(ctypes.c_byte))]
 raw=base64.b64decode(value);buffer=ctypes.create_string_buffer(raw);source=Blob(len(raw),ctypes.cast(buffer,ctypes.POINTER(ctypes.c_byte)));target=Blob()
 if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(source),None,None,None,None,1,ctypes.byref(target)):raise ctypes.WinError()
 try:return ctypes.string_at(target.data,target.size).decode()
 finally:ctypes.windll.kernel32.LocalFree(target.data)

def remote_connection():
 settings=read_private('connection.json')
 if not settings:fail('Connect an academic website administrator account first.',400)
 try:return Remote(decrypt_token(settings['token'])),settings
 except OSError:fail('This Windows user cannot open the saved connection. Connect again.',401)

def pair(username,password):
 remote=Remote('')
 try:
  login=remote.request('POST','/api/auth/login',{'username':username,'password':password},False)
  remote.token=login.get('token','')
  if not remote.token:fail('The website did not issue a login session.',401)
  identity=remote.request('GET','/api/academic-sync/wire/identity')
  if identity['instance']==instance_id():fail('This is already the live academic database. Use it directly; no sync is needed.')
  write_private('connection.json',{'token':encrypt_token(remote.token),'instance':identity['instance'],'username':username})
  return {'connected':True,'destination':DESTINATION,'username':username}
 finally:remote.close()

def preview(groups, *, track=False):
 remote=None
 try:
  tables_for(groups)
  write_private('preview.json',None)
  remote,settings=remote_connection()
  progress('Checking the website for changes')
  remote_manifest=remote.request('POST','/api/academic-sync/wire/manifest',{'groups':groups})
  if remote_manifest['instance']!=settings['instance']:fail('The destination database changed. Connect again before syncing.')
  base=read_private('baseline.json',{}).get(settings['instance'],{})
  rows=[]
  for index,group in enumerate(groups):
   label=GROUPS[group][0]
   progress('Reading records and checking files on this computer',group=label,step_done=index,step_total=len(groups))
   document,_=snapshot(group)
   local=summarize(document);website=remote_manifest['groups'][group]
   a=local['digest'];b=website['digest'];previous=base.get(group)
   old_local=previous.get('local') if isinstance(previous,dict) else previous
   old_website=previous.get('website') if isinstance(previous,dict) else previous
   action='same' if a==b or (group=='exams' and a==old_local and b==old_website) else 'push' if old_website==b else 'pull' if old_local==a else 'review'
   row={'group':group,'label':label,'local':local,'website':website,'action':action}
   if track and a!=b:
    from .sync_changes import compare
    progress('Reading website record details',group=label,step_done=index,step_total=len(groups))
    incoming=remote.request('POST','/api/academic-sync/wire/snapshot',{'group':group})
    if fingerprint(incoming)!=b:fail('Website records changed during the check. Run Check Changes again.')
    validate_document(incoming)
    if incoming['group']!=group:fail('The website returned an unexpected category.')
    progress('Comparing records and file fingerprints',group=label,step_done=index,step_total=len(groups))
    row['changes']=compare(document,incoming)
   rows.append(row)
  plan={'id':secrets.token_urlsafe(24),'created':time.time(),'instance':settings['instance'],'rows':rows}
  write_private('preview.json',plan)
  progress('Changes checked' if track else 'Preview ready',step_done=len(groups),step_total=len(groups),complete=True)
  return plan
 except Exception as error:
  message=str(error.detail) if isinstance(error,HTTPException) else 'Could not check changes. Test the connection and retry.'
  progress('Stopped with an error',complete=True,error=message)
  raise
 finally:
  if remote is not None:remote.close()

def progress(phase,**details):
 key=PROGRESS_ID.get()
 write_private('progress.json',{'operation_id':key,'phase':phase,'updated':time.time(),**details})

def test_connection():
 started=time.monotonic();result={'ok':False,'website_reachable':False,'backend_ready':False,'signed_in':False}
 remote=Remote('')
 try:
  response=remote.client.get(DESTINATION+'/connection/academic-rpc.php?bridge=status',timeout=5)
  response.raise_for_status();state=response.json();result['website_reachable']=True
  if not state.get('online'):
   result['message']='Website reachable. The academic backend computer is offline or reconnecting.';return result
  result['backend_ready']=bool(remote.request('GET','/api/ready',authenticated=False,wait_timeout=6).get('ok'))
  if not result['backend_ready']:result['message']='Website reachable, but its academic backend is not ready.';return result
  settings=read_private('connection.json')
  if not settings:result['message']='Website and academic backend are ready. Connect your website administrator account to enable sync.';result['ok']=True;return result
  remote.token=decrypt_token(settings['token'])
  identity=remote.request('GET','/api/academic-sync/wire/identity',wait_timeout=6)
  result['signed_in']=True;result['protocol']=identity.get('protocol',1)
  if identity['instance']!=settings['instance']:result['message']='The destination database changed. Disconnect and connect again.';return result
  if result['protocol']<PROTOCOL:result['message']='The website receiver needs the latest Academic Studio update.';return result
  result['ok']=True;result['message']='Website, academic backend and administrator session are ready.'
 except HTTPException as error:result['message']=str(error.detail)
 except (httpx.HTTPError,ValueError,OSError):result['message']='Connection test failed or timed out. Check internet access and the academic backend computer.'
 finally:
  remote.close();result['elapsed_ms']=round((time.monotonic()-started)*1000)
 return result

def export_snapshot(group):
 document,paths=snapshot(group)
 with EXPORT_LOCK:EXPORTS[group]={'digest':fingerprint(document),'paths':paths,'expires':time.monotonic()+900}
 return document

def export_media(group,digest,reference,offset):
 with EXPORT_LOCK:entry=EXPORTS.get(group)
 if not entry or entry['expires']<time.monotonic() or entry['digest']!=digest:
  export_snapshot(group)
  with EXPORT_LOCK:entry=EXPORTS[group]
 if entry['digest']!=digest:fail('The source changed during file transfer. Preview again.')
 path=entry['paths'].get(reference)
 if path is None:fail('Media is not part of this category.',404)
 if offset<0 or offset>path.stat().st_size:fail('Invalid media offset.',400)
 with path.open('rb') as stream:stream.seek(offset);return base64.b64encode(stream.read(CHUNK)).decode()

def prepare_media(documents):
 for document in documents:validate_document(document)
 wanted={ref:info for document in documents for ref,info in document['files'].items()};present=[];needed={}
 for ref,info in wanted.items():
  path=media_path(ref)
  if path.is_file() and path.stat().st_size==info['size'] and file_hash(path)==info['sha256']:present.append(ref)
  else:needed[ref]=info
 if needed:
  # Hash each existing category once, rather than once per network chunk.
  available={}
  for group in GROUPS:
   try:_,paths=snapshot(group)
   except HTTPException:continue
   available.update({ref:path for ref,path in paths.items() if ref in needed})
  for ref,info in needed.items():
   source=available.get(ref)
   if source is None:continue
   target=media_path(ref);target.parent.mkdir(parents=True,exist_ok=True)
   temporary=target.with_name(target.name+'.'+uuid4().hex+'.tmp')
   try:
    shutil.copyfile(source,temporary)
    if temporary.stat().st_size!=info['size'] or file_hash(temporary)!=info['sha256']:fail('Existing media changed. Preview again.')
    temporary.replace(target);present.append(ref)
   finally:temporary.unlink(missing_ok=True)
 return {'present':present,'missing':len(wanted)-len(present)}

def transfer(source,target,document,paths=None,present=None):
 present=present if isinstance(present,set) else set(present or [])
 digest=fingerprint(document) if source is not None else None
 for index,(reference,info) in enumerate(document['files'].items(),1):
  if reference in present:
   progress('Reusing a verified file',group=GROUPS[document['group']][0],file=index,files=len(document['files']))
   continue
  total=info['size'];offset=0
  progress('Transferring files',group=GROUPS[document['group']][0],file=index,files=len(document['files']),bytes=0,total_bytes=total)
  while offset<total or total==0 and offset==0:
   if source is None:
    with paths[reference].open('rb') as stream:stream.seek(offset);data=base64.b64encode(stream.read(CHUNK)).decode()
   else:
    chunk=source.request('POST','/api/academic-sync/wire/read-media',{'group':document['group'],'reference':reference,'offset':offset,'digest':digest})
    data=chunk['data']
   result=receive_chunk(reference,offset,total,data) if target is None else target.request('POST','/api/academic-sync/wire/write-media',{'reference':reference,'offset':offset,'total':total,'data':data,'protocol':PROTOCOL})
   offset=result['offset']
   progress('Transferring files',group=GROUPS[document['group']][0],file=index,files=len(document['files']),bytes=offset,total_bytes=total)
   if result['complete']:break
  present.add(reference)

def synchronize(plan_id,choices):
 # Validate the entire receiving transaction before uploading any media.
 with LOCK:
  plan=read_private('preview.json')
  if not plan or not secrets.compare_digest(str(plan_id),plan['id']) or time.time()-plan['created']>900:fail('The preview expired. Preview again.')
  if not isinstance(choices,dict) or set(choices)-{r['group'] for r in plan['rows']}:fail('Invalid sync choices.',400)
  remote,settings=remote_connection()
  try:
   progress('Checking destination')
   identity=remote.request('GET','/api/academic-sync/wire/identity',wait_timeout=20)
   if identity.get('protocol',1)<PROTOCOL:fail('Update the academic website receiver before syncing.')
   if settings['instance']!=plan['instance'] or identity['instance']!=settings['instance']:fail('The connection changed. Preview again.')
   groups=[r['group'] for r in plan['rows']]
   progress('Checking whether website records changed since preview')
   latest=remote.request('POST','/api/academic-sync/wire/manifest',{'groups':groups})
   if latest['instance']!=settings['instance']:fail('The destination changed. Connect again.')
   progress('Checking whether this computer changed since preview')
   current=manifest(groups);push=[];pull=[];paths_by_group={};expected_remote={};expected_local={};directions={}
   for row in plan['rows']:
    group=row['group'];action=row['action']
    if current[group]['digest']!=row['local']['digest'] or latest['groups'][group]['digest']!=row['website']['digest']:fail('Records changed since preview. Preview again.')
    if action=='review':action=choices.get(group)
    if action not in ('same','push','pull'):fail('Choose which copy to use for every category marked Review.',400)
    directions[group]=action
    if action=='push':
     progress('Preparing records from this computer',group=row['label'])
     document,paths=snapshot(group)
     if fingerprint(document)!=row['local']['digest']:fail('Local records changed. Preview again.')
     push.append(document);paths_by_group[group]=paths;expected_remote[group]=row['website']['digest']
    elif action=='pull':
     progress('Receiving website record details',group=row['label'])
     document=remote.request('POST','/api/academic-sync/wire/snapshot',{'group':group})
     if fingerprint(document)!=row['website']['digest']:fail('Website records changed. Preview again.')
     validate_document(document);pull.append(document);expected_local[group]=row['local']['digest']
   documents_by_group={document['group']:document for document in push+pull}
   operation_groups=[{'id':row['group'],'direction':directions[row['group']],'records':(row['website'] if directions[row['group']]=='pull' else row['local'])['records'],'files':documents_by_group.get(row['group'],{}).get('files',{})} for row in plan['rows']]
   remote.operation_id=remote.request('POST','/api/academic-sync/wire/operation',{'groups':operation_groups})['operation_id']
   progress('Validating records before file transfer')
   if push:remote.request('POST','/api/academic-sync/wire/preflight',{'documents':push,'expected':expected_remote})
   if pull:apply_documents(pull,expected_local,dry_run=True)
   progress('Finding files already present')
   remote_present=set(remote.request('POST','/api/academic-sync/wire/prepare-media',{'documents':push})['present']) if push else set()
   local_present=set(prepare_media(pull)['present']) if pull else set()
   if pull:remote.request('POST','/api/academic-sync/wire/operation-status',{'phase':'Local files checked','present':list(local_present),'direction':'pull'})
   for document in push:transfer(None,remote,document,paths_by_group[document['group']],remote_present)
   for document in pull:transfer(remote,None,document,present=local_present)
   progress('Backing up and applying reviewed records')
   remote_result=remote.request('POST','/api/academic-sync/wire/apply',{'documents':push,'expected':expected_remote,'protocol':PROTOCOL}) if push else None
   local_result=apply_documents(pull,expected_local) if pull else None
   relogin=bool(remote_result and remote_result.get('relogin')) or bool(local_result and local_result.get('relogin'))
   if not relogin:
    progress('Verifying synchronized versions')
    local_final=manifest(groups);remote_final=remote.request('POST','/api/academic-sync/wire/manifest',{'groups':groups})['groups']
    baseline=read_private('baseline.json',{});entry=baseline.setdefault(settings['instance'],{})
    for group in local_final:
     if local_final[group]['digest']==remote_final[group]['digest']:entry[group]=local_final[group]['digest']
     elif group=='exams':
      row=next(r for r in plan['rows'] if r['group']==group);direction=directions[group]
      expected_a=local_result.get('catalog_version') if direction=='pull' and local_result else row['local']['digest']
      expected_b=remote_result.get('catalog_version') if direction=='push' and remote_result else row['website']['digest']
      if local_final[group]['digest']==expected_a and remote_final[group]['digest']==expected_b:entry[group]={'local':expected_a,'website':expected_b}
    write_private('baseline.json',baseline)
   write_private('preview.json',None);progress('Completed',complete=True)
   try:remote.request('POST','/api/academic-sync/wire/operation-status',{'phase':'Completed' if not relogin else 'Completed; sign in again','complete':True},wait_timeout=5)
   except Exception:pass
   return {'ok':True,'pushed':[d['group'] for d in push],'pulled':[d['group'] for d in pull],'relogin':relogin}
  except BaseException as error:
   message=str(error.detail) if isinstance(error,HTTPException) else 'Connection or transfer failed. Test connection and preview again before retrying.'
   progress('Stopped',complete=True,error=message)
   if getattr(remote,'operation_id',None):
    try:remote.request('POST','/api/academic-sync/wire/operation-status',{'phase':'Stopped','complete':True,'error':message[:800]},wait_timeout=5)
    except Exception:pass
   raise
  finally:remote.close()
