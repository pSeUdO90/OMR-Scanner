import json
from typing import Literal
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt, ValidationError
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import Exam, AppUser
from ..security import get_current_user
from ..permissions import require_resource_permission
from ..academic import lock_for_change
from ..syllabus_models import Curriculum, SyllabusNode, ExamSyllabus, QuestionMapping, QuestionConcept, MappingAudit
from ..syllabus_service import catalog, curriculum, mapping_dict, mapping_rows, norm, question_mapping, read_table, workbook

router=APIRouter(prefix='/api/exams',tags=['question-mapping'],dependencies=[Depends(require_resource_permission)])


class Entry(BaseModel):
    model_config=ConfigDict(extra='forbid')
    question_no:StrictInt=Field(gt=0)
    concept_ids:list[StrictInt]=Field(default_factory=list,max_length=12)
    primary_concept_id:StrictInt|None=None
    difficulty:Literal['unspecified','easy','medium','hard']='unspecified'
    skill:Literal['unspecified','recall','application','analytical']='unspecified'
    note:str=Field(default='',max_length=1000)


class MappingRevision(BaseModel):
    model_config=ConfigDict(extra='forbid')
    curriculum_id:StrictInt=Field(gt=0)
    expected_revision:StrictInt=Field(ge=0)


class MappingUpdate(MappingRevision):
    questions:list[Entry]=Field(default_factory=list)


class Batch(MappingUpdate):
    questions:list[Entry]=Field(default_factory=list,max_length=300)


class WholeChapter(MappingRevision):
    chapter_id:StrictInt=Field(gt=0)


class CopyIn(BaseModel):
    source_exam_id:StrictInt=Field(gt=0)
    expected_revision:StrictInt=Field(ge=0)


def validate_batch(db,exam_id,payload,allow_archived=False):
    exam=db.get(Exam,exam_id)
    if not exam:raise HTTPException(404,'Exam not found')
    c=curriculum(db,payload.curriculum_id)
    assignment=db.get(ExamSyllabus,exam_id)
    old=mapping_rows(db,exam_id)
    if assignment and assignment.revision!=payload.expected_revision or not assignment and payload.expected_revision!=0:
        raise HTTPException(409,'Question mapping changed in another window. Reload before saving.')
    if assignment and assignment.curriculum_id!=c.id and any(r.concepts for r in old) and not allow_archived:
        raise HTTPException(409,'Clear existing concept tags before changing the syllabus version. Existing scores are unaffected.')
    nodes={n['id']:n for n in catalog(db,c.id)}
    existing={row.question_no:set(link.node_id for link in row.concepts) for row in old}
    seen=set()
    for entry in payload.questions:
        q=entry.question_no;ids=entry.concept_ids
        if q in seen or q>exam.layout.total_questions:raise HTTPException(400,'Question numbers must be unique and within this exam')
        seen.add(q)
        if len(set(ids))!=len(ids):raise HTTPException(400,f'Q{q}: a concept is tagged more than once')
        if entry.primary_concept_id is not None and entry.primary_concept_id not in ids:raise HTTPException(400,f'Q{q}: the primary concept must be among the selected concepts')
        if len(ids)==1 and entry.primary_concept_id is None:entry.primary_concept_id=ids[0]
        for node_id in ids:
            node=nodes.get(node_id)
            if not node:raise HTTPException(400,f'Q{q}: every concept must belong to the selected syllabus version')
            if node['effective_archived'] and not allow_archived and node_id not in existing.get(q,set()):
                raise HTTPException(409,f'Q{q}: unarchive this syllabus/concept before assigning it')
            if set(node['ancestors'])&set(ids):raise HTTPException(400,f'Q{q}: choose the most specific concept on each branch, rather than both a topic and its parent')
    if c.archived and not assignment and not allow_archived:raise HTTPException(409,'Choose an active syllabus for new mappings')
    return old,assignment


def save_batch(db,exam_id,payload,user_id,allow_archived=False,*,source='',commit=True):
    lock_for_change(db)
    old,assignment=validate_batch(db,exam_id,payload,allow_archived)
    before={'curriculum_id':assignment.curriculum_id if assignment else None,'questions':[mapping_dict(r) for r in old]}
    if assignment:
        result=db.execute(update(ExamSyllabus).where(ExamSyllabus.exam_id==exam_id,ExamSyllabus.revision==payload.expected_revision)
                          .values(curriculum_id=payload.curriculum_id,revision=payload.expected_revision+1))
        if result.rowcount!=1:db.rollback();raise HTTPException(409,'Mapping changed; reload before saving')
    else:
        assignment=ExamSyllabus(exam_id=exam_id,curriculum_id=payload.curriculum_id,revision=1)
        db.add(assignment)
        try:db.flush()
        except IntegrityError:db.rollback();raise HTTPException(409,'Mapping changed; reload before saving')
    rows={r.question_no:r for r in old}
    for entry in payload.questions:
        row=rows.get(entry.question_no)
        if row is None:
            row=QuestionMapping(exam_id=exam_id,question_no=entry.question_no);db.add(row);rows[entry.question_no]=row
        row.primary_concept_id=entry.primary_concept_id;row.difficulty=entry.difficulty;row.skill=entry.skill;row.note=entry.note.strip()
        current={link.node_id:link for link in row.concepts}
        row.concepts=[current.get(node_id) or QuestionConcept(node_id=node_id) for node_id in sorted(entry.concept_ids)]
    db.flush()
    after={'curriculum_id':payload.curriculum_id,'questions':[mapping_dict(r) for _,r in sorted(rows.items())]}
    db.add(MappingAudit(exam_id=exam_id,revision=payload.expected_revision+1,user_id=user_id,source=source,
                        before_json=json.dumps(before),after_json=json.dumps(after)))
    if commit:
        db.commit()
        return question_mapping(db,exam_id)


@router.get('/{exam_id}/question-mapping')
def get_mapping(exam_id:int,db:Session=Depends(get_db)):
    return question_mapping(db,exam_id)


@router.get('/mapping/readiness')
def mapping_readiness(db:Session=Depends(get_db)):
    rows=[]
    for exam in db.query(Exam).order_by(Exam.exam_date.desc(),Exam.id.desc()).all():
        doc=question_mapping(db,exam.id)
        rows.append({'exam_id':exam.id,'name':exam.name,'exam_date':str(exam.exam_date),'exam_type':exam.exam_type,'status':exam.status,
            **{k:doc[k] for k in ['curriculum_id','total_questions','eligible_questions','mapped_eligible','mapped','linked','subjects']}})
    return rows


@router.put('/{exam_id}/question-mapping')
def put_mapping(exam_id:int,payload:Batch,db:Session=Depends(get_db),user:AppUser=Depends(get_current_user)):
    return save_batch(db,exam_id,payload,user.id)


@router.post('/{exam_id}/question-mapping/whole-chapter')
def assign_whole_chapter(
    exam_id: int, payload: WholeChapter, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user),
):
    # Build the replacement under the same writer lock used to save its audit revision.
    lock_for_change(db)
    exam = db.get(Exam, exam_id)
    if not exam:
        raise HTTPException(404, 'Exam not found')
    syllabus = curriculum(db, payload.curriculum_id)
    chapter = db.get(SyllabusNode, payload.chapter_id)
    if not chapter or chapter.curriculum_id != syllabus.id or chapter.level != 'chapter' or chapter.parent_id is not None:
        raise HTTPException(400, 'Choose a chapter from the selected syllabus version')
    if chapter.archived or syllabus.archived:
        raise HTTPException(409, 'Choose an active chapter and syllabus version')

    previous = {row.question_no: row for row in mapping_rows(db, exam_id)}
    entries = []
    for question_no in range(1, exam.layout.total_questions + 1):
        row = previous.get(question_no)
        metadata = {'difficulty': row.difficulty, 'skill': row.skill, 'note': row.note} if row else {}
        entries.append(Entry(question_no=question_no, concept_ids=[chapter.id], **metadata))
    update = MappingUpdate(curriculum_id=syllabus.id, expected_revision=payload.expected_revision, questions=entries)
    return save_batch(db, exam_id, update, user.id, source='whole_chapter')


@router.post('/{exam_id}/question-mapping/copy')
def copy_mapping(exam_id:int,payload:CopyIn,db:Session=Depends(get_db),user:AppUser=Depends(get_current_user)):
    if payload.source_exam_id==exam_id:raise HTTPException(400,'Choose a different source exam')
    source=question_mapping(db,payload.source_exam_id)
    if not source['curriculum_id']:raise HTTPException(400,'The source exam has no syllabus mapping')
    questions=[q for q in source['questions'] if q['concept_ids'] or q['difficulty']!='unspecified' or q['skill']!='unspecified' or q['note']]
    if not questions:raise HTTPException(400,'The source exam has no question metadata to copy')
    return save_batch(db,exam_id,MappingUpdate(curriculum_id=source['curriculum_id'],expected_revision=payload.expected_revision,questions=questions),user.id)


@router.get('/{exam_id}/question-mapping/history')
def history(exam_id:int,db:Session=Depends(get_db)):
    question_mapping(db,exam_id)
    return [{'revision':r.revision,'created_at':r.created_at.isoformat(),'user_id':r.user_id,'source':r.source}
            for r in db.query(MappingAudit).filter_by(exam_id=exam_id).order_by(MappingAudit.revision.desc()).limit(100).all()]


class RestoreIn(BaseModel):
    expected_revision:StrictInt=Field(ge=0)


@router.post('/{exam_id}/question-mapping/restore/{revision}')
def restore_mapping(exam_id:int,revision:int,payload:RestoreIn,db:Session=Depends(get_db),user:AppUser=Depends(get_current_user)):
    audit=db.query(MappingAudit).filter_by(exam_id=exam_id,revision=revision).one_or_none()
    if not audit:raise HTTPException(404,'Mapping revision not found')
    saved=json.loads(audit.after_json)
    target={r['question_no']:r for r in saved['questions']}
    for row in mapping_rows(db,exam_id):target.setdefault(row.question_no,{'question_no':row.question_no})
    return save_batch(db,exam_id,MappingUpdate(curriculum_id=saved['curriculum_id'],expected_revision=payload.expected_revision,questions=list(target.values())),user.id,allow_archived=True)


@router.get('/{exam_id}/question-mapping/template.xlsx')
def export_mapping(exam_id:int,curriculum_id:int|None=None,db:Session=Depends(get_db)):
    doc=question_mapping(db,exam_id);cid=doc['curriculum_id'] or curriculum_id
    nodes=catalog(db,cid) if cid else [];paths={n['id']:n['path'] for n in nodes}
    counts={}
    for node in nodes:counts[norm(node['path'])]=counts.get(norm(node['path']),0)+1
    paths={node_id:(path if counts[norm(path)]==1 else f'#{node_id}') for node_id,path in paths.items()}
    mapped={r['question_no']:r for r in doc['questions']}
    rows=[]
    for q in range(1,doc['total_questions']+1):
        entry=mapped.get(q,{})
        rows.append([q,' | '.join(paths.get(i,f'#{i}') for i in entry.get('concept_ids',[])),paths.get(entry.get('primary_concept_id'),''),entry.get('difficulty','unspecified'),entry.get('skill','unspecified'),entry.get('note','')])
    return Response(workbook(['Question','Concepts','Primary Concept','Difficulty','Skill','Note'],rows,nodes),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'attachment; filename=exam-{exam_id}-question-mapping.xlsx'})


@router.post('/{exam_id}/question-mapping/import')
async def import_mapping(exam_id:int,curriculum_id:int,expected_revision:int,preview:bool=True,file:UploadFile=File(...),db:Session=Depends(get_db),user:AppUser=Depends(get_current_user)):
    rows=read_table(file.filename or '',await file.read(),['question','concepts'],max_rows=300)
    nodes=catalog(db,curriculum_id)
    paths={};ids={n['id'] for n in nodes};errors=[];entries=[]
    for node in nodes:paths.setdefault(norm(node['path']),[]).append(node['id'])
    def resolve(text):
        if text.startswith('#') and text[1:].isdigit() and int(text[1:]) in ids:return int(text[1:])
        matches=paths.get(norm(text),[])
        if not matches:raise ValueError('Concept path not found: '+text)
        if len(matches)>1:raise ValueError('Ambiguous concept path; use the reference from the Concept catalogue: '+text)
        return matches[0]
    for line,data in rows:
        try:
            concepts=[resolve(part.strip()) for part in data['concepts'].split('|') if part.strip()]
            primary=resolve(data['primary concept']) if data.get('primary concept','').strip() else None
            entries.append(Entry(question_no=int(data['question']),concept_ids=concepts,primary_concept_id=primary,
                                 difficulty=norm(data.get('difficulty')) or 'unspecified',skill=norm(data.get('skill')) or 'unspecified',note=data.get('note','')))
        except (ValueError,ValidationError) as exc:errors.append({'row':line,'message':str(exc)})
    payload=Batch(curriculum_id=curriculum_id,expected_revision=expected_revision,questions=entries)
    if not errors:
        try:validate_batch(db,exam_id,payload)
        except HTTPException as exc:
            if exc.status_code==409:raise
            errors.append({'row':0,'message':exc.detail})
    result={'rows':len(rows),'mapped':sum(bool(e.concept_ids) for e in entries),'linked':sum(len(e.concept_ids)>1 for e in entries),'errors':errors,'valid':not errors,'imported':False}
    if preview or errors:return result
    saved=save_batch(db,exam_id,payload,user.id)
    return {**result,'imported':True,'mapping':saved}
