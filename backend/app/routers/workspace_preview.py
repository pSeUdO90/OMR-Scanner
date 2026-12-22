"""Read-only, bounded initial payloads for OMR workspace previews."""
from fastapi import APIRouter,Depends,HTTPException,Query
from sqlalchemy import func
from sqlalchemy.orm import Session,joinedload,selectinload
from ..database import get_db
from ..security import get_current_user
from ..permissions import user_can
from ..models import AppUser,Exam,Student,ExamSubjectMap
from .exams import _exam_out
router=APIRouter(prefix='/api/workspace-preview',tags=['incremental workspace previews'])
def allowed(user,db,tab):
 if not user_can(user,tab,'view',db):raise HTTPException(403,'This preview is not assigned to your account')
@router.get('/overview')
def overview(user:AppUser=Depends(get_current_user),db:Session=Depends(get_db)):
 allowed(user,db,'dashboard');counts=dict(db.query(Exam.status,func.count(Exam.id)).group_by(Exam.status).all())
 return {'students':db.query(func.count(Student.id)).scalar() if user_can(user,'students','view',db) else None,'evaluated':counts.get('evaluated',0)+counts.get('published',0),'published':counts.get('published',0),'drafts':counts.get('draft',0),'total':sum(counts.values())}
@router.get('/exams')
def exams(offset:int=Query(0,ge=0),limit:int=Query(12,ge=1,le=40),completed_only:bool=False,user:AppUser=Depends(get_current_user),db:Session=Depends(get_db)):
 allowed(user,db,'exams');query=db.query(Exam)
 if completed_only:query=query.filter(Exam.status.in_(['evaluated','published']))
 total=query.count();rows=query.options(joinedload(Exam.layout),selectinload(Exam.sheets),selectinload(Exam.subject_maps).joinedload(ExamSubjectMap.subject)).order_by(Exam.id.desc()).offset(offset).limit(limit).all()
 return {'items':[_exam_out(row).model_dump(mode='json') for row in rows],'total':total,'next_offset':offset+len(rows),'has_more':offset+len(rows)<total}
