"""Read-only, bounded initial payloads for OMR workspace previews."""
from fastapi import APIRouter,Depends,HTTPException,Query
from sqlalchemy import func,case,or_
from sqlalchemy.orm import Session,joinedload,selectinload
from ..database import get_db
from ..security import get_current_user
from ..permissions import user_can
from ..models import AppUser,Exam,Student,ExamSubjectMap,ExamSheet
from ..exam_teachers import tagging_status_many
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
 total=query.count();rows=query.options(joinedload(Exam.layout),selectinload(Exam.subject_maps).joinedload(ExamSubjectMap.subject)).order_by(Exam.id.desc()).offset(offset).limit(limit).all()
 ids=[row.id for row in rows]
 counts={key:(count,evaluated) for key,count,evaluated in db.query(ExamSheet.exam_id,func.count(ExamSheet.id),func.sum(case((ExamSheet.status.in_(['evaluated','unmatched']),1),else_=0))).filter(ExamSheet.exam_id.in_(ids)).group_by(ExamSheet.exam_id)} if ids else {}
 tags=tagging_status_many(db,rows) if rows else {}
 return {'items':[_exam_out(row,sheet_counts=counts.get(row.id,(0,0)),tags=tags[row.id]).model_dump(mode='json') for row in rows],'total':total,'next_offset':offset+len(rows),'has_more':offset+len(rows)<total}

@router.get('/students')
def students(offset:int=Query(0,ge=0),limit:int=Query(40,ge=1,le=100),q:str=Query('',max_length=200),user:AppUser=Depends(get_current_user),db:Session=Depends(get_db)):
 allowed(user,db,'students');query=db.query(Student)
 if q.strip():
  term='%'+q.strip().replace('!','!!').replace('%','!%').replace('_','!_')+'%'
  query=query.filter(or_(*[column.ilike(term,escape='!') for column in (Student.roll_no,Student.name,Student.gender,Student.class_name,Student.section,Student.session)]))
 total=query.count();rows=query.order_by(Student.roll_no,Student.id).offset(offset).limit(limit).all()
 from ..schemas import StudentOut
 return {'items':[StudentOut.model_validate(row).model_dump(mode='json') for row in rows],'total':total,'next_offset':offset+len(rows),'has_more':offset+len(rows)<total}
