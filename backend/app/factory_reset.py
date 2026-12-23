"""Academic receiver reset: explicit scope, owner session, email OTP and backup.

This module is disabled in desktop installations. No reset occurs at startup.
"""
from contextlib import contextmanager
from datetime import datetime,timezone
import hashlib,json,os,secrets,shutil,sqlite3,threading,time
from pathlib import Path
from uuid import uuid4
from fastapi import HTTPException
from .database import Base,DATA_DIR,STORAGE_ROOT
from .security import hash_password,verify_password

LOCK=threading.RLock();WRITES=0;RESETTING=False
OPTIONS={
 'student_logins':('Student login accounts',[]),
 'teacher_logins':('Teacher login accounts',[]),
 'staff_logins':('Staff login accounts',[]),
 'other_admins':('Other administrator accounts (owner retained)',[]),
 'students':('Student master records',['students']),
 'masters':('Classes, sections, subjects and teacher directory',['subjects','academic_classes','academic_sections','teachers','teacher_assignments']),
 'syllabus':('Syllabus library',['syllabus_curricula','syllabus_nodes']),
 'exams':('Exams, answer keys, layouts and mappings',['exams','omr_layouts','exam_subject_maps','exam_syllabi','exam_templates','exam_rosters','exam_roster_members','exam_audit_events','exam_question_mappings','question_concepts','question_mapping_audit','online_tag_snapshots','online_tag_reviews']),
 'question_bank':('Question bank',['question_bank_questions','question_tag_requests']),
 'workspace':('Syllabus planning, progress and menu visibility',['academic_documents','academic_receipts']),
 'results':('Sheets, results and student learning records',['exam_sheets','sheet_question_results','student_historical_tests','student_report_reviews','student_profile_goals','student_concept_states','student_question_reflections','sheet_cohort_snapshots','student_study_actions','student_performance_attempts']),
 'analytics':('Analytics settings, reports and follow-up',['analytics_settings_versions','analytics_exam_overrides','analytics_report_jobs','analytics_interventions','analytics_diagnoses','analytics_targets','analytics_guidance_entries','analytics_notes']),
 'settings':('General settings and logo',[]),
}

def fail(message,status=409):raise HTTPException(status,message)
def private():return DATA_DIR.parent/'private/factory-reset'
def read(name,default=None):
 try:return json.loads((private()/name).read_text(encoding='utf-8'))
 except FileNotFoundError:return default
def write(name,value):
 private().mkdir(parents=True,exist_ok=True);p=private()/name;t=p.with_name(p.name+'.'+uuid4().hex+'.tmp');t.write_text(json.dumps(value,separators=(',',':')),encoding='utf-8');t.replace(p)
def owner_id():return int(os.environ.get('ACADEMIC_RESET_OWNER_ID','1'))
def enabled():
 expected=os.environ.get('ACADEMIC_RESET_DATA_DIR','')
 return (os.environ.get('ACADEMIC_FACTORY_RESET_ENABLED')=='1' and os.environ.get('ACADEMIC_SUITE')=='1'
         and os.environ.get('ACADEMIC_DESKTOP')!='1' and bool(expected) and Path(expected).resolve()==STORAGE_ROOT.resolve()
         and DATA_DIR.resolve()==(STORAGE_ROOT/'database').resolve())
def guard(user):
 if not enabled():fail('Factory reset is available only on the configured academic website receiver.',403)
 if user.role!='admin' or user.id!=owner_id():fail('Only the configured owner administrator can use factory reset.',403)
def recipient():
 value=os.environ.get('ACADEMIC_RESET_EMAIL','').strip().lower()
 if not value or '@' not in value or any(c in value for c in '\r\n'):fail('The owner OTP email is not configured.',503)
 return value
def connection():
 db=sqlite3.connect(DATA_DIR/'omr.db',timeout=30);db.row_factory=sqlite3.Row;return db

def options(user):
 guard(user);email=recipient();local,domain=email.split('@',1)
 return {'options':[{'id':key,'label':value[0]} for key,value in OPTIONS.items()],
         'recipient':local[:2]+'***@'+domain,'owner_retained':True,
         'notice':'Selected records are reset. Uploads and backups are retained privately; this is not secure file erasure. Desktop data and the original OMR website are outside this reset.'}

def _plan(db,categories):
 if not categories or len(categories)!=len(set(categories)) or any(c not in OPTIONS for c in categories):fail('Choose valid reset options.',400)
 selected=set(categories);targets={};rows={name:[dict(r) for r in db.execute('SELECT * FROM "'+name+'"')] for name in Base.metadata.tables}
 def pk(name,row):return tuple(row[c.name] for c in Base.metadata.tables[name].primary_key)
 for category in categories:
  for name in OPTIONS[category][1]:
   if name in rows:targets[name]={pk(name,row) for row in rows[name]}
 roles={'student_logins':'student','teacher_logins':'teacher','staff_logins':'user','other_admins':'admin'}
 user_ids={r['id'] for r in rows['app_users'] if r['id']!=owner_id() and any(option in selected and r['role']==role for option,role in roles.items())}
 if user_ids:
  targets['app_users']={(value,) for value in user_ids}
  for name,column in [('user_sessions','user_id'),('academic_student_accounts','user_id'),('academic_receipts','user_id')]:
   targets.setdefault(name,set()).update(pk(name,r) for r in rows[name] if r[column] in user_ids)
 owners={name:category for category,(_,names) in OPTIONS.items() for name in names}
 owners.update(app_users='student_logins',academic_student_accounts='student_logins',user_sessions='student_logins')
 needed=set();detach=[];blocked=[]
 for child in Base.metadata.tables.values():
  for column in child.columns:
   for fk in column.foreign_keys:
    parent=fk.column.table.name
    if parent not in targets:continue
    deleted={r[fk.column.name] for r in rows[parent] if pk(parent,r) in targets[parent]}
    for row in rows[child.name]:
     if row[column.name] not in deleted or pk(child.name,row) in targets.get(child.name,set()):continue
     if column.nullable and (child.name,column.name)!=('exam_sheets','student_id'):
      detach.append((child.name,column.name,pk(child.name,row)))
     else:
      category=owners.get(child.name)
      if category and category not in selected:needed.add(category)
      else:blocked.append(child.name)
 if 'masters' in selected:
  for category in ('students','syllabus','exams','workspace'):
   if category not in selected and any(rows.get(name) for name in OPTIONS[category][1]):needed.add(category)
 state={'targets':{name:[row for row in rows[name] if pk(name,row) in keys] for name,keys in targets.items()},
        'detached':[(name,col,list(key)) for name,col,key in detach],
        'owner':[r for r in rows['app_users'] if r['id']==owner_id()],
        'settings':rows.get('app_settings',[]) if 'settings' in selected else []}
 digest=hashlib.sha256(json.dumps(state,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()
 return {'fingerprint':digest,'counts':{name:len(keys) for name,keys in targets.items()},'targets':targets,'detach':detach,
         'required':sorted(needed),'blocked':sorted(set(blocked))}

def preview(user,categories):
 guard(user)
 with LOCK,connection() as db:
  plan=_plan(db,categories);value={'id':secrets.token_urlsafe(24),'owner':user.id,'categories':categories,'fingerprint':plan['fingerprint'],'expires':time.time()+900}
  write('plan.json',value)
 return {'plan_id':value['id'],'counts':plan['counts'],'required_options':[{'id':c,'label':OPTIONS[c][0]} for c in plan['required']],
         'blocked_tables':plan['blocked'],'can_reset':not plan['required'] and not plan['blocked'],'detached_references':len(plan['detach'])}

def plan_for(user,plan_id):
 value=read('plan.json')
 if not value or value['owner']!=user.id or not secrets.compare_digest(value['id'],plan_id) or value['expires']<time.time():fail('The reset preview expired. Preview again.')
 return value

def request_otp(user,plan_id,sender):
 guard(user);email=recipient()
 with LOCK:
  if RESETTING:fail('A reset is already running.')
  plan=plan_for(user,plan_id);now=time.time();last=read('challenge.json',{})
  if last and now-last.get('created',0)<60:fail('Wait 60 seconds before requesting another reset code.',429)
  history=[t for t in read('email-times.json',[]) if now-t<3600]
  if len(history)>=5:fail('The reset email limit was reached. Try again later.',429)
  with connection() as db:current=_plan(db,plan['categories'])
  if current['fingerprint']!=plan['fingerprint'] or current['required'] or current['blocked']:fail('The selected data changed or dependent options are missing. Preview again.')
  code=f'{secrets.randbelow(1000000):06d}'
  challenge={'owner':user.id,'plan_id':plan_id,'fingerprint':plan['fingerprint'],'hash':hash_password(code),'created':now,'expires':now+300,'attempts':0,'used':False}
  # The code is never returned or logged. No usable challenge exists if mail fails.
  sender(email,code,[OPTIONS[c][0] for c in plan['categories']])
  write('challenge.json',challenge);write('email-times.json',history+[now])
 return {'ok':True,'expires_in':300,'message':'Reset code handed to the email server. Check your inbox and spam folder. No data has been reset.'}

@contextmanager
def write_request():
 global WRITES
 with LOCK:
  if RESETTING:fail('Academic maintenance is in progress. Retry after the reset finishes.',503)
  WRITES+=1
 try:yield
 finally:
  with LOCK:WRITES-=1

def execute(user,plan_id,code,confirmation):
 global RESETTING
 guard(user)
 if confirmation!='RESET ACADEMIC WEBSITE':fail('Type RESET ACADEMIC WEBSITE exactly.',400)
 with LOCK:
  if RESETTING or WRITES:fail('Another academic write or sync is active. Wait for it to finish before resetting.')
  plan=plan_for(user,plan_id);challenge=read('challenge.json')
  if (not challenge or challenge['owner']!=user.id or challenge['plan_id']!=plan_id or challenge['used'] or challenge['expires']<time.time() or challenge['attempts']>=5):fail('The reset code is invalid, expired or already used.',403)
  challenge['attempts']+=1;write('challenge.json',challenge)
  if not verify_password(code,challenge['hash']):fail('The reset code is incorrect.',403)
  with connection() as db:current=_plan(db,plan['categories'])
  if current['fingerprint']!=plan['fingerprint'] or current['required'] or current['blocked']:fail('The data changed since preview. Request a new preview and code.')
  challenge['used']=True;write('challenge.json',challenge);RESETTING=True
 try:
  write('status.json',{'phase':'Creating and verifying private backup','running':True})
  parent=STORAGE_ROOT.parent/'academic-reset-backups';backup=parent/(datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'-'+uuid4().hex[:8])
  if backup.resolve().is_relative_to(STORAGE_ROOT.resolve()):fail('The reset backup path is not safe.',503)
  if any(p.is_symlink() for p in STORAGE_ROOT.rglob('*')):fail('Review linked folders before resetting. No reset was applied.',503)
  required=sum(p.stat().st_size for p in STORAGE_ROOT.rglob('*') if p.is_file())
  if shutil.disk_usage(STORAGE_ROOT).free<required+100*1024*1024:fail('There is not enough free space for a complete reset backup.',503)
  shutil.copytree(STORAGE_ROOT,backup/'data',ignore=shutil.ignore_patterns('omr.db','omr.db-wal','omr.db-shm','.academic-server.lock'))
  for original in STORAGE_ROOT.rglob('*'):
   if not original.is_file() or original.name in {'omr.db','omr.db-wal','omr.db-shm','.academic-server.lock'}:continue
   copied=backup/'data'/original.relative_to(STORAGE_ROOT)
   def digest_file(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
     for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
    return h.digest()
   if not copied.is_file() or digest_file(original)!=digest_file(copied):fail('The file backup failed verification. No reset was applied.',503)
  with connection() as source,sqlite3.connect(backup/'data/database/omr.db') as target:
   source.backup(target)
   if target.execute('PRAGMA integrity_check').fetchone()[0]!='ok':fail('The backup failed integrity verification. No reset was applied.',503)
  with connection() as db:
   db.execute('PRAGMA foreign_keys=ON');db.execute('BEGIN IMMEDIATE');db.execute('PRAGMA defer_foreign_keys=ON')
   current=_plan(db,plan['categories'])
   if current['fingerprint']!=plan['fingerprint']:fail('The data changed while preparing the backup. No reset was applied.')
   write('status.json',{'phase':'Resetting selected records','running':True})
   for name,column,key in current['detach']:
    keys=[c.name for c in Base.metadata.tables[name].primary_key]
    db.execute('UPDATE "'+name+'" SET "'+column+'"=NULL WHERE '+' AND '.join('"'+k+'"=?' for k in keys),key)
   for table in reversed(Base.metadata.sorted_tables):
    for row_key in current['targets'].get(table.name,set()):
     keys=[c.name for c in table.primary_key]
     db.execute('DELETE FROM "'+table.name+'" WHERE '+' AND '.join('"'+k+'"=?' for k in keys),row_key)
   if 'settings' in plan['categories']:db.execute("UPDATE app_settings SET processed_images_dir='',logo_path='',role_permissions_json='{}'")
   if not db.execute("SELECT 1 FROM app_users WHERE id=? AND role='admin' AND is_active=1",(owner_id(),)).fetchone():fail('Owner preservation check failed. No reset was committed.',503)
   if db.execute('PRAGMA foreign_key_check').fetchone():fail('A dependent record was found. No reset was committed.',503)
   # Revocation prevents any old session from inheriting a reused numeric ID.
   db.execute('DELETE FROM user_sessions')
   # A reset starts a new website sync lineage. Old desktop baselines must
   # never interpret the deliberately empty website as an automatic pull.
   # Rotate before commit: a later failure requires reconnection, but cannot
   # leave committed empty data paired with an old automatic baseline.
   sync_private=STORAGE_ROOT/'private/academic-sync';sync_private.mkdir(parents=True,exist_ok=True)
   instance=sync_private/'instance.json';temporary=sync_private/('reset-instance-'+uuid4().hex+'.tmp')
   temporary.write_text(json.dumps({'id':str(uuid4())}),encoding='utf-8');temporary.replace(instance)
   db.commit()
  report={'ok':True,'categories':plan['categories'],'counts':current['counts'],'backup':str(backup),'owner_retained':True,'sign_in_required':True}
  write('last-reset.json',report);write('status.json',{'phase':'Completed; sign in again','running':False})
  return {'ok':True,'owner_retained':True,'backup_verified':True,'sign_in_required':True}
 except BaseException:
  write('status.json',{'phase':'Reset stopped; inspect the private backup and retry preview','running':False});raise
 finally:
  with LOCK:RESETTING=False
