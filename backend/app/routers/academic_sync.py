"""Authenticated administration and server-to-server Academic sync endpoints."""
import base64
import json
import os
import asyncio
from typing import Literal
from .. import image_previews,sync_jobs
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from .. import academic_sync as sync
from .. import sync_activity as activity
from ..models import AppUser
from ..security import require_admin

router=APIRouter(prefix='/api/academic-sync',tags=['academic synchronization'],dependencies=[Depends(require_admin)])

class Groups(BaseModel):
 media_profile:Literal['original','bw-omr-v1']='original'
 groups:list[str]=Field(min_length=1,max_length=8)
class Preview(Groups):
 track_changes:bool=False
class Pair(BaseModel):
 remember_password:bool|None=None
 media_profile:Literal['original','bw-omr-v1']|None=None
 username:str=Field(min_length=1,max_length=80)
 password:str=Field(min_length=1,max_length=128)
class Apply(BaseModel):
 plan_id:str
 choices:dict[str,str]={}
class Snapshot(BaseModel):
 media_profile:Literal['original','bw-omr-v1']='original'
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
         'connected':bool(connection) and not connection.get('needs_reconnect',False),'needs_reconnect':bool(connection.get('needs_reconnect')),'remembered_password':bool(connection.get('credentials')),'username':connection.get('username'),'media_profile':connection.get('media_profile','original'),
         'groups':[{'id':key,'label':value[0]} for key,value in sync.GROUPS.items()]}

@router.post('/connect',dependencies=[Depends(desktop_only)])
def connect(payload:Pair):return sync.pair(payload.username,payload.password,payload.media_profile,payload.remember_password)

@router.post('/disconnect',dependencies=[Depends(desktop_only)])
def disconnect():
 with sync_jobs.Lease(sync.PRIVATE):
  sync.write_private('connection.json',None);preferences=sync.read_private('automation.json',{}) or {};preferences['enabled']=False;sync.write_private('automation.json',preferences)
 return {'ok':True}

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

class PolicyIn(BaseModel):
 media_profile:Literal['original','bw-omr-v1']

@router.post('/media-policy',dependencies=[Depends(desktop_only)])
def media_policy(payload:PolicyIn):
 with sync_jobs.Lease(sync.PRIVATE):
  connection=sync.read_private('connection.json')
  if not connection:raise HTTPException(400,'Connect the academic website first.')
  connection['media_profile']=payload.media_profile;sync.write_private('connection.json',connection);sync.write_private('preview.json',None)
 return {'ok':True}

@router.post('/jobs',dependencies=[Depends(desktop_only)])
def start_job(payload:Apply):return sync_jobs.start(sync,payload.plan_id,payload.choices)

@router.get('/job',dependencies=[Depends(desktop_only)])
def current_job():return sync_jobs.status(sync)

class AutomationIn(BaseModel):
 enabled:bool=False
 groups:list[str]=Field(default_factory=list,max_length=8)
 interval_minutes:Literal[5,15,30,60]=15

@router.get('/automation',dependencies=[Depends(desktop_only)])
def automation():return sync.read_private('automation.json',{'enabled':False,'groups':[],'interval_minutes':15})

@router.post('/automation',dependencies=[Depends(desktop_only)])
def save_automation(payload:AutomationIn):
 if payload.enabled:
  sync.tables_for(payload.groups)
  if 'accounts' in payload.groups:raise HTTPException(400,'Account passwords and roles require a manual reviewed sync.')
 with sync_jobs.Lease(sync.PRIVATE):sync.write_private('automation.json',payload.model_dump())
 return {'ok':True}

@router.post('/preview',dependencies=[Depends(desktop_only)])
def preview(payload:Preview):return sync.preview(payload.groups,track=payload.track_changes)

@router.post('/apply',dependencies=[Depends(desktop_only)])
def apply(payload:Apply):return sync.synchronize(payload.plan_id,payload.choices)

@router.get('/wire/identity')
def identity():return {'instance':sync.instance_id(),'schema':1,'protocol':sync.PROTOCOL,'media_profiles':list(image_previews.PROFILES)}

@router.post('/wire/manifest')
def manifest(payload:Groups):
 with image_previews.policy(payload.media_profile):return {'instance':sync.instance_id(),'groups':sync.manifest(payload.groups)}

@router.post('/wire/snapshot')
def snapshot(payload:Snapshot):
 with image_previews.policy(payload.media_profile):return sync.export_snapshot(payload.group)

@router.post('/wire/read-media')
def read_media(payload:ReadMedia,current:AppUser=Depends(require_admin)):
 with image_previews.policy(payload.media_profile):data=sync.export_media(payload.group,payload.digest,payload.reference,payload.offset)
 activity.media(sync,current.id,payload.operation_id,payload.reference,'pull',payload.offset+len(base64.b64decode(data)))
 return {'data':data}

class Documents(BaseModel):
 media_profile:Literal['original','bw-omr-v1']='original'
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
  with image_previews.policy(payload.media_profile):result=sync.apply_documents(payload.documents,payload.expected,dry_run=True)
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
 with image_previews.policy(payload.media_profile):result=sync.prepare_media(payload.documents)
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
  if not {'documents','expected','protocol'}<=set(payload) or set(payload)-{'documents','expected','protocol','operation_id','media_profile'} or not isinstance(payload['expected'],dict):raise ValueError()
 except (ValueError,TypeError):sync.fail('Invalid sync transaction.',400)
 from starlette.concurrency import run_in_threadpool
 operation_id=payload.get('operation_id')
 activity.phase(sync,current.id,operation_id,'Backing up and applying website records')
 try:
  if payload.get('media_profile','original') not in image_previews.PROFILES:raise HTTPException(400,'Unsupported image policy')
  with image_previews.policy(payload.get('media_profile','original')):result=await run_in_threadpool(sync.apply_documents,payload['documents'],payload['expected'])
 except HTTPException as error:
  activity.phase(sync,current.id,operation_id,'Stopped',complete=True,error=str(error.detail));raise
 activity.applied(sync,current.id,operation_id,result['groups'])
 if result.get('relogin'):activity.phase(sync,current.id,operation_id,'Completed; reconnect after account changes',complete=True)
 return result
