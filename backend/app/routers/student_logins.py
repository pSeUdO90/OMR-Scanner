from fastapi import APIRouter,Depends,HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel,Field
from sqlalchemy.orm import Session
from ..database import get_db
from ..security import require_admin
from ..models import AppUser,Student
from ..academic import lock_for_change
from .. import student_logins as accounts
router=APIRouter(prefix='/api/student-logins',tags=['unified student accounts'],dependencies=[Depends(require_admin)])
class Provision(BaseModel):
 student_ids:list[int]|None=Field(default=None,max_length=5000)
@router.post('/provision')
def provision(payload:Provision,current:AppUser=Depends(require_admin),db:Session=Depends(get_db)):
 if payload.student_ids is not None and (not payload.student_ids or len(set(payload.student_ids))!=len(payload.student_ids) or any(i<=0 for i in payload.student_ids)):raise HTTPException(400,'Choose distinct student IDs.')
 accounts.verified_backup();lock_for_change(db)
 query=db.query(Student).order_by(Student.roll_no)
 if payload.student_ids is not None:query=query.filter(Student.id.in_(payload.student_ids))
 students=query.all()
 if payload.student_ids is not None and len(students)!=len(payload.student_ids):raise HTTPException(409,'The student list changed. Reload before creating accounts.')
 created=[]
 for student in students:
  user,password=accounts.ensure_login(db,student)
  if password:created.append((student,user,password))
 data=accounts.workbook(created);db.commit()
 return StreamingResponse(iter([data]),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename=New-Student-Logins.xlsx','Cache-Control':'no-store','X-Accounts-Created':str(len(created))})
