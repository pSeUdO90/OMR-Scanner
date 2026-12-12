from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import Subject
from ..permissions import require_resource_permission
from ..question_bank_models import BankQuestion
from ..syllabus_models import Curriculum, SyllabusNode, ExamSyllabus,QuestionConcept,QuestionMapping,MappingAudit,StudyAction
from ..profile_models import ConceptLearningState
from ..academic import lock_for_change
import json
from ..syllabus_service import catalog, clean_name, curriculum, norm, read_table, workbook

router=APIRouter(prefix='/api/syllabus',tags=['syllabus'],dependencies=[Depends(require_resource_permission)])


class Input(BaseModel):
    model_config=ConfigDict(extra='forbid')


class CurriculumIn(Input):
    name:str=Field(min_length=1,max_length=160)
    class_name:str=Field(default='',max_length=40)
    version:str=Field(min_length=1,max_length=80)
    description:str=Field(default='',max_length=2000)


class CurriculumEdit(CurriculumIn):
    archived:StrictBool=False


class NodeIn(Input):
    subject_id:StrictInt=Field(gt=0)
    parent_id:StrictInt|None=None
    name:str=Field(min_length=1,max_length=160)
    description:str=Field(default='',max_length=2000)


class NodeEdit(Input):
    name:str=Field(min_length=1,max_length=160)
    description:str=Field(default='',max_length=2000)
    archived:StrictBool=False


def out(c):
    return {k:getattr(c,k) for k in ['id','name','class_name','version','description','archived']}


def deletion_block(db,curriculum_id):
    if db.query(BankQuestion.id).join(SyllabusNode, BankQuestion.node_id == SyllabusNode.id).filter(
        SyllabusNode.curriculum_id == curriculum_id
    ).first():
        return 'This syllabus is used by the Question Bank. Archive the syllabus to retain those questions.'
    if db.query(ExamSyllabus).filter_by(curriculum_id=curriculum_id).first():return 'This syllabus is mapped to an exam. Remove its exam mapping before deleting it.'
    ids=[row.id for row in db.query(SyllabusNode).filter_by(curriculum_id=curriculum_id)]
    if ids and (db.query(QuestionConcept).filter(QuestionConcept.node_id.in_(ids)).first()
        or db.query(QuestionMapping).filter(QuestionMapping.primary_concept_id.in_(ids)).first()
        or db.query(StudyAction).filter(StudyAction.node_id.in_(ids)).first()
        or db.query(ConceptLearningState).filter(ConceptLearningState.node_id.in_(ids)).first()):
        return 'This syllabus is used by question tags or student learning records. Archive it to retain that history.'
    for audit in db.query(MappingAudit):
        for raw in [audit.before_json,audit.after_json]:
            if json.loads(raw or '{}').get('curriculum_id')==curriculum_id:return 'This syllabus is retained in exam mapping history. Archive it instead.'
    return ''


@router.get('/curricula/{curriculum_id}/usage')
def syllabus_usage(curriculum_id:int,db:Session=Depends(get_db)):
    curriculum(db,curriculum_id);reason=deletion_block(db,curriculum_id)
    return {'can_delete':not reason,'reason':reason,'mapped_exams':db.query(ExamSyllabus).filter_by(curriculum_id=curriculum_id).count()}


@router.delete('/curricula/{curriculum_id}')
def delete_syllabus(curriculum_id:int,db:Session=Depends(get_db)):
    lock_for_change(db)
    row=curriculum(db,curriculum_id);reason=deletion_block(db,curriculum_id)
    if reason:raise HTTPException(409,reason)
    # Delete leaves before parents; no mapped or student evidence is cascaded away.
    for level in ['subtopic','topic','chapter']:
        db.query(SyllabusNode).filter_by(curriculum_id=curriculum_id,level=level).delete(synchronize_session=False)
    db.delete(row);db.commit();return {'ok':True}


def commit(db):
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'That syllabus or concept already exists. Refresh and use the existing entry.')


@router.get('/curricula')
def list_curricula(db:Session=Depends(get_db)):
    return [out(c) for c in db.query(Curriculum).order_by(Curriculum.name,Curriculum.version).all()]


@router.post('/curricula')
def create_curriculum(payload:CurriculumIn,db:Session=Depends(get_db)):
    values=payload.model_dump();values['name']=clean_name(values['name']);values['class_name']=values['class_name'].strip();values['version']=values['version'].strip()
    if not values['version']:raise HTTPException(400,'A syllabus version is required')
    c=Curriculum(**values,identity_key=norm(values['name'])+'\x1f'+norm(values['class_name'])+'\x1f'+norm(values['version']))
    db.add(c);commit(db);return out(c)


@router.put('/curricula/{curriculum_id}')
def edit_curriculum(curriculum_id:int,payload:CurriculumEdit,db:Session=Depends(get_db)):
    c=curriculum(db,curriculum_id)
    if (payload.class_name.strip()!=c.class_name or payload.version.strip()!=c.version) and db.query(ExamSyllabus).filter_by(curriculum_id=c.id).first():
        raise HTTPException(409,'This version is used by an exam. Create a new syllabus version for a different class or version.')
    values=payload.model_dump();values['name']=clean_name(values['name']);values['class_name']=values['class_name'].strip();values['version']=values['version'].strip()
    if not values['version']:raise HTTPException(400,'A syllabus version is required')
    for key,value in values.items():setattr(c,key,value)
    c.identity_key=norm(c.name)+'\x1f'+norm(c.class_name)+'\x1f'+norm(c.version)
    commit(db);return out(c)


@router.get('/curricula/{curriculum_id}/nodes')
def list_nodes(curriculum_id:int,db:Session=Depends(get_db)):
    return catalog(db,curriculum_id)


@router.post('/curricula/{curriculum_id}/nodes')
def create_node(curriculum_id:int,payload:NodeIn,db:Session=Depends(get_db)):
    c=curriculum(db,curriculum_id)
    if c.archived:raise HTTPException(409,'Unarchive the syllabus before adding concepts')
    if db.query(SyllabusNode).filter_by(curriculum_id=c.id).count()>=15000:raise HTTPException(400,'A syllabus may contain at most 15,000 concepts')
    if not db.get(Subject,payload.subject_id):raise HTTPException(400,'Choose an existing subject')
    level='chapter'
    if payload.parent_id is not None:
        parent=next((n for n in catalog(db,c.id) if n['id']==payload.parent_id),None)
        if not parent or parent['subject_id']!=payload.subject_id:raise HTTPException(400,'The parent must belong to this syllabus and subject')
        if parent['effective_archived']:raise HTTPException(409,'Unarchive the parent before adding concepts')
        if parent['level']=='subtopic':raise HTTPException(400,'Subtopics cannot contain further levels')
        level='topic' if parent['level']=='chapter' else 'subtopic'
    name=clean_name(payload.name)
    row=SyllabusNode(curriculum_id=c.id,subject_id=payload.subject_id,parent_id=payload.parent_id,parent_key=payload.parent_id or 0,
                     level=level,name=name,name_key=norm(name),description=payload.description)
    db.add(row);commit(db)
    return next(n for n in catalog(db,c.id) if n['id']==row.id)


@router.put('/nodes/{node_id}')
def edit_node(node_id:int,payload:NodeEdit,db:Session=Depends(get_db)):
    row=db.get(SyllabusNode,node_id)
    if not row:raise HTTPException(404,'Concept not found')
    row.name=clean_name(payload.name);row.name_key=norm(row.name);row.description=payload.description;row.archived=payload.archived
    commit(db);return next(n for n in catalog(db,row.curriculum_id) if n['id']==row.id)


@router.get('/template.xlsx')
def import_template():
    return Response(workbook(['Subject','Chapter','Topic','Subtopic'],[]),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename=syllabus-template.xlsx'})


@router.get('/curricula/{curriculum_id}/export.xlsx')
def export_library(curriculum_id:int,db:Session=Depends(get_db)):
    nodes=catalog(db,curriculum_id);by_id={n['id']:n for n in nodes};rows=[]
    for n in nodes:
        chain=[by_id[x] for x in n['ancestors']]+[n]
        levels={x['level']:x['name'] for x in chain}
        rows.append([n['subject_name'],levels.get('chapter',''),levels.get('topic',''),levels.get('subtopic','')])
    return Response(workbook(['Subject','Chapter','Topic','Subtopic'],rows,nodes),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename=syllabus-library.xlsx'})


@router.post('/curricula/{curriculum_id}/import')
async def import_library(curriculum_id:int,preview:bool=True,file:UploadFile=File(...),db:Session=Depends(get_db)):
    c=curriculum(db,curriculum_id)
    if c.archived:raise HTTPException(409,'Unarchive the syllabus before importing')
    rows=read_table(file.filename or '',await file.read(),['subject','chapter','topic','subtopic'])
    subjects={}
    for s in db.query(Subject).all():subjects.setdefault(norm(s.name),[]).append(s)
    nodes=catalog(db,c.id);paths={norm(n['path']):n for n in nodes}
    plan={};errors=[]
    for line,data in rows:
        try:
            matches=subjects.get(norm(data['subject']),[])
            if len(matches)!=1:raise HTTPException(400,'Subject must match one existing subject; create missing subjects on the Subjects page')
            subject=matches[0]
            if not data['chapter'] or data['subtopic'] and not data['topic']:raise HTTPException(400,'Include Chapter, and include Topic before Subtopic')
            parts=[subject.name]
            for level in ('chapter','topic','subtopic'):
                if not data[level]:break
                parts.append(clean_name(data[level]));key=norm(' > '.join(parts))
                existing=paths.get(key)
                if existing and existing['effective_archived']:raise HTTPException(400,'This path is archived; unarchive it before importing')
                if not existing:plan[key]=(subject.id,level,parts.copy())
        except HTTPException as exc:errors.append({'row':line,'message':exc.detail})
    if len(nodes)+len(plan)>15000:errors.append({'row':0,'message':'A syllabus may contain at most 15,000 concepts'})
    result={'rows':len(rows),'new_concepts':len(plan),'errors':errors,'valid':not errors,'imported':False}
    if preview or errors:return result
    created={norm(n['path']):n['id'] for n in nodes}
    for key,(subject_id,level,parts) in sorted(plan.items(),key=lambda item:len(item[1][2])):
        parent_id=created[norm(' > '.join(parts[:-1]))] if level!='chapter' else None
        node=SyllabusNode(curriculum_id=c.id,subject_id=subject_id,parent_id=parent_id,parent_key=parent_id or 0,level=level,name=parts[-1],name_key=norm(parts[-1]))
        db.add(node)
        try:db.flush()
        except IntegrityError:db.rollback();raise HTTPException(409,'The library changed during import. Preview the file again.')
        created[key]=node.id
    commit(db);return {**result,'imported':True}
