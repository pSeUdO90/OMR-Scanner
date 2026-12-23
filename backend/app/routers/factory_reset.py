"""Owner-only, explicitly scoped receiver reset. No automatic execution."""
from fastapi import APIRouter,Depends,Request,HTTPException
from pydantic import BaseModel,Field
from .. import factory_reset as reset
from ..security import require_admin
from ..models import AppUser
from ..reset_mail import send_code
router=APIRouter(prefix='/api/factory-reset',tags=['factory reset'],dependencies=[Depends(require_admin)])
class Selection(BaseModel):
 categories:list[str]=Field(min_length=1,max_length=13)
class Challenge(BaseModel):
 plan_id:str=Field(min_length=12,max_length=100)
class Confirm(Challenge):
 code:str=Field(pattern=r'^\d{6}$')
 confirmation:str=Field(max_length=80)
def origin(request:Request):
 if request.headers.get('origin')!='https://academic.jeeneetprep.in':raise HTTPException(403,'Academic website origin required')
@router.get('/options')
def options(user:AppUser=Depends(require_admin)):return reset.options(user)
@router.post('/preview')
def preview(value:Selection,request:Request,user:AppUser=Depends(require_admin)):
 origin(request);return reset.preview(user,value.categories)
@router.post('/request-code')
def request_code(value:Challenge,request:Request,user:AppUser=Depends(require_admin)):
 origin(request);return reset.request_otp(user,value.plan_id,send_code)
@router.post('/execute')
def execute(value:Confirm,request:Request,user:AppUser=Depends(require_admin)):
 origin(request);return reset.execute(user,value.plan_id,value.code,value.confirmation)
@router.get('/status')
def status(user:AppUser=Depends(require_admin)):
 reset.guard(user);return reset.read('status.json',{'running':False,'phase':'Ready'})
