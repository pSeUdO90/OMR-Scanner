"""Previewed imports of one old examination for existing students only."""
import hashlib,json,zipfile
from datetime import date,datetime
from fastapi import APIRouter,Depends,File,Form,HTTPException,UploadFile
from fastapi.responses import Response
from pydantic import BaseModel,ConfigDict,Field,model_validator
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from ..academic import lock_for_change
from ..database import get_db
from ..historical_marks import HistoricalTestIn,BULK_HEADERS,MAX_BYTES,canonical,parse_file,records
from ..models import Student
from ..report_models import HistoricalTest
from ..permissions import require_resource_permission
from ..syllabus_service import workbook

router=APIRouter(prefix='/api/historical-exams',tags=['historical exams'],dependencies=[Depends(require_resource_permission)])

class OldExamIn(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True,allow_inf_nan=False)
    external_id:str=Field(min_length=1,max_length=100)
    name:str=Field(min_length=1,max_length=200)
    exam_date:date
    exam_type:str=Field(default='Other',min_length=1,max_length=60)
    max_score:float=Field(gt=0,le=1_000_000)
    syllabus:str=Field(default='',max_length=6000)
    comparison_group:str=Field(default='',max_length=150)
    @model_validator(mode='after')
    def valid(self):
        HistoricalTestIn(**self.model_dump(),score=0)
        return self

class MarkIn(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    roll_no:str=Field(min_length=1,max_length=32)
    student_name:str=Field(default='',max_length=200)
    test:HistoricalTestIn

class ImportIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    state:str=Field(min_length=64,max_length=64)
    marks:list[MarkIn]=Field(min_length=1,max_length=500)
    replace_existing:bool=False

def resolved(db,marks):
    rolls=[m.roll_no for m in marks]
    if len(set(rolls))!=len(rolls):raise HTTPException(400,'A student may appear only once after grouping subject rows')
    students={s.roll_no:s for s in db.query(Student).filter(Student.roll_no.in_(rolls))}
    errors=[];matched=[];states=[];metadata=None
    for mark in marks:
        student=students.get(mark.roll_no)
        if not student:
            errors.append(f'Roll {mark.roll_no}: no existing student. Use the current roll, preserving leading zeros.');continue
        if mark.student_name and ' '.join(mark.student_name.casefold().split())!=' '.join(student.name.casefold().split()):
            errors.append(f'Roll {mark.roll_no}: student name does not match {student.name}. Correct the file.');continue
        common={k:v for k,v in mark.test.model_dump(mode='json').items() if k in ('external_id','name','exam_date','exam_type','max_score','comparison_group')}
        common['external_id']=common['external_id'].casefold()
        if metadata is not None and common!=metadata:raise HTTPException(400,'All students in this upload must belong to the same old exam')
        metadata=common
        rows,state=records(db,student.id)
        old=next((r for r in rows if r.external_id==mark.test.external_id.casefold()),None)
        value=canonical(mark.test.model_dump(mode='json'))
        action='new' if old is None else 'unchanged' if old.data_json==value else 'replace'
        states.append((student.id,student.roll_no,student.name,state))
        matched.append((student,mark,old,action,value))
    state=hashlib.sha256(canonical(sorted(states)).encode()).hexdigest()
    return matched,errors,state

@router.get('/template.xlsx')
def template():
    return Response(workbook(BULK_HEADERS,[]),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename=old-exam-marks.xlsx'})

@router.get('')
def list_old_exams(db:Session=Depends(get_db)):
    groups={}
    for row in db.query(HistoricalTest):
        data=json.loads(row.data_json)
        key=(row.external_id,data['name'],data['exam_date'],data['max_score'])
        group=groups.setdefault(key,{'test_id':data['external_id'],'name':data['name'],'exam_date':data['exam_date'],'max_score':data['max_score'],'students':0})
        group['students']+=1
    return sorted(groups.values(),key=lambda r:(r['exam_date'],r['test_id']),reverse=True)

@router.post('/preview')
def preview(details:str=Form(...),file:UploadFile=File(...),db:Session=Depends(get_db)):
    try:
        exam=OldExamIn.model_validate_json(details)
        marks=[MarkIn.model_validate(m) for m in parse_file(file.file.read(MAX_BYTES+1),file.filename or '',exam_details=exam.model_dump(mode='json'))]
    except (ValueError,TypeError,UnicodeError,zipfile.BadZipFile,KeyError) as exc:raise HTTPException(400,str(exc)) from exc
    matched,errors,state=resolved(db,marks)
    return {'state':state,'valid':not errors,'errors':errors,'marks':[m.model_dump(mode='json') for m in marks],
        'matches':[{'student_id':s.id,'roll_no':s.roll_no,'name':s.name,'score':m.test.score,'max_score':m.test.max_score,'action':a} for s,m,old,a,value in matched]}

@router.post('/import')
def import_marks(payload:ImportIn,db:Session=Depends(get_db)):
    lock_for_change(db)
    matched,errors,state=resolved(db,payload.marks)
    if errors:raise HTTPException(400,'; '.join(errors))
    if state!=payload.state:raise HTTPException(409,'Students or historical marks changed since preview. Preview the file again.')
    if not payload.replace_existing and any(a=='replace' for s,m,old,a,value in matched):raise HTTPException(409,'Existing marks differ. Approve replacement explicitly or use another Test ID.')
    counts={'created':0,'updated':0,'unchanged':0}
    for student,mark,old,action,value in matched:
        if action=='new':
            db.add(HistoricalTest(student_id=student.id,external_id=mark.test.external_id.casefold(),data_json=value));counts['created']+=1
        elif action=='replace':old.data_json=value;old.updated_at=datetime.now();counts['updated']+=1
        else:counts['unchanged']+=1
    try:db.commit()
    except IntegrityError as exc:
        db.rollback();raise HTTPException(409,'Marks changed during import. Preview and retry.') from exc
    return counts
