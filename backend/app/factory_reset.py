"""Academic receiver reset: explicit scope, owner session, reset key and backup.

This module is disabled in desktop installations. No reset occurs at startup.
"""
from contextlib import closing, contextmanager
from datetime import datetime,timezone
import hashlib,json,logging,os,re,secrets,shutil,sqlite3,threading,time
from pathlib import Path
from uuid import uuid4
from fastapi import HTTPException
from .database import Base,DATA_DIR,STORAGE_ROOT

LOCK=threading.RLock();WRITES=0;RESETTING=False
KEY_PATTERN = re.compile(r'[A-Za-z0-9_-]{43}', re.ASCII)
KEY_HASH_PATTERN = re.compile(r'[a-f0-9]{64}', re.ASCII)
KEY_ATTEMPT_WINDOW = 15 * 60
KEY_ATTEMPT_LIMIT = 5
CONFIRMATION = 'RESET ACADEMIC WEBSITE'
OPTIONS={
 'student_logins':('Student login accounts',[]),
 'teacher_logins':('Teacher login accounts',[]),
 'staff_logins':('Staff login accounts',[]),
 'other_admins':('Other administrator accounts (owner retained)',[]),
 'students':('Student master records',['students','student_personal_profiles','student_profile_subjects']),
 'masters':('Classes, sections, subjects and teacher directory',['subjects','academic_classes','academic_sections','teachers','teacher_assignments','teacher_personal_profiles']),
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
def owner_id():
 try:return int(os.environ.get('ACADEMIC_RESET_OWNER_ID','1'))
 except ValueError:return 0

def key_hash():return os.environ.get('ACADEMIC_RESET_KEY_SHA256','')

def enabled():
 expected=os.environ.get('ACADEMIC_RESET_DATA_DIR','')
 return (os.environ.get('ACADEMIC_FACTORY_RESET_ENABLED')=='1' and os.environ.get('ACADEMIC_SUITE')=='1'
         and os.environ.get('ACADEMIC_DESKTOP')!='1' and bool(expected) and Path(expected).resolve()==STORAGE_ROOT.resolve()
         and DATA_DIR.resolve()==(STORAGE_ROOT/'database').resolve()
         and owner_id()>0 and KEY_HASH_PATTERN.fullmatch(key_hash()) is not None)
def guard(user):
 if not enabled():fail('Factory reset is disabled. The website must be configured with a strong reset key.',403)
 if user.role!='admin' or user.id!=owner_id():fail('Only the configured owner administrator can use factory reset.',403)
def connection():
 db=sqlite3.connect(DATA_DIR/'omr.db',timeout=30);db.row_factory=sqlite3.Row;return db

def options(user):
 guard(user)
 return {'options':[{'id':key,'label':value[0]} for key,value in OPTIONS.items()],
         'owner_retained':True,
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
 with LOCK,closing(connection()) as db:
  if RESETTING:fail('Academic maintenance is already running.')
  db.execute('BEGIN')
  plan=_plan(db,categories);value={'id':secrets.token_urlsafe(24),'owner':user.id,'categories':categories,'fingerprint':plan['fingerprint'],'expires':time.time()+900}
  write('plan.json',value)
 return {'plan_id':value['id'],'counts':plan['counts'],'required_options':[{'id':c,'label':OPTIONS[c][0]} for c in plan['required']],
         'blocked_tables':plan['blocked'],'can_reset':not plan['required'] and not plan['blocked'],'detached_references':len(plan['detach'])}

def plan_for(user,plan_id):
 value=read('plan.json')
 if not value or value['owner']!=user.id or not secrets.compare_digest(value['id'],plan_id) or value['expires']<time.time():fail('The reset preview expired. Preview again.')
 return value

def verify_key(key):
    """Persist failed attempts so re-previewing or restarting cannot reset the limit."""
    now = time.time()
    attempts = [at for at in read('key-attempts.json', []) if now - at < KEY_ATTEMPT_WINDOW]
    if len(attempts) >= KEY_ATTEMPT_LIMIT:
        raise HTTPException(429, 'Too many incorrect reset keys. Try again in 15 minutes.',
                            headers={'Retry-After': str(max(1, int(attempts[0] + KEY_ATTEMPT_WINDOW - now) + 1))})
    valid = KEY_PATTERN.fullmatch(key) and secrets.compare_digest(hashlib.sha256(key.encode('ascii')).hexdigest(), key_hash())
    if not valid:
        write('key-attempts.json', [*attempts, now])
        fail('The website reset key is incorrect.', 403)

@contextmanager
def write_request():
 global WRITES
 with LOCK:
  if RESETTING:fail('Academic maintenance is in progress. Retry after the reset finishes.',503)
  WRITES+=1
 try:yield
 finally:
  with LOCK:WRITES-=1

def reserve_maintenance():
    global RESETTING
    with LOCK:
        if RESETTING or WRITES:
            fail('Another academic write or maintenance task is active. Try again after it finishes.')
        RESETTING = True


def release_maintenance():
    global RESETTING
    with LOCK:
        RESETTING = False


@contextmanager
def maintenance():
    reserve_maintenance()
    try:
        yield
    finally:
        release_maintenance()


def set_status(phase, step, *, running=True, failed=False):
    with LOCK:
        write('status.json', {'phase': phase, 'step': step, 'total': 4, 'running': running, 'failed': failed})


def status(user):
    guard(user)
    with LOCK:
        default = {'phase': 'Ready', 'step': 0, 'total': 4, 'running': False, 'failed': False}
        current = {**default, **read('status.json', {})}
        if current['running'] and not RESETTING:
            return {**current, 'running': False, 'failed': True, 'phase': 'Reset was interrupted. Inspect the backup and current data before retrying.'}
        return current


def start(user, plan_id, key, confirmation):
    """Check authorization before starting a background job with no key in its arguments."""
    plan = prepare(user, plan_id, key, confirmation)
    try:
        worker = threading.Thread(target=run_background, args=(plan,), name='academic-factory-reset', daemon=True)
        worker.start()
    except BaseException:
        try:
            set_status('The reset could not start. Preview the selected records again.', 0, running=False, failed=True)
        finally:
            release_maintenance()
        raise


def run_background(plan):
    try:
        apply(plan)
    except Exception as error:
        logging.getLogger(__name__).error('Website factory reset failed (%s)', type(error).__name__)


def execute(user, plan_id, key, confirmation):
    return apply(prepare(user, plan_id, key, confirmation))


def prepare(user,plan_id,key,confirmation):
 guard(user)
 if confirmation!=CONFIRMATION:fail('Type RESET ACADEMIC WEBSITE exactly.',400)
 with LOCK:
  if (STORAGE_ROOT/'backups/website/pending.json').is_file():fail('Cancel the queued restore before starting a factory reset.')
  plan=plan_for(user,plan_id)
  verify_key(key)
  reserve_maintenance()
  try:
   with closing(connection()) as db:current=_plan(db,plan['categories'])
   if current['fingerprint']!=plan['fingerprint'] or current['required'] or current['blocked']:fail('The data changed since preview. Request a new preview.')
   (private()/'plan.json').unlink()
   set_status('Creating private backup', 0)
  except BaseException:
   release_maintenance()
   raise
 return plan


def apply(plan):
 try:
  parent=STORAGE_ROOT/'backups/factory-reset'
  if parent.resolve()!=STORAGE_ROOT.resolve()/'backups/factory-reset':fail('The reset backup path is not safe.',503)
  backup=parent/(datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'-'+uuid4().hex[:8])
  ignored={'omr.db','omr.db-wal','omr.db-shm','.academic-server.lock'}
  def ignore(folder,names):
   if Path(folder)==STORAGE_ROOT:return ignored|{'backups'}
   if Path(folder)==private().parent:return ignored|{private().name}
   return ignored
  paths=[]
  for entry in STORAGE_ROOT.iterdir():
   if entry.name=='backups':continue
   paths.append(entry)
   if entry.is_dir() and not entry.is_symlink():paths.extend(entry.rglob('*'))
  if any(p.is_symlink() for p in paths):fail('Review linked folders before resetting. No reset was applied.',503)
  files=[p for p in paths if not p.is_relative_to(private()) and p.is_file() and p.name not in ignored]
  required=sum(p.stat().st_size for p in files)+(DATA_DIR/'omr.db').stat().st_size
  if shutil.disk_usage(STORAGE_ROOT).free<required+100*1024*1024:fail('There is not enough free space for a complete reset backup.',503)
  backup.mkdir(parents=True,mode=0o700)
  shutil.copytree(STORAGE_ROOT,backup/'data',ignore=ignore)
  set_status('Verifying backed up files', 1)
  for original in files:
   copied=backup/'data'/original.relative_to(STORAGE_ROOT)
   def digest_file(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
     for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
    return h.digest()
   if not copied.is_file() or digest_file(original)!=digest_file(copied):fail('The file backup failed verification. No reset was applied.',503)
  set_status('Backing up and checking the database', 2)
  with closing(connection()) as source,closing(sqlite3.connect(backup/'data/database/omr.db')) as target:
   source.backup(target)
   with target:target.execute('DELETE FROM user_sessions')
   if (target.execute('PRAGMA integrity_check').fetchone()[0]!='ok'
       or target.execute('PRAGMA foreign_key_check').fetchone()):
    fail('The backup failed integrity verification. No reset was applied.',503)
  with closing(connection()) as db,db:
   db.execute('PRAGMA foreign_keys=ON');db.execute('BEGIN IMMEDIATE');db.execute('PRAGMA defer_foreign_keys=ON')
   current=_plan(db,plan['categories'])
   if current['fingerprint']!=plan['fingerprint']:fail('The data changed while preparing the backup. No reset was applied.')
   set_status('Resetting selected records', 3)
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
  write('last-reset.json',report);set_status('Reset completed. Sign in again.', 4, running=False)
  return {'ok':True,'owner_retained':True,'backup_verified':True,'sign_in_required':True}
 except BaseException:
  set_status('Reset stopped. Inspect the private backup and current data before retrying.', 0, running=False, failed=True);raise
 finally:
  release_maintenance()
