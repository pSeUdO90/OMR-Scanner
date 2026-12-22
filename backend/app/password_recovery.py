"""Email-code recovery for active, linked Academic Studio accounts."""
from datetime import datetime,timezone
from contextlib import closing
from uuid import uuid4
import hashlib,json,os,re,sqlite3,threading,time,secrets
from fastapi import HTTPException
from .database import DATA_DIR,STORAGE_ROOT
from .security import hash_password,verify_password
LOCK=threading.RLock();PURPOSE='academic-main-login-password-reset'
GENERIC={'ok':True,'message':'If this account has a saved recovery email, a verification code will be sent. Check your inbox and spam folder.'}
def fail(message,status=400):raise HTTPException(status,message)
def enabled():return os.environ.get('ACADEMIC_PASSWORD_RECOVERY_ENABLED')=='1' and os.environ.get('ACADEMIC_SUITE')=='1' and os.environ.get('ACADEMIC_DESKTOP')!='1' and os.environ.get('ACADEMIC_PASSWORD_RECOVERY_DATA_DIR','')==str(STORAGE_ROOT.resolve()) and DATA_DIR.resolve()==(STORAGE_ROOT/'database').resolve()
def private():return DATA_DIR.parent/'private/main-login-recovery'
def read(name,default=None):
 try:return json.loads((private()/name).read_text(encoding='utf-8'))
 except FileNotFoundError:return default
def write(name,value):
 private().mkdir(parents=True,exist_ok=True);path=private()/name;temporary=path.with_name(path.name+'.'+uuid4().hex+'.tmp');temporary.write_text(json.dumps(value),encoding='utf-8');temporary.replace(path)
def guard():
 if not enabled():fail('Email recovery is unavailable on this installation. Contact your administrator.',503)
def options():return {'enabled':enabled(),'owner_only':False,'desktop':os.environ.get('ACADEMIC_DESKTOP')=='1'}
def connect():return sqlite3.connect(DATA_DIR/'omr.db',timeout=30)
def fingerprint(value):return hashlib.sha256(value.encode()).hexdigest()
def valid_email(email):return isinstance(email,str) and len(email)<=254 and bool(re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+',email))
def account(db,username):
 row=db.execute('SELECT id,username,password_hash,role FROM app_users WHERE username=? AND is_active=1',(username,)).fetchone()
 if not row:return None
 uid,name,password,role=row;email=''
 if uid==int(os.environ.get('ACADEMIC_RESET_OWNER_ID','1')) and role=='admin':email=os.environ.get('ACADEMIC_RESET_EMAIL','')
 elif role=='teacher':
  found=db.execute('SELECT email FROM teachers WHERE user_id=? AND is_active=1',(uid,)).fetchone();email=found[0] if found else ''
 elif role=='student':
  found=db.execute('SELECT s.email FROM students s JOIN academic_student_accounts a ON a.student_id=s.id WHERE a.user_id=?',(uid,)).fetchone();email=found[0] if found else ''
 email=(email or '').strip().lower()
 return {'id':uid,'username':name,'password':password,'email':email} if valid_email(email) else None
def challenge_key(username):return 'challenge-'+fingerprint(username)+'.json'
def request_code(username,address,sender):
 guard();now=time.time();username=username.strip()
 with LOCK:
  limits=read('requests.json',[]);limits=[r for r in limits if now-r['at']<3600];client=fingerprint(address)
  if len(limits)>=100 or sum(r['client']==client for r in limits)>=5:fail('Too many recovery requests. Try again later.',429)
  if any(r['client']==client and now-r['at']<60 for r in limits):fail('Wait one minute before requesting another code.',429)
  write('requests.json',limits+[{'at':now,'client':client}])
  with closing(connect()) as db:row=account(db,username)
  if not row:return dict(GENERIC)
  key=challenge_key(username);previous=read(key,{})
  if previous and now-previous.get('created',0)<60:return dict(GENERIC)
  code=f'{secrets.randbelow(1000000):06d}';sender(row['email'],code)
  write(key,{'purpose':PURPOSE,'account':row['id'],'username':row['username'],'password_version':fingerprint(row['password']),'email_version':fingerprint(row['email']),'hash':hash_password(code),'created':now,'expires':now+300,'attempts':0,'used':False})
 return dict(GENERIC)
def reset(username,code,password):
 guard()
 if len(password)<8 or len(password)>128:fail('Choose a password of 8 to 128 characters.')
 if password.casefold() in ('admin','password'):fail('Choose a stronger password; default passwords cannot be used on the website.')
 username=username.strip()
 with LOCK:
  key=challenge_key(username);challenge=read(key)
  if not challenge or challenge.get('purpose')!=PURPOSE or challenge['username']!=username or challenge['used'] or challenge['expires']<time.time() or challenge['attempts']>=5:fail('The code is invalid, expired or already used. Request another code.',403)
  challenge['attempts']+=1;write(key,challenge)
  if not verify_password(code,challenge['hash']):fail('The code is incorrect.',403)
  def unchanged(row):return row and row['id']==challenge['account'] and fingerprint(row['password'])==challenge['password_version'] and fingerprint(row['email'])==challenge['email_version']
  with closing(connect()) as db:row=account(db,username)
  if not unchanged(row):fail('The account changed. Request a new recovery code.',409)
  if verify_password(password,row['password']):fail('Choose a different password.')
  challenge['used']=True;write(key,challenge)
  folder=DATA_DIR.parent/'private/login-password-backups';folder.mkdir(parents=True,exist_ok=True);backup=folder/('before-email-recovery-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'-'+uuid4().hex[:8]+'.db')
  with closing(connect()) as source,closing(sqlite3.connect(backup)) as target:
   source.backup(target)
   if target.execute('PRAGMA integrity_check').fetchone()[0]!='ok':fail('Backup verification failed. Password unchanged.',503)
  with closing(connect()) as db,db:
   db.execute('BEGIN IMMEDIATE');current=account(db,username)
   if not unchanged(current):fail('The account changed. Password reset was not applied.',409)
   db.execute('UPDATE app_users SET password_hash=?,must_change_password=0 WHERE id=?',(hash_password(password),current['id']));db.execute('DELETE FROM user_sessions WHERE user_id=?',(current['id'],))
  write('last-success.json',{'at':time.time(),'account':row['id'],'sessions_revoked':True})
 return {'ok':True,'message':'Password changed. Sign in with your new password. Reconnect saved sync connections using the new password.'}
