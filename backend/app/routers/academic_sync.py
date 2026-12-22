"""Authenticated administration and server-to-server Academic sync endpoints."""
import base64
import json
import os
import asyncio
from threading import Lock
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from .. import academic_sync as sync
from .. import sync_activity as activity
from ..models import AppUser
from ..security import require_admin

router=APIRouter(prefix='/api/academic-sync',tags=['academic synchronization'],dependencies=[Depends(require_admin)])

class Groups(BaseModel):
 groups:list[str]=Field(min_length=1,max_length=8)
class Preview(Groups):
 track_changes:bool=False
 operation_id:str|None=Field(default=None,pattern=r'^[a-f0-9-]{36}$')
class Pair(BaseModel):
 username:str=Field(min_length=1,max_length=80)
 password:str=Field(min_length=1,max_length=128)
class Apply(BaseModel):
 plan_id:str
 choices:dict[str,str]={}
 operation_id:str|None=Field(default=None,pattern=r'^[a-f0-9-]{36}$')
class Snapshot(BaseModel):
 group:str
 operation_id:str|None=None
class ReadMedia(Snapshot):
 reference:str
 offset:int=Field(ge=0)
 digest:str
class WriteMedia(BaseModel):
 operation_id:str|None=None
 protocol:int=1
 reference:str
 offset:int=Field(ge=0)
 total:int=Field(ge=0,le=sync.MAX_FILE)
 data:str=Field(max_length=3*1024*1024)

def desktop_only():
 if os.environ.get('ACADEMIC_DESKTOP')!='1':raise HTTPException(403,'Start synchronization from the Windows desktop app. This website remains the destination.')

def sync_enabled():
 if (sync.read_private('maintenance.json',{}) or {}).get('paused'):
  raise HTTPException(503,'Synchronization is paused for a software update. No record replacement was applied. Update the desktop app and preview again when maintenance finishes.')

@router.get('/status')
def status():
 connection=sync.read_private('connection.json',{}) or {}
 return {'destination':sync.DESTINATION,'desktop':os.environ.get('ACADEMIC_DESKTOP')=='1',
         'connected':bool(connection),'username':connection.get('username'),
         'groups':[{'id':key,'label':value[0]} for key,value in sync.GROUPS.items()]}

@router.post('/connect',dependencies=[Depends(desktop_only)])
def connect(payload:Pair):return sync.pair(payload.username,payload.password)

@router.post('/disconnect',dependencies=[Depends(desktop_only)])
def disconnect():
 sync.write_private('connection.json',None);return {'ok':True}

@router.post('/test-connection',dependencies=[Depends(desktop_only)])
async def test_connection():
 from starlette.concurrency import run_in_threadpool
 try:return await asyncio.wait_for(run_in_threadpool(sync.test_connection),timeout=20)
 except asyncio.TimeoutError:raise HTTPException(504,'Connection test timed out after 20 seconds. Check the office internet connection and the academic backend computer.')

@router.get('/progress',dependencies=[Depends(desktop_only)])
def progress():return sync.read_private('progress.json',{'phase':'Idle'})

@router.get('/activity',dependencies=[Depends(require_admin)])
def sync_activity(current:AppUser=Depends(require_admin)):
 return activity.view(sync,current.id)

class OperationIn(BaseModel):
 groups:list[dict]=Field(min_length=1,max_length=8)

class OperationStatusIn(BaseModel):
 operation_id:str
 phase:str=Field(min_length=1,max_length=180)
 complete:bool=False
 error:str|None=Field(default=None,max_length=800)
 present:list[str]=Field(default_factory=list,max_length=10000)
 direction:str|None=None

@router.post('/wire/operation',dependencies=[Depends(require_admin)])
def operation(payload:OperationIn,current:AppUser=Depends(require_admin)):
 sync_enabled();return activity.start(sync,current.id,payload.groups)

@router.post('/wire/operation-status',dependencies=[Depends(require_admin)])
def operation_status(payload:OperationStatusIn,current:AppUser=Depends(require_admin)):
 if payload.direction in ('push','pull'):activity.reuse(sync,current.id,payload.operation_id,payload.present,payload.direction)
 activity.phase(sync,current.id,payload.operation_id,payload.phase,complete=payload.complete,error=payload.error)
 return {'ok':True}

_desktop_operation=Lock()

def desktop_operation(operation_id, run):
 if not _desktop_operation.acquire(blocking=False):
  raise HTTPException(409,'Another sync or check is already running. Wait for it to finish.')
 token=sync.PROGRESS_ID.set(operation_id)
 try:
  sync.progress('Starting')
  return run()
 finally:
  sync.PROGRESS_ID.reset(token)
  _desktop_operation.release()

@router.post('/preview',dependencies=[Depends(desktop_only)])
def preview(payload:Preview):
 return desktop_operation(payload.operation_id,lambda:sync.preview(payload.groups,track=payload.track_changes))

@router.post('/apply',dependencies=[Depends(desktop_only)])
def apply(payload:Apply):
 return desktop_operation(payload.operation_id,lambda:sync.synchronize(payload.plan_id,payload.choices))

@router.get('/wire/identity')
def identity():return {'instance':sync.instance_id(),'schema':1,'protocol':sync.PROTOCOL}

@router.post('/wire/manifest')
def manifest(payload:Groups):return {'instance':sync.instance_id(),'groups':sync.manifest(payload.groups)}

@router.post('/wire/snapshot')
def snapshot(payload:Snapshot):return sync.export_snapshot(payload.group)

@router.post('/wire/read-media')
def read_media(payload:ReadMedia,current:AppUser=Depends(require_admin)):
 data=sync.export_media(payload.group,payload.digest,payload.reference,payload.offset)
 activity.media(sync,current.id,payload.operation_id,payload.reference,'pull',payload.offset+len(base64.b64decode(data)))
 return {'data':data}

class Documents(BaseModel):
 documents:list[dict]=Field(max_length=8)
 expected:dict[str,str]=Field(default_factory=dict)
 operation_id:str|None=None

@router.post('/wire/preflight')
def preflight(payload:Documents,current:AppUser=Depends(require_admin)):
 sync_enabled()
 operation_id=payload.operation_id or activity.legacy_start(sync,current.id,payload.documents)
 activity.phase(sync,current.id,operation_id,'Validating records before file transfer')
 from ..sync_student_diagnostic import record_comparison
 report=record_comparison(sync,payload.documents,payload.expected)
 try:
  result=sync.apply_documents(payload.documents,payload.expected,dry_run=True)
 except HTTPException as error:
  activity.phase(sync,current.id,operation_id,'Blocked before file transfer',complete=True,error=str(error.detail))
  if report is not None:
   report['server_preflight']='blocked';report['error']=str(error.detail);sync.write_private('student-comparison.json',report)
  raise
 if report is not None:
  report['server_preflight']='passed';sync.write_private('student-comparison.json',report)
 activity.phase(sync,current.id,operation_id,'Records validated; waiting for computer')
 return result

@router.post('/wire/prepare-media')
def prepare_media(payload:Documents,current:AppUser=Depends(require_admin)):
 sync_enabled()
 result=sync.prepare_media(payload.documents)
 activity.reuse(sync,current.id,payload.operation_id,result['present'],'push')
 return result

@router.post('/wire/write-media')
def write_media(payload:WriteMedia,current:AppUser=Depends(require_admin)):
 sync_enabled()
 if payload.protocol<sync.PROTOCOL:raise HTTPException(409,'Update the desktop app to v2026.022 or newer before syncing.')
 result=sync.receive_chunk(payload.reference,payload.offset,payload.total,payload.data)
 activity.media(sync,current.id,payload.operation_id,payload.reference,'push',result['offset'])
 return result

@router.post('/wire/apply')
async def wire_apply(request:Request,current:AppUser=Depends(require_admin)):
 sync_enabled()
 body=bytearray()
 async for chunk in request.stream():
  body.extend(chunk)
  if len(body)>28*1024*1024:sync.fail('Selected records exceed the 28 MB transaction limit. Sync fewer categories together.',413)
 try:
  payload=json.loads(body)
  if not isinstance(payload,dict):raise ValueError()
  if payload.get('protocol',1)<sync.PROTOCOL:raise HTTPException(409,'Update the desktop app to v2026.022 or newer before syncing.')
  if not {'documents','expected','protocol'}<=set(payload) or set(payload)-{'documents','expected','protocol','operation_id'} or not isinstance(payload['expected'],dict):raise ValueError()
 except (ValueError,TypeError):sync.fail('Invalid sync transaction.',400)
 from starlette.concurrency import run_in_threadpool
 operation_id=payload.get('operation_id')
 activity.phase(sync,current.id,operation_id,'Backing up and applying website records')
 try:result=await run_in_threadpool(sync.apply_documents,payload['documents'],payload['expected'])
 except HTTPException as error:
  activity.phase(sync,current.id,operation_id,'Stopped',complete=True,error=str(error.detail));raise
 activity.applied(sync,current.id,operation_id,result['groups'])
 return result
