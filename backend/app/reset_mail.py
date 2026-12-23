"""Deliver only the configured owner's reset OTP through the academic mail relay."""
import json,os
from pathlib import Path
import httpx
from fastapi import HTTPException

def send_code(email,code,labels):return _send(email,code,'reset-email',labels)

def send_password_code(email,code):return _send(email,code,'login-reset-email',[])

def _send(email,code,action,labels):
 path=os.environ.get('ACADEMIC_RESET_WORKER_CONFIG','')
 try:
  config=json.loads(Path(path).read_text(encoding='utf-8-sig'))
  if config['endpoint']!='https://academic.jeeneetprep.in/studio-v2/api.php':raise ValueError('Invalid endpoint')
  with httpx.Client(trust_env=False,follow_redirects=False,timeout=20) as client:
   response=client.post('https://academic.jeeneetprep.in/connection/academic-rpc.php?bridge='+action,headers={'Authorization':'Bearer '+config['token']},json={'recipient':email,'code':code,'options':labels})
   response.raise_for_status()
   if not response.json().get('accepted'):raise ValueError('Mail not accepted')
 except Exception:
  raise HTTPException(503,'The email server did not confirm delivery acceptance. No reset code was activated. Retry later.') from None
