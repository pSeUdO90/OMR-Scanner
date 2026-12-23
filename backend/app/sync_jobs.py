"""Background sync, cross-process exclusion and opt-in conservative scheduling."""
from pathlib import Path
from functools import wraps
import os,threading,time
from uuid import uuid4
from fastapi import HTTPException
LOCK=threading.RLock();ACTIVE=None

class Lease:
 def __init__(self,private):self.private=Path(private);self.file=None
 def __enter__(self):
  self.private.mkdir(parents=True,exist_ok=True);self.file=(self.private/'sync-operation.lock').open('a+b')
  if self.file.seek(0,2)==0:self.file.write(b'0');self.file.flush()
  self.file.seek(0)
  try:
   if os.name=='nt':
    import msvcrt
    msvcrt.locking(self.file.fileno(),msvcrt.LK_NBLCK,1)
   else:
    import fcntl
    fcntl.flock(self.file.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
  except OSError:self.file.close();self.file=None;raise HTTPException(409,'Another sync or preview is already running. Wait for it to finish; do not start a second helper.')
  return self
 def __exit__(self,*args):
  if self.file is not None:
   if os.name=='nt':
    import msvcrt
    self.file.seek(0);msvcrt.locking(self.file.fileno(),msvcrt.LK_UNLCK,1)
   else:
    import fcntl
    fcntl.flock(self.file.fileno(),fcntl.LOCK_UN)
   self.file.close();self.file=None

def exclusive(function):
 @wraps(function)
 def wrapped(*args,**kwargs):
  from . import academic_sync as sync
  with Lease(sync.PRIVATE):return function(*args,**kwargs)
 return wrapped

def status(sync):
 value=sync.read_private('job.json',{'running':False,'phase':'Idle'})
 if value.get('running') and ACTIVE!=value.get('id'):
  try:
   with Lease(sync.PRIVATE):pass
  except HTTPException:return value
  value.update(running=False,phase='Interrupted',error='The app stopped before completion. Create a fresh preview to resume; verified files are retained.');sync.write_private('job.json',value)
 return value

def start(sync,plan_id=None,choices=None,*,automatic=False,groups=None):
 global ACTIVE
 with LOCK:
  if ACTIVE is not None:raise HTTPException(409,'A synchronization job is already running.')
  # Check other processes before acknowledging a job.
  with Lease(sync.PRIVATE):pass
  identity=uuid4().hex;ACTIVE=identity;value={'id':identity,'running':True,'phase':'Starting','automatic':automatic,'started':time.time()};sync.write_private('job.json',value)
 def run():
  global ACTIVE
  try:
   selected_plan=plan_id;selected_choices=choices or {}
   if automatic:
    plan=sync.preview(groups)
    for row in plan['rows']:
     if row['action']=='review':raise HTTPException(409,'Automatic sync paused: both copies changed or need an initial review.')
     if row['action'] in ('push','pull'):
      source=row['local'] if row['action']=='push' else row['website'];destination=row['website'] if row['action']=='push' else row['local']
      if source['records']<destination['records']:raise HTTPException(409,'Automatic sync paused: removing records requires a manual preview.')
    selected_plan=plan['id']
   result=sync.synchronize(selected_plan,selected_choices);value.update(phase='Completed',result=result,error=None)
  except BaseException as error:value.update(phase='Needs review' if isinstance(error,HTTPException) and error.status_code==409 else 'Stopped',error=str(error.detail) if isinstance(error,HTTPException) else 'Connection or processing interrupted. Preview again; verified files are retained.')
  finally:
   value.update(running=False,finished=time.time());sync.write_private('job.json',value)
   with LOCK:ACTIVE=None
 threading.Thread(target=run,name='academic-sync-'+identity[:8],daemon=True).start()
 return {'job_id':identity,'running':True}

def scheduler(sync,stop):
 next_attempt=time.monotonic()+30
 while not stop.wait(5):
  preferences=sync.read_private('automation.json',{}) or {};connection=sync.read_private('connection.json',{}) or {}
  if not preferences.get('enabled') or not connection or connection.get('needs_reconnect') or ACTIVE is not None or time.monotonic()<next_attempt:continue
  next_attempt=time.monotonic()+preferences.get('interval_minutes',15)*60
  try:start(sync,automatic=True,groups=preferences['groups'])
  except HTTPException:pass
