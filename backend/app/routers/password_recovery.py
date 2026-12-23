from fastapi import APIRouter,Request,HTTPException
from pydantic import BaseModel,Field
from .. import password_recovery as recovery
from ..reset_mail import send_password_code
router=APIRouter(prefix='/api/auth/recovery',tags=['main login recovery'])
class Username(BaseModel):
 username:str=Field(min_length=1,max_length=80)
class Reset(Username):
 code:str=Field(pattern=r'^\d{6}$')
 new_password:str=Field(min_length=8,max_length=128)
def origin(request):
 if request.headers.get('origin')!='https://academic.jeeneetprep.in':raise HTTPException(403,'Academic website origin required.')
@router.get('/options')
def options():return recovery.options()
@router.post('/request')
def request_code(payload:Username,request:Request):
 origin(request);return recovery.request_code(payload.username,request.client.host if request.client else 'unknown',send_password_code)
@router.post('/reset')
def reset(payload:Reset,request:Request):
 origin(request);return recovery.reset(payload.username,payload.code,payload.new_password)
