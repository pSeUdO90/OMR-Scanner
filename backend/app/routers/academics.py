from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field,ConfigDict
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from ..database import get_db
from ..permissions import require_resource_permission
from ..academic import AcademicClass,AcademicSection,class_rows,label,key,referenced,lock_for_change
from ..teacher_models import teacher_assignments_reference

router=APIRouter(prefix='/api/classes',tags=['classes'],dependencies=[Depends(require_resource_permission)])
class NameIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    name:str=Field(min_length=1,max_length=40)
def commit(db):
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'That class or section already exists.')
@router.get('')
def classes(db:Session=Depends(get_db)):return class_rows(db)
@router.post('')
def add_class(payload:NameIn,db:Session=Depends(get_db)):
    name=label(payload.name);row=AcademicClass(name=name,name_key=key(name));db.add(row);commit(db)
    return {'id':row.id,'name':row.name,'sections':[]}
@router.post('/{class_id}/sections')
def add_section(class_id:int,payload:NameIn,db:Session=Depends(get_db)):
    if not db.get(AcademicClass,class_id):raise HTTPException(404,'Class not found')
    name=label(payload.name,20);row=AcademicSection(class_id=class_id,class_key=class_id,name=name,name_key=key(name));db.add(row);commit(db)
    return {'id':row.id,'name':row.name}
@router.delete('/{class_id}')
def delete_class(class_id:int,db:Session=Depends(get_db)):
    lock_for_change(db)
    row=db.get(AcademicClass,class_id)
    if not row:raise HTTPException(404,'Class not found')
    if teacher_assignments_reference(db,class_id):raise HTTPException(409,'This class is used by teacher assignments and cannot be deleted.')
    if referenced(db,row.name):raise HTTPException(409,'This class is used by students, exams or templates and cannot be deleted.')
    db.query(AcademicSection).filter_by(class_id=class_id).delete();db.delete(row);db.commit();return {'ok':True}
@router.delete('/{class_id}/sections/{section_id}')
def delete_section(class_id:int,section_id:int,db:Session=Depends(get_db)):
    lock_for_change(db)
    group=db.get(AcademicClass,class_id);row=db.get(AcademicSection,section_id)
    if not group or not row or row.class_id!=class_id:raise HTTPException(404,'Section not found')
    if teacher_assignments_reference(db,class_id,section_id):raise HTTPException(409,'This section is used by teacher assignments and cannot be deleted.')
    if referenced(db,group.name,row.name):raise HTTPException(409,'This section is in use and cannot be deleted.')
    db.delete(row);db.commit();return {'ok':True}
