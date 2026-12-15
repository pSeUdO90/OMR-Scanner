import json
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,ConfigDict,Field,ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..database import get_db
from ..permissions import require_resource_permission
from ..academic import ExamTemplate,lock_for_change,selected_classes,validate_exam_assignment
from ..models import OmrLayout,Subject
from ..schemas import ExamIn
from ..exam_validation import validate_marking,validate_subject_maps
from ..marking import JEE_ADV, section_rules

router=APIRouter(prefix='/api/exam-templates',tags=['exam templates'],dependencies=[Depends(require_resource_permission)])
class TemplateIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    name:str=Field(min_length=1,max_length=160)
    description:str=Field(default='',max_length=2000)
    config:dict
FIELDS=('syllabus_id','exam_type','duration_minutes','correct_marks','wrong_marks','unattempted_marks','marking_scheme','marking_sections','layout_id','class_name','class_names','section','batch','subject_maps')
def out(row):
    config=json.loads(row.config_json)
    config['class_names']=selected_classes(config.get('class_name'),config.get('class_names'))
    return {'id':row.id,'name':row.name,'description':row.description,'config':config}

def checked(payload,db,previous):
    extra=set(payload.config)-set(FIELDS)
    if extra:raise HTTPException(400,'Templates contain settings only; remove unsupported fields: '+', '.join(sorted(extra)))
    try:model=ExamIn.model_validate({'name':'Template','exam_date':'2000-01-01',**payload.config})
    except ValidationError:raise HTTPException(400,'The template contains invalid exam settings.') from None
    if not 1<=model.duration_minutes<=1440:raise HTTPException(400,'Duration must be between 1 and 1440 minutes.')
    layout=db.get(OmrLayout,model.layout_id)
    if not layout or not (layout.is_builtin or layout.is_finalized):raise HTTPException(400,'Choose a finalized OMR layout.')
    if model.syllabus_id is not None:
        from .exams import _validate_exam_syllabus
        _validate_exam_syllabus(db, model.syllabus_id)
    classes,section=validate_exam_assignment(db,model.class_name,model.class_names,model.section,previous=previous)
    try:
        validate_marking(model.correct_marks,model.wrong_marks,model.unattempted_marks)
        section_rules(model.marking_scheme, model.marking_sections, layout)
        maps=[entry.model_dump() for entry in model.subject_maps]
        if maps:validate_subject_maps(maps,layout.total_questions,{s.id for s in db.query(Subject)})
    except ValueError as error:raise HTTPException(400,str(error)) from error
    fields=set(FIELDS)-{'subject_maps'}
    if model.syllabus_id is None:fields.discard('syllabus_id')
    if model.marking_scheme!=JEE_ADV:
        fields-={'marking_scheme','marking_sections'}
    result=model.model_dump(include=fields)
    result.update(class_name=classes[0] if classes else '',class_names=classes,section=section,subject_maps=maps)
    return result
def save(db,row,payload,previous=()):
    row.name=payload.name.strip()
    if not row.name:raise HTTPException(400,'Enter a template name.')
    row.description=payload.description;row.config_json=json.dumps(checked(payload,db,previous));db.add(row)
    try:db.commit()
    except IntegrityError:db.rollback();raise HTTPException(409,'A template with this name already exists.')
    return out(row)
@router.get('')
def templates(db:Session=Depends(get_db)):return [out(row) for row in db.query(ExamTemplate).order_by(ExamTemplate.name)]
@router.post('')
def create_template(payload:TemplateIn,db:Session=Depends(get_db)):return save(db,ExamTemplate(),payload)
@router.put('/{template_id}')
def update_template(template_id:int,payload:TemplateIn,db:Session=Depends(get_db)):
    lock_for_change(db)
    row=db.get(ExamTemplate,template_id)
    if not row:raise HTTPException(404,'Template not found')
    return save(db,row,payload,out(row)['config']['class_names'])
@router.delete('/{template_id}')
def delete_template(template_id:int,db:Session=Depends(get_db)):
    row=db.get(ExamTemplate,template_id)
    if not row:raise HTTPException(404,'Template not found')
    db.delete(row);db.commit();return {'ok':True}
