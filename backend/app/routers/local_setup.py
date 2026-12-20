"""Local, owner-operated password setup. Never reachable through the public relay."""
import os,secrets
from fastapi import APIRouter,Request,Depends,HTTPException
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import AppUser,UserSession
from ..security import verify_password,hash_password
router=APIRouter()
def local_only(request):
 if os.environ.get('ACADEMIC_SUITE')!='1' or not request.client or request.client.host not in ('127.0.0.1','::1') or 'x-forwarded-for' in request.headers:raise HTTPException(404,'Not found')
@router.get('/setup-academic',response_class=HTMLResponse)
def page(request:Request):
 local_only(request)
 return '''<!doctype html><html><head><meta charset="utf-8"><title>Academic account setup</title><style>body{font:16px system-ui;background:#f3f5f2;color:#173a2d}main{max-width:500px;margin:60px auto;background:white;padding:32px;border-radius:16px}label{display:block;margin:18px 0}input{display:block;width:95%;padding:10px;margin-top:7px}button{padding:12px 20px;background:#235d45;color:white;border:0;border-radius:7px}</style></head><body><main><h1>Set your academic password</h1><p>This form runs only on your computer. It changes the new academic copy, leaving your original OMR installation unchanged.</p><form id="form"><label>Existing username<input id="username" autocomplete="username" required value="admin"></label><label>Current password<input id="current" type="password" autocomplete="current-password" required></label><label>New password (12 or more characters)<input id="password" type="password" autocomplete="new-password" minlength="12" required></label><label>Confirm new password<input id="confirm" type="password" autocomplete="new-password" minlength="12" required></label><button>Save my password</button></form><p id="result" role="status"></p><a href="https://academic.jeeneetprep.in">Open the academic website</a></main><script>document.querySelector('#form').onsubmit=async e=>{e.preventDefault();const v=id=>document.getElementById(id).value,result=document.querySelector('#result');if(v('password')!==v('confirm')){result.textContent='The new passwords do not match.';return}try{const r=await fetch('/api/academic-setup/password',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:v('username'),current_password:v('current'),new_password:v('password')})}),d=await r.json();if(!r.ok)throw Error(d.detail||'Could not save');document.querySelector('#form').reset();result.textContent='Saved. Use your new password on the academic website.';}catch(e){result.textContent=e.message}};</script></body></html>'''
@router.post('/api/academic-setup/password')
async def password(request:Request,db:Session=Depends(get_db)):
 local_only(request)
 if request.headers.get('origin')!='http://127.0.0.1:5185':raise HTTPException(403,'Use the local setup page')
 value=await request.json();user=db.query(AppUser).filter_by(username=str(value.get('username','')).strip(),is_active=True).first()
 if not user or not verify_password(str(value.get('current_password','')),user.password_hash):raise HTTPException(401,'Current username or password is incorrect')
 new=value.get('new_password','')
 if not isinstance(new,str) or not 12<=len(new)<=128 or new in ('admin','password') or verify_password(new,user.password_hash):raise HTTPException(400,'Choose a different password of 12 to 128 characters')
 user.password_hash=hash_password(new);user.must_change_password=False;db.query(UserSession).filter_by(user_id=user.id).delete();db.commit();return {'ok':True}
