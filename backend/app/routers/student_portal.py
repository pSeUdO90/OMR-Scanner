"""Students can read only their own assigned exams and published results."""
from fastapi import APIRouter,Depends,HTTPException,Response
from sqlalchemy import or_
from sqlalchemy.orm import Session
from ..database import get_db
from ..academic_models import StudentAccount
from ..models import AppUser,Student,Exam,ExamSheet
from ..exam_roster import ExamRosterMember
from ..security import get_current_user
from .student_scorecards import load_student_scorecard
router=APIRouter(prefix="/api/student-portal",tags=["student portal"])

def identity(db,user):
    if user.role!="student": raise HTTPException(403,"Student account required")
    link=db.get(StudentAccount,user.id)
    student=db.get(Student,link.student_id) if link else None
    if not student: raise HTTPException(403,"Ask an administrator to link your student record")
    return student

@router.get("")
def portal(response:Response,db:Session=Depends(get_db),user:AppUser=Depends(get_current_user)):
    student=identity(db,user);response.headers["Cache-Control"]="private, no-store"
    ids={x.exam_id for x in db.query(ExamRosterMember).filter_by(student_id=student.id)}
    ids.update(x.exam_id for x in db.query(ExamSheet).filter_by(student_id=student.id))
    exams=[]
    for exam in db.query(Exam).filter(Exam.id.in_(ids)).order_by(Exam.exam_date.desc()):
        sheets=db.query(ExamSheet).filter_by(student_id=student.id,exam_id=exam.id,status="evaluated").all()
        published=exam.status=="published" and len(sheets)==1
        sheet=sheets[0] if published else None
        exams.append({"id":exam.id,"name":exam.name,"exam_date":str(exam.exam_date),"status":exam.status,
            "sheet_id":sheet.id if sheet else None,"score":sheet.raw_score if sheet else None,
            "percentage":(100*sheet.raw_score/sheet.max_score if sheet.max_score else None) if sheet else None})
    return {"student":{k:getattr(student,k) for k in ("id","roll_no","name","class_name","section","session")},"exams":exams}

@router.get("/exams/{exam_id}/reports/{sheet_id}")
def report(exam_id:int,sheet_id:int,response:Response,db:Session=Depends(get_db),user:AppUser=Depends(get_current_user)):
    student=identity(db,user)
    sheet=db.query(ExamSheet).filter_by(id=sheet_id,exam_id=exam_id,student_id=student.id).first()
    if not sheet: raise HTTPException(404,"Report not found")
    response.headers["Cache-Control"]="private, no-store"
    return load_student_scorecard(db,exam_id,sheet_id)
