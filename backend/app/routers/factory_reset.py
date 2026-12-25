"""Owner-only, explicitly scoped receiver reset. No automatic execution."""
import json

from fastapi import APIRouter,Depends,Request,HTTPException
from pydantic import BaseModel,Field,SecretStr
from starlette.concurrency import run_in_threadpool
from .. import factory_reset as reset
from ..security import require_admin
from ..models import AppUser
router=APIRouter(prefix='/api/factory-reset',tags=['factory reset'],dependencies=[Depends(require_admin)])
class Selection(BaseModel):
 categories:list[str]=Field(min_length=1,max_length=13)
class Confirm(BaseModel):
 plan_id:str=Field(min_length=12,max_length=100)
 key:SecretStr=Field(max_length=128)
 confirmation:str=Field(max_length=80)
def origin(request:Request):
 if request.headers.get('origin')!='https://academic.jeeneetprep.in':raise HTTPException(403,'Academic website origin required')
@router.get('/options')
def options(user:AppUser=Depends(require_admin)):return reset.options(user)
@router.post('/preview')
def preview(value:Selection,request:Request,user:AppUser=Depends(require_admin)):
 origin(request);return reset.preview(user,value.categories)
@router.post('/execute', status_code=202)
async def execute(request:Request,user:AppUser=Depends(require_admin)):
 origin(request)
 reset.guard(user)
 # Validation errors must never reflect a submitted key back to clients or logs.
 body=bytearray()
 async for chunk in request.stream():
  if len(body)+len(chunk)>2048:raise HTTPException(413,'Reset request is too large.')
  body.extend(chunk)
 try:
  value=Confirm.model_validate(json.loads(body))
 except ValueError:
  raise HTTPException(400,'Invalid reset request.') from None
 await run_in_threadpool(reset.start,user,value.plan_id,value.key.get_secret_value(),value.confirmation)
 return {'accepted':True}

@router.get('/status')
@router.get('/progress')
def status(user:AppUser=Depends(require_admin)):
 return reset.status(user)
