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
from ..syllabus_service import catalog, clean_name, curriculum, norm, read_table, workbook, chapter_key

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
    class_name:str|None=Field(default=None,max_length=40)
    unit:str|None=Field(default=None,max_length=80)
    branch:str|None=Field(default=None,max_length=160)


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


def commit(db, conflict='That syllabus or concept already exists. Refresh and use the existing entry.'):
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,conflict)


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
    name=clean_name(payload.name)
    context={field:clean_name(value) if value.strip() else ''
             for field in ('class_name','branch','unit') if (value:=getattr(payload,field)) is not None}
    if context and row.level!='chapter':
        raise HTTPException(400,'Edit Class, Unit and Branch on the chapter. Topics and subtopics inherit them.')
    # Update the same chapter row and its import key. Descendants inherit context
    # from that row, so their IDs, parents and all existing mappings stay intact.
    for field,value in context.items():setattr(row,field,value)
    row.name=name;row.description=payload.description;row.archived=payload.archived
    if row.level=='chapter':
        row.name_key=chapter_key(name,row.class_name,row.branch,row.unit)
        commit(db,'A chapter with this name already exists in this subject, class, unit and branch.')
    else:
        row.name_key=norm(name)
        commit(db)
    return next(n for n in catalog(db,row.curriculum_id) if n['id']==row.id)


@router.get('/template.xlsx')
def import_template():
    rows=[['Physics','12','A','Mechanics','Laws of Motion','Newton’s Laws','Inertia',10,3],['Physics','12','A','Mechanics','Laws of Motion','Newton’s Laws','Momentum',10,7]]
    return Response(workbook(['Subject','Class','Branch','Unit','Chapter','Topic','Sub-Topic','Chapter Periods','Topic Periods'],rows,sheet_name='Combined'),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename=syllabus-period-allocation-template.xlsx'})


@router.get('/curricula/{curriculum_id}/export.xlsx')
def export_library(curriculum_id:int,db:Session=Depends(get_db)):
    nodes=catalog(db,curriculum_id);by_id={n['id']:n for n in nodes};rows=[]
    parent_ids={n['parent_id'] for n in nodes if n['parent_id']}
    for n in nodes:
        chain=[by_id[x] for x in n['ancestors']]+[n]
        levels={x['level']:x['name'] for x in chain}
        if n['id'] in parent_ids:continue
        rows.append([n['subject_name'],n['class_name'],n['branch'],n['unit'],levels.get('chapter',''),levels.get('topic',''),levels.get('subtopic',''),'',''])
    return Response(workbook(['Subject','Class','Branch','Unit','Chapter','Topic','Sub-Topic','Chapter Periods','Topic Periods'],rows,nodes,sheet_name='Combined'),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename=syllabus-library.xlsx'})


def library_import_key(subject_id, class_name, branch, unit):
    # Keep metadata slots and concept names separate from their display path.
    return subject_id, norm(class_name), norm(branch), norm(unit)


@router.post('/curricula/{curriculum_id}/import')
async def import_library(curriculum_id:int,preview:bool=True,file:UploadFile=File(...),db:Session=Depends(get_db)):
    c=curriculum(db,curriculum_id)
    if c.archived:raise HTTPException(409,'Unarchive the syllabus before importing')
    rows=read_table(file.filename or '',await file.read(),['subject','chapter','topic','subtopic'],sheet_name='Combined',aliases={'sub-topic':'subtopic','sub topic':'subtopic','nmc unit':'unit'})
    subjects={}
    for s in db.query(Subject).all():subjects.setdefault(norm(s.name),[]).append(s)
    nodes=catalog(db,c.id)
    by_id={n['id']:n for n in nodes}
    paths={}
    for n in nodes:
        key=library_import_key(n['subject_id'],n['class_name'],n['branch'],n['unit'])
        names=tuple(norm(by_id[parent_id]['name']) for parent_id in n['ancestors'])+(norm(n['name']),)
        paths[key+names]=n
    plan={};errors=[]
    for line,data in rows:
        try:
            matches=subjects.get(norm(data['subject']),[])
            if len(matches)!=1:raise HTTPException(400,'Subject must match one existing subject; create missing subjects on the Subjects page')
            subject=matches[0]
            if not data['chapter'] or data['subtopic'] and not data['topic']:raise HTTPException(400,'Include Chapter, and include Topic before Subtopic')
            meta={key:clean_name(data.get(key,'')) if data.get(key,'').strip() else '' for key in ['class','branch','unit']}
            if len(meta['class'])>40 or len(meta['branch'])>160 or len(meta['unit'])>80:raise HTTPException(400,'Class, Branch or Unit is too long')
            key=library_import_key(subject.id,meta['class'],meta['branch'],meta['unit'])
            for level in ('chapter','topic','subtopic'):
                if not data[level]:break
                name=clean_name(data[level])
                key+=(norm(name),)
                existing=paths.get(key)
                if existing and existing['effective_archived']:raise HTTPException(400,'This path is archived; unarchive it before importing')
                if not existing:plan[key]=(level,name,meta)
        except HTTPException as exc:errors.append({'row':line,'message':exc.detail})
    if len(nodes)+len(plan)>15000:errors.append({'row':0,'message':'A syllabus may contain at most 15,000 concepts'})
    result={'rows':len(rows),'new_concepts':len(plan),'errors':errors,'valid':not errors,'imported':False}
    if preview or errors:return result
    created={key:n['id'] for key,n in paths.items()}
    for key,(level,name,meta) in sorted(plan.items(),key=lambda item:len(item[0])):
        parent_id=created[key[:-1]] if level!='chapter' else None
        node=SyllabusNode(curriculum_id=c.id,subject_id=key[0],parent_id=parent_id,parent_key=parent_id or 0,
                          level=level,name=name,name_key=chapter_key(name,meta['class'],meta['branch'],meta['unit']) if level=='chapter' else key[-1],
                          class_name=meta['class'],branch=meta['branch'],unit=meta['unit'])
        db.add(node)
        try:db.flush()
        except IntegrityError:db.rollback();raise HTTPException(409,'The library changed during import. Preview the file again.')
        created[key]=node.id
    commit(db);return {**result,'imported':True}
