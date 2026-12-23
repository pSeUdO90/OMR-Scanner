"""Private per-operation progress, exposed to administrators without file paths."""
import re
import threading
import time
from uuid import uuid4

LOCK=threading.RLock()

def _name(operation):
 if not isinstance(operation,str) or not re.fullmatch(r'[a-f0-9]{32}',operation):raise ValueError('Invalid sync operation')
 return 'activity-'+operation+'.json'

def _read(sync,owner,operation):
 if operation is None:
  index=sync.read_private('activity-index.json',[])
  operation=next((r['id'] for r in index if r['owner']==owner),None)
  if operation is None:return None
 try:record=sync.read_private(_name(operation))
 except ValueError:sync.fail('Invalid sync operation.',400)
 if not record or record['owner']!=owner:sync.fail('Sync operation not found.',404)
 return record

def _write(sync,record):
 record['updated']=time.time();sync.write_private(_name(record['id']),record)

def start(sync,owner,groups,*,legacy=False):
 if not groups or len(groups)>len(sync.GROUPS) or len({g.get('id') for g in groups})!=len(groups):sync.fail('Invalid progress categories.',400)
 record={'id':uuid4().hex,'owner':owner,'started':time.time(),'updated':time.time(),'phase':'Preparing sync','complete':False,'error':None,'legacy':legacy,'groups':[],'media':{}}
 for item in groups:
  group=item.get('id');direction=item.get('direction')
  if group not in sync.GROUPS or direction not in ('push','pull','same'):sync.fail('Invalid sync progress direction.',400)
  files=item.get('files',{});count=item.get('records',0)
  if not isinstance(files,dict) or type(count)!=int or count<0:sync.fail('Invalid progress summary.',400)
  total=0
  for reference,info in files.items():
   sync.media_path(reference);size=info.get('size')
   if type(size)!=int or not 0<=size<=sync.MAX_FILE:sync.fail('Invalid progress media size.',400)
   total+=size
   media=record['media'].setdefault(reference,{'size':size,'offsets':{},'groups':[]})
   if media['size']!=size:sync.fail('Conflicting media size.',400)
   media['groups'].append(group)
  record['groups'].append({'id':group,'label':sync.GROUPS[group][0],'direction':direction,'records':count,'files_total':len(files),'bytes_total':total,'status':'Already matches' if direction=='same' else 'Queued'})
 with LOCK:
  _write(sync,record);index=sync.read_private('activity-index.json',[])
  sync.write_private('activity-index.json',[{'id':record['id'],'owner':owner}]+index[:9])
 return {'operation_id':record['id']}

def legacy_start(sync,owner,documents):
 groups=[{'id':doc['group'],'direction':'push','records':sum(map(len,doc['tables'].values())),'files':doc['files']} for doc in documents]
 return start(sync,owner,groups,legacy=True)['operation_id']

def phase(sync,owner,operation,label,*,complete=False,error=None):
 with LOCK:
  record=_read(sync,owner,operation)
  if record is None:return
  record['phase']=label;record['complete']=complete;record['error']=error
  if complete:
   for group in record['groups']:
    if error and group['status'] not in ('Completed','Already matches','Website updated'):group['status']='Stopped'
    elif not error:group['status']='Completed' if group['direction']!='same' else 'Already matches'
  _write(sync,record)

def media(sync,owner,operation,reference,direction,offset):
 with LOCK:
  record=_read(sync,owner,operation)
  if record is None:return
  item=record['media'].get(reference)
  if not item:return
  item['offsets'][direction]=max(item['offsets'].get(direction,0),min(offset,item['size']))
  record['phase']='Transferring files'
  for group in record['groups']:
   if group['id'] in item['groups'] and group['direction']==direction:group['status']='Transferring files'
  _write(sync,record)

def reuse(sync,owner,operation,references,direction):
 with LOCK:
  record=_read(sync,owner,operation)
  if record is None:return
  for reference in references:
   item=record['media'].get(reference)
   if item:item['offsets'][direction]=item['size']
  record['phase']='Reusing verified files';_write(sync,record)

def applied(sync,owner,operation,groups):
 with LOCK:
  record=_read(sync,owner,operation)
  if record is None:return
  for group in record['groups']:
   if group['id'] in groups:group['status']='Website updated'
  record['phase']='Website records applied; waiting for computer'
  if record['legacy']:
   record['phase']='Website sync applied';record['complete']=True
  _write(sync,record)

def view(sync,owner):
 index=sync.read_private('activity-index.json',[]);result=[]
 for entry in index[:5]:
  if entry['owner']!=owner:continue
  record=sync.read_private(_name(entry['id']))
  if not record:continue
  groups=[]
  for raw in record['groups']:
   group=dict(raw);direction=group['direction'];items=[m for m in record['media'].values() if group['id'] in m['groups']]
   done=sum(min(m['offsets'].get(direction,0),m['size']) for m in items)
   completed=sum(m['offsets'].get(direction,-1)>=m['size'] for m in items)
   if group['status'] in ('Completed','Already matches','Website updated'):
    percent=100;done=group['bytes_total'];completed=group['files_total']
   else:percent=round(80*done/group['bytes_total']) if group['bytes_total'] else 0
   groups.append({**group,'bytes_done':done,'files_done':completed,'percent':percent})
  result.append({'id':record['id'],'started':record['started'],'updated':record['updated'],'phase':record['phase'],'complete':record['complete'],'error':record['error'],'stale':not record['complete'] and time.time()-record['updated']>90,'groups':groups})
 return {'operations':result}
