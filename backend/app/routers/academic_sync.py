"""Authenticated administration and server-to-server Academic sync endpoints."""
import base64
import json
import os
import asyncio
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from .. import academic_sync as sync
from ..security import require_admin

router=APIRouter(prefix='/api/academic-sync',tags=['academic synchronization'],dependencies=[Depends(require_admin)])

class Groups(BaseModel):
 groups:list[str]=Field(min_length=1,max_length=8)
class Pair(BaseModel):
 username:str=Field(min_length=1,max_length=80)
 password:str=Field(min_length=1,max_length=128)
class Apply(BaseModel):
 plan_id:str
 choices:dict[str,str]={}
class Snapshot(BaseModel):
 group:str
class ReadMedia(Snapshot):
 reference:str
 offset:int=Field(ge=0)
 digest:str
class WriteMedia(BaseModel):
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

@router.post('/preview',dependencies=[Depends(desktop_only)])
def preview(payload:Groups):return sync.preview(payload.groups)

@router.post('/apply',dependencies=[Depends(desktop_only)])
def apply(payload:Apply):return sync.synchronize(payload.plan_id,payload.choices)

@router.get('/wire/identity')
def identity():return {'instance':sync.instance_id(),'schema':1,'protocol':sync.PROTOCOL}

@router.post('/wire/manifest')
def manifest(payload:Groups):return {'instance':sync.instance_id(),'groups':sync.manifest(payload.groups)}

@router.post('/wire/snapshot')
def snapshot(payload:Snapshot):return sync.export_snapshot(payload.group)

@router.post('/wire/read-media')
def read_media(payload:ReadMedia):
 return {'data':sync.export_media(payload.group,payload.digest,payload.reference,payload.offset)}

class Documents(BaseModel):
 documents:list[dict]=Field(max_length=8)
 expected:dict[str,str]=Field(default_factory=dict)

@router.post('/wire/preflight')
def preflight(payload:Documents):
 sync_enabled()
 return sync.apply_documents(payload.documents,payload.expected,dry_run=True)

@router.post('/wire/prepare-media')
def prepare_media(payload:Documents):
 sync_enabled()
 return sync.prepare_media(payload.documents)

@router.post('/wire/write-media')
def write_media(payload:WriteMedia):
 sync_enabled()
 if payload.protocol<sync.PROTOCOL:raise HTTPException(409,'Update the desktop app to v2026.022 or newer before syncing.')
 return sync.receive_chunk(payload.reference,payload.offset,payload.total,payload.data)

@router.post('/wire/apply')
async def wire_apply(request:Request):
 sync_enabled()
 body=bytearray()
 async for chunk in request.stream():
  body.extend(chunk)
  if len(body)>28*1024*1024:sync.fail('Selected records exceed the 28 MB transaction limit. Sync fewer categories together.',413)
 try:
  payload=json.loads(body)
  if payload.get('protocol',1)<sync.PROTOCOL:raise HTTPException(409,'Update the desktop app to v2026.022 or newer before syncing.')
  if set(payload)!={'documents','expected','protocol'} or not isinstance(payload['expected'],dict):raise ValueError()
 except (ValueError,TypeError):sync.fail('Invalid sync transaction.',400)
 from starlette.concurrency import run_in_threadpool
 return await run_in_threadpool(sync.apply_documents,payload['documents'],payload['expected'])
