"""Persistent byte-accurate transfer telemetry, without local paths or secrets."""
import threading,time
LOCK=threading.RLock();STATE={};FILES={};STARTED=0

def begin():
 global STATE,FILES,STARTED
 with LOCK:STATE={};FILES={};STARTED=time.monotonic()

def configure(groups):
 global FILES
 with LOCK:
  STATE['groups']=[{'id':g['id'],'label':g['label'],'direction':g['direction'],'status':'Already matches' if g['direction']=='same' else 'Queued'} for g in groups]
  FILES={}
  for group in groups:
   for ref,info in group.get('files',{}).items():
    item=FILES.setdefault((group['direction'],ref),{'size':info['size'],'done':0,'complete':False,'groups':[]});item['groups'].append(group['id'])

def transferred(reference,offset,direction,complete=False):
 with LOCK:
  item=FILES.get((direction,reference))
  if item:item['done']=max(item['done'],min(offset,item['size']));item['complete']=item['complete'] or complete

def reused(references,direction):
 for ref in references:
  with LOCK:item=FILES.get((direction,ref));size=item['size'] if item else 0
  transferred(ref,size,direction,True)

def update(phase,details):
 with LOCK:
  STATE.update(phase=phase,updated=time.time(),**details)
  total=sum(v['size'] for v in FILES.values());done=sum(v['done'] for v in FILES.values());elapsed=max(.1,time.monotonic()-STARTED)
  completed=phase=='Completed';applying=phase.startswith(('Backing up','Verifying'))
  percent=100 if completed else 90 if applying else round(5+80*done/total) if total else 5
  groups=[]
  for group in STATE.get('groups',[]):
   items=[v for v in FILES.values() if group['id'] in v['groups']];size=sum(v['size'] for v in items);received=sum(v['done'] for v in items)
   finished=completed or group['direction']=='same'
   groups.append({**group,'percent':100 if finished else 90 if applying else round(80*received/size) if size else 0,'bytes_done':received,'bytes_total':size,'files_done':sum(v['complete'] for v in items),'files_total':len(items),'status':'Completed' if completed else 'Already matches' if finished else 'Applying records' if applying else 'Transferring files' if received else 'Queued'})
  STATE['groups']=groups
  return {**STATE,'overall_percent':percent,'overall_bytes_done':done,'overall_bytes_total':total,'overall_files_done':sum(v['complete'] for v in FILES.values()),'overall_files_total':len(FILES),'elapsed_seconds':round(elapsed),'bytes_per_second':round(done/elapsed),'eta_seconds':round((total-done)/(done/elapsed)) if done and done<total else None}
