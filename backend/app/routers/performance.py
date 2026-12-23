"""Longitudinal evidence from accepted results; never modifies examination marks."""
from collections import defaultdict
from datetime import date, datetime
import json
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy.orm import Session, joinedload, selectinload
from ..database import get_db
from ..marking import JEE_ADV
from ..models import AppUser, Exam, ExamSheet, Student, Subject
from ..permissions import require_resource_permission
from ..security import get_current_user
from ..syllabus_models import Curriculum, SyllabusNode, ExamSyllabus, QuestionMapping, StudyAction, PerformanceAttempt
from ..syllabus_service import catalog, workbook
from ..scoring import grace_questions
from ..profile_models import StudentGoal, ConceptLearningState, QuestionReflection
from ..profile_analytics import enrich

router=APIRouter(prefix='/api/students',tags=['student-performance'],dependencies=[Depends(require_resource_permission)])


def empty_bucket():return {'right':0,'wrong':0,'left':0,'invalid':0,'partial':0}


def increment(bucket,outcome):
    key={'R':'right','W':'wrong','L':'left','I':'invalid','P':'partial'}.get(outcome)
    if key:bucket[key]+=1


def bucket(values):
    total=sum(values.values());attempted=values['right']+values['wrong']+values['invalid']+values['partial']
    return {**values,'total':total,'attempted':attempted,'accuracy':round(values['right']/attempted*100,2) if attempted else None,
            'attempt_rate':round(attempted/total*100,2) if total else None}


def collect(db,student_id,curriculum_id=None,exam_type=None,from_date=None,to_date=None):
    if not db.get(Student,student_id):raise HTTPException(404,'Student not found')
    if from_date and to_date and from_date>to_date:raise HTTPException(400,'Start date must be on or before end date')
    query=db.query(ExamSheet).join(Exam).options(joinedload(ExamSheet.exam).joinedload(Exam.layout),selectinload(ExamSheet.question_results)).filter(ExamSheet.student_id==student_id)
    if curriculum_id:query=query.join(ExamSyllabus,ExamSyllabus.exam_id==Exam.id).filter(ExamSyllabus.curriculum_id==curriculum_id)
    if exam_type:query=query.filter(Exam.exam_type==exam_type)
    if from_date:query=query.filter(Exam.exam_date>=from_date)
    if to_date:query=query.filter(Exam.exam_date<=to_date)
    sheets=query.all()
    assignments={s.exam_id:s.exam.syllabus_assignment.curriculum_id for s in sheets if s.exam.syllabus_assignment}
    approved={a.exam_id:a.sheet_id for a in db.query(PerformanceAttempt).filter_by(student_id=student_id).all()}
    grouped=defaultdict(list);pending=[]
    for s in sheets:
        exam=s.exam
        if not exam:continue
        if s.status=='evaluated' and exam.status in ('evaluated','published'):grouped[exam.id].append(s)
        else:pending.append({'exam_id':exam.id,'exam_name':exam.name,'sheet_id':s.id,'status':s.status,'reason':s.error_message or 'Result is not finalised'})
    chosen=[];duplicates=[]
    for eid,options in grouped.items():
        selected=next((s for s in options if s.id==approved.get(eid)),None)
        if len(options)==1:chosen.append(options[0])
        else:
            if selected:chosen.append(selected)
            duplicates.append({'exam_id':eid,'exam_name':options[0].exam.name,'selected_sheet_id':selected.id if selected else None,
                               'sheets':[{'id':s.id,'filename':s.filename,'score':s.raw_score,'max_score':s.max_score} for s in options]})
    chosen.sort(key=lambda s:(s.exam.exam_date,s.exam_id),reverse=True)
    eids=[s.exam_id for s in chosen]
    mapping={(m.exam_id,m.question_no):m for m in db.query(QuestionMapping).options(selectinload(QuestionMapping.concepts)).filter(QuestionMapping.exam_id.in_(eids)).all()} if eids else {}
    cids={assignments[eid] for eid in eids if eid in assignments}
    if curriculum_id:cids.add(curriculum_id)
    nodes=[n for cid in sorted(cids) for n in catalog(db,cid)];node_by_id={n['id']:n for n in nodes}
    subjects={s.id:s.name for s in db.query(Subject).all()}
    questions=[];history=[];excluded=0
    for sheet in chosen:
        exam=sheet.exam;grace=grace_questions(exam)
        counters=empty_bucket()
        for q in sheet.question_results:
            if q.question_no in grace:excluded+=1;continue
            if q.rwl not in ('R','W','L','I','P'):continue
            increment(counters,q.rwl)
            tag=mapping.get((exam.id,q.question_no));ids=[link.node_id for link in tag.concepts] if tag else []
            all_ids=set()
            for node_id in ids:
                node=node_by_id.get(node_id)
                if node:all_ids.update([node_id,*node['ancestors']])
            questions.append({'exam_id':exam.id,'exam_name':exam.name,'exam_date':str(exam.exam_date),'exam_type':exam.exam_type,
                              'question_no':q.question_no,'outcome':q.rwl,'marked':q.marked,'correct':q.correct,
                              'subject_id':q.subject_id,'subject_name':subjects.get(q.subject_id,'Unassigned'),
                              'concept_ids':ids,'all_concept_ids':sorted(all_ids),'linked':len(ids)>1,
                              'difficulty':tag.difficulty if tag else 'unspecified','skill':tag.skill if tag else 'unspecified'})
        history.append({'exam_id':exam.id,'exam_name':exam.name,'exam_date':str(exam.exam_date),'exam_type':exam.exam_type,
                        'score':sheet.raw_score,'max_score':sheet.max_score,'percentage':round(sheet.raw_score/sheet.max_score*100,2) if sheet.max_score else 0,
                        'learning':bucket(counters),'curriculum_id':assignments.get(exam.id),'total_questions':exam.layout.total_questions,
                        'correct_marks':exam.correct_marks,'wrong_marks':exam.wrong_marks,'unattempted_marks':exam.unattempted_marks,'grace_questions':sorted(grace)})
    return chosen,questions,history,nodes,duplicates,pending,excluded


def build_performance(db,student_id,curriculum_id=None,exam_type=None,from_date=None,to_date=None,cohort='same_exam'):
    sheets,questions,history,nodes,duplicates,pending,excluded=collect(db,student_id,curriculum_id,exam_type,from_date,to_date)
    overall=empty_bucket();subjects={};difficulties={};skills={}
    evidence={n['id']:{'direct':empty_bucket(),'linked':empty_bucket(),'direct_exams':set(),'linked_exams':set(),'last_tested':None} for n in nodes}
    for q in questions:
        increment(overall,q['outcome'])
        for storage,key in [(subjects,q['subject_name']),(difficulties,q['difficulty']),(skills,q['skill'])]:
            increment(storage.setdefault(key,empty_bucket()),q['outcome'])
        for node_id in q['all_concept_ids']:
            ev=evidence[node_id];kind='linked' if q['linked'] else 'direct'
            increment(ev[kind],q['outcome']);ev[kind+'_exams'].add(q['exam_id'])
            ev['last_tested']=max(ev['last_tested'] or '',q['exam_date'])
    topics=[]
    for n in nodes:
        ev=evidence[n['id']];direct=bucket(ev['direct']);linked=bucket(ev['linked'])
        if not direct['total'] and not linked['total']:status='Not assessed'
        elif not direct['total']:status='Linked evidence only'
        elif direct['total']<10 or len(ev['direct_exams'])<3:status='Limited direct evidence'
        elif not direct['attempted']:status='Not attempted'
        elif direct['accuracy']<60:status='Practice suggested'
        elif direct['accuracy']<80:status='Developing'
        else:status='High direct accuracy'
        topics.append({**n,'direct':direct,'linked':linked,'direct_tests':len(ev['direct_exams']),'linked_tests':len(ev['linked_exams']),
                       'last_tested':ev['last_tested'],'evidence':status})
    score=sum(s.raw_score for s in sheets);maximum=sum(s.max_score for s in sheets)
    # Compare within each actual exam, counting one approved result per peer.
    peer_sheets=db.query(ExamSheet).filter(ExamSheet.exam_id.in_([h['exam_id'] for h in history]),ExamSheet.status=='evaluated',ExamSheet.student_id.is_not(None)).all() if history else []
    peer_groups=defaultdict(list)
    for s in peer_sheets:peer_groups[(s.exam_id,s.student_id)].append(s)
    peer_approvals={(a.exam_id,a.student_id):a.sheet_id for a in db.query(PerformanceAttempt).filter(PerformanceAttempt.exam_id.in_([h['exam_id'] for h in history])).all()} if history else {}
    peer_scores=defaultdict(list)
    for key,options in peer_groups.items():
        selected=options[0] if len(options)==1 else next((s for s in options if s.id==peer_approvals.get(key)),None)
        if selected:peer_scores[key[0]].append((selected.raw_score,selected.max_score))
    for h in history:
        peers=peer_scores[h['exam_id']];h['cohort_size']=len(peers);h['rank']=1+sum(score>h['score'] for score,_ in peers)
        percentages=[s/m*100 for s,m in peers if m]
        h['cohort_average_percentage']=round(sum(percentages)/len(percentages),2) if percentages else None
    def pct(rows):
        total=sum(h['max_score'] for h in rows)
        return round(sum(h['score'] for h in rows)/total*100,2) if total else None
    actions=[];action_catalogues={}
    action_query=db.query(StudyAction,SyllabusNode).join(SyllabusNode,StudyAction.node_id==SyllabusNode.id).filter(StudyAction.student_id==student_id)
    if curriculum_id:action_query=action_query.filter(SyllabusNode.curriculum_id==curriculum_id)
    for action,node in action_query.order_by(StudyAction.created_at.desc()).all():
        if node.curriculum_id not in action_catalogues:
            action_catalogues[node.curriculum_id]={n['id']:n['path'] for n in catalog(db,node.curriculum_id)}
        path=action_catalogues[node.curriculum_id].get(node.id,f'Concept #{node.id}')
        retest=empty_bucket()
        for q in questions:
            if q['exam_id']==action.retest_exam_id and action.node_id in q['all_concept_ids']:increment(retest,q['outcome'])
        actions.append({'id':action.id,'node_id':action.node_id,'path':path,'title':action.title,'note':action.note,'due_date':str(action.due_date) if action.due_date else None,
                        'status':action.status,'retest_exam_id':action.retest_exam_id,'created_at':action.created_at.isoformat(),'retest':bucket(retest)})
    analytics=enrich(db,student_id,sheets,questions,history,topics,cohort)
    return {'analytics':analytics,'student_id':student_id,'tests':len(history),'overall':bucket(overall),'score':score,'max_score':maximum,'percentage':round(score/maximum*100,2) if maximum else None,
            'recent_three_percentage':pct(history[:3]),'previous_three_percentage':pct(history[3:6]),'history':history,
            'subjects':[{'name':name,**bucket(v)} for name,v in sorted(subjects.items())],
            'difficulties':[{'name':name,**bucket(v)} for name,v in sorted(difficulties.items())],
            'skills':[{'name':name,**bucket(v)} for name,v in sorted(skills.items())],
            'topics':topics,'mapped_questions':sum(bool(q['concept_ids']) for q in questions),'linked_questions':sum(q['linked'] for q in questions),
            'excluded_grace_questions':excluded,'duplicate_attempts':duplicates,'pending_sheets':pending,'actions':actions}


@router.get('/{student_id}/performance')
def performance(student_id:int,curriculum_id:int|None=None,exam_type:str|None=None,from_date:date|None=None,to_date:date|None=None,
                cohort:Literal['same_exam','class','section','session']='same_exam',include_report:bool=False,
                db:Session=Depends(get_db)):
    document=build_performance(db,student_id,curriculum_id,exam_type,from_date,to_date,cohort)
    if not include_report:
        return document
    from ..report_evidence import build_report
    context=dict(curriculum_id=curriculum_id,exam_type=exam_type,from_date=from_date,to_date=to_date,cohort=cohort)
    return {**document,'report':build_report(db,student_id,document,context)}


@router.get('/{student_id}/performance/questions')
def performance_questions(student_id:int,node_id:int|None=None,curriculum_id:int|None=None,exam_type:str|None=None,from_date:date|None=None,to_date:date|None=None,
                         evidence:Literal['all','direct','linked']='all',outcome:Literal['all','R','W','L','I','P']='all',exam_id:int|None=None,
                         page:int=1,subject_id:int|None=None,db:Session=Depends(get_db)):
    if page<1:raise HTTPException(400,'Page must be at least 1')
    if node_id and not db.get(SyllabusNode,node_id):raise HTTPException(404,'Concept not found')
    _,questions,*_=collect(db,student_id,curriculum_id,exam_type,from_date,to_date)
    reviews={(r.exam_id,r.question_no):r for r in db.query(QuestionReflection).filter_by(student_id=student_id).all()}
    for q in questions:
        r=reviews.get((q['exam_id'],q['question_no']))
        q['reflection']={'reason':r.reason,'confidence':r.confidence,'note':r.note} if r else {'reason':'not_reviewed','confidence':'not_recorded','note':''}
    rows=[q for q in questions if (not node_id or node_id in q['all_concept_ids']) and (evidence=='all' or q['linked']==(evidence=='linked')) and (outcome=='all' or q['outcome']==outcome) and (not exam_id or q['exam_id']==exam_id) and (not subject_id or q['subject_id']==subject_id)]
    return {'total':len(rows),'page':page,'questions':rows[(page-1)*50:page*50]}


class GoalIn(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    target_percentage:float|None=Field(default=None,ge=0,le=100)
    subject_targets:dict[str,float]=Field(default_factory=dict,max_length=100)


@router.put('/{student_id}/performance/goal')
def save_goal(student_id:int,payload:GoalIn,db:Session=Depends(get_db)):
    if not db.get(Student,student_id):raise HTTPException(404,'Student not found')
    for key,value in payload.subject_targets.items():
        if not key.isdigit() or not db.get(Subject,int(key)) or not 0<=value<=100:raise HTTPException(400,'Choose existing subjects and targets from 0 to 100')
    row=db.get(StudentGoal,student_id)
    if not row:row=StudentGoal(student_id=student_id);db.add(row)
    row.target_percentage=payload.target_percentage;row.subject_targets_json=json.dumps(payload.subject_targets);row.updated_at=datetime.now()
    db.commit();return payload.model_dump()


class LearningIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    teaching_status:Literal['not_recorded','not_taught','taught','revised']='not_recorded'
    importance:StrictInt=Field(default=1,ge=1,le=3)


@router.put('/{student_id}/performance/concepts/{node_id}')
def save_learning_state(student_id:int,node_id:int,payload:LearningIn,db:Session=Depends(get_db)):
    if not db.get(Student,student_id) or not db.get(SyllabusNode,node_id):raise HTTPException(404,'Student or concept not found')
    row=db.query(ConceptLearningState).filter_by(student_id=student_id,node_id=node_id).one_or_none()
    if not row:row=ConceptLearningState(student_id=student_id,node_id=node_id);db.add(row)
    row.teaching_status=payload.teaching_status;row.importance=payload.importance;row.updated_at=datetime.now();db.commit()
    return {'ok':True}


class ReflectionIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    reason:Literal['not_reviewed','concept','recall','calculation','misread','linked_concepts','uncertain_attempt','bubble_marking','reported_time_shortage','other']='not_reviewed'
    confidence:Literal['not_recorded','sure','unsure','guessed']='not_recorded'
    note:str=Field(default='',max_length=2000)


@router.put('/{student_id}/performance/questions/{exam_id}/{question_no}/reflection')
def save_reflection(student_id:int,exam_id:int,question_no:int,payload:ReflectionIn,db:Session=Depends(get_db)):
    _,questions,*_=collect(db,student_id)
    if not any(q['exam_id']==exam_id and q['question_no']==question_no for q in questions):
        raise HTTPException(400,'Choose a non-grace question from an accepted finalised result')
    row=db.query(QuestionReflection).filter_by(student_id=student_id,exam_id=exam_id,question_no=question_no).one_or_none()
    if not row:row=QuestionReflection(student_id=student_id,exam_id=exam_id,question_no=question_no);db.add(row)
    for key,value in payload.model_dump().items():setattr(row,key,value)
    row.updated_at=datetime.now();db.commit();return {'ok':True}


class AttemptIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    exam_id:StrictInt=Field(gt=0)
    sheet_id:StrictInt=Field(gt=0)


@router.put('/{student_id}/performance/attempt')
def select_attempt(student_id:int,payload:AttemptIn,db:Session=Depends(get_db)):
    sheet=db.get(ExamSheet,payload.sheet_id)
    if not sheet or sheet.student_id!=student_id or sheet.exam_id!=payload.exam_id or sheet.status!='evaluated' or sheet.exam.status not in ('evaluated','published'):
        raise HTTPException(400,'Choose an evaluated sheet belonging to this student and exam')
    row=db.query(PerformanceAttempt).filter_by(student_id=student_id,exam_id=payload.exam_id).one_or_none()
    if row:row.sheet_id=sheet.id
    else:db.add(PerformanceAttempt(student_id=student_id,exam_id=payload.exam_id,sheet_id=sheet.id))
    db.commit();return {'ok':True}


class ActionIn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    node_id:StrictInt=Field(gt=0)
    title:str=Field(min_length=1,max_length=200)
    note:str=Field(default='',max_length=2000)
    due_date:date|None=None
    status:Literal['planned','in_progress','completed','cancelled']='planned'
    retest_exam_id:StrictInt|None=None


def validate_action(db,student_id,payload,existing=None):
    if not db.get(Student,student_id):raise HTTPException(404,'Student not found')
    node=db.get(SyllabusNode,payload.node_id)
    if not node:raise HTTPException(400,'Choose an existing syllabus concept')
    item=next(n for n in catalog(db,node.curriculum_id) if n['id']==node.id)
    if item['effective_archived'] and (not existing or existing.node_id!=node.id):raise HTTPException(409,'Choose an active concept for new revision work')
    if not payload.title.strip():raise HTTPException(400,'Enter a revision task')
    if payload.retest_exam_id is not None:
        if not db.get(Exam,payload.retest_exam_id):raise HTTPException(400,'Retest exam not found')
        assignment=db.get(ExamSyllabus,payload.retest_exam_id)
        if assignment and assignment.curriculum_id!=node.curriculum_id:raise HTTPException(400,'The retest uses a different syllabus version')


@router.post('/{student_id}/study-actions')
def create_action(student_id:int,payload:ActionIn,db:Session=Depends(get_db),user:AppUser=Depends(get_current_user)):
    validate_action(db,student_id,payload)
    action=StudyAction(student_id=student_id,created_by=user.id,**{**payload.model_dump(),'title':payload.title.strip()})
    db.add(action);db.commit();return {'id':action.id}


@router.put('/{student_id}/study-actions/{action_id}')
def update_action(student_id:int,action_id:int,payload:ActionIn,db:Session=Depends(get_db)):
    action=db.get(StudyAction,action_id)
    if not action or action.student_id!=student_id:raise HTTPException(404,'Revision task not found')
    validate_action(db,student_id,payload,action)
    for key,value in payload.model_dump().items():setattr(action,key,value)
    action.title=action.title.strip();action.updated_at=datetime.now();db.commit();return {'id':action.id}


@router.get('/{student_id}/performance.xlsx')
def export_performance(student_id:int,curriculum_id:int|None=None,exam_type:str|None=None,from_date:date|None=None,to_date:date|None=None,
                       cohort:Literal['same_exam','class','section','session']='same_exam',db:Session=Depends(get_db)):
    doc=build_performance(db,student_id,curriculum_id,exam_type,from_date,to_date,cohort)
    advanced=any(h.get('marking_scheme')==JEE_ADV for h in doc['history'])
    rows=[]
    for t in doc['topics']:
        rows.append([t['path'],t['level'],t['direct']['total'],t['valid_accuracy'],t['direct']['attempt_rate'],t['direct_tests'],
                     t['linked']['total'],t['linked']['accuracy'],t['linked_tests'],t['last_tested'],t['evidence'],
                     *([t['direct']['partial'],t['linked']['partial']] if advanced else [])])
    data=workbook(['Concept','Level','Direct questions','Valid direct accuracy %','Direct attempt %','Direct tests','Shared linked questions','Linked fully-correct / attempted %','Linked tests','Last tested','Evidence',
                   *(['Direct partial','Linked partial'] if advanced else [])],rows)
    from io import BytesIO
    from openpyxl import load_workbook
    wb=load_workbook(BytesIO(data));wb.active.title='Concept evidence'
    def sheet(name,headers,rows):
        ws=wb.create_sheet(name);ws.append(headers)
        for row in rows:
            ws.append(row)
            for cell in ws[ws.max_row]:
                if isinstance(cell.value,str):cell.data_type='s'
        ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions
        for column in ws.columns:ws.column_dimensions[column[0].column_letter].width=25
    a=doc['analytics']
    sheet('Summary',['Metric','Value'],[[key.replace('_',' ').title(),value] for key,value in a['identity'].items()]+[['Finalised tests',doc['tests']],['Valid-answer accuracy %',a['valid_accuracy']],['Mapping coverage %',a['mapping_percentage']],
        ['Unmapped learning questions',a['unmapped_questions']],['Grace excluded from learning',doc['excluded_grace_questions']],['Overall target %',a['goals']['target_percentage']],['Peer group',cohort],
        *([['Partial responses',doc['overall']['partial']]] if advanced else [])])
    sheet('Exam history',['Exam','Date','Type','Score','Maximum','Score %','Valid accuracy %','Attempt %','Mapping %','Selected cohort size','Rank','Percentile','Median %','Gap above median','Membership basis',
                         *(['Partial'] if advanced else [])],
        [[h['exam_name'],h['exam_date'],h['exam_type'],h['score'],h['max_score'],h['percentage'],h['valid_accuracy'],h['learning']['attempt_rate'],h['mapping_percentage'],
          h['comparison']['size'],h['comparison']['rank'],h['comparison']['percentile'],h['comparison']['median'],h['comparison']['gap_above_median'],h['comparison']['membership_basis'],
          *([h['learning']['partial']] if advanced else [])] for h in doc['history']])
    sheet('Subject comparisons',['Exam','Subject','Valid accuracy %','Cohort size','Rank','Percentile','Median %'],[[r['exam_name'],r['subject_name'],r['accuracy'],r['size'],r['rank'],r['percentile'],r['median']] for r in a['subject_benchmarks']])
    sheet('Learning status',['Concept','Teaching','Learning status','Importance','Valid direct accuracy %','Direct tests','Wrong-test count','Retest due'],[[t['path'],t['teaching_status'],t['learning_status'],t['importance'],t['valid_accuracy'],t['direct_tests'],t['wrong_tests'],t['retest_due']] for t in doc['topics']])
    sheet('Revision plan',['Task','Concept','Status','Due','Note','Retest exam','Retest questions','Retest correct'],[[t['title'],t['path'],t['status'],t['due_date'],t['note'],t['retest_exam_id'],t['retest']['total'],t['retest']['right']] for t in doc['actions']])
    _,questions,*_=collect(db,student_id,curriculum_id,exam_type,from_date,to_date)
    reflections={(r.exam_id,r.question_no):r for r in db.query(QuestionReflection).filter_by(student_id=student_id).all()}
    sheet('Question review',['Exam','Question','Outcome','Linked','Reason','Reported confidence','Note'],[[q['exam_name'],q['question_no'],q['outcome'],q['linked'],r.reason,r.confidence,r.note] for q in questions if (r:=reflections.get((q['exam_id'],q['question_no'])))])
    from ..report_evidence import build_report
    report=build_report(db,student_id,doc,dict(curriculum_id=curriculum_id,exam_type=exam_type,from_date=from_date,to_date=to_date,cohort=cohort))
    review=report['review'];current=bool(review and review['current'])
    sheet('Historical tests',['Test ID','Test','Date','Type','Net marks','Maximum','Score %','Syllabus supplied','Comparison group','Evidence source'],
        [[h['external_id'],h['name'],h['exam_date'],h['exam_type'],h['score'],h['max_score'],h['percentage'],h['syllabus'],h['comparison_group'],'Imported totals; not question evidence'] for h in report['historical_tests']])
    sheet('Historical subjects',['Test ID','Test','Subject','Marks','Maximum','Subject score %','Syllabus supplied'],
        [[h['external_id'],h['name'],s['name'],s['score'],s['max_score'],round(100*s['score']/s['max_score'],2),s['syllabus']] for h in report['historical_tests'] for s in h['subjects']])
    sheet('SWOT observations',['Category','Observation','Supporting evidence','Evidence label','Included','Review status'],
        [[i['category'],review['items'].get(i['id'],{}).get('text',i['text']) if current else i['text'],i['evidence'],i['confidence'],
          review['items'].get(i['id'],{}).get('include',True) if current else True,'Reviewed' if current else 'Awaiting review / evidence changed'] for i in report['items']])
    sheet('Report review',['Metric','Value'],[['Review status','Reviewed' if current else 'Awaiting review / evidence changed'],
        ['Reviewed by',review['reviewed_by'] if review else ''],['Review date',review['reviewed_at'] if review else ''],
        ['Teacher note (previous review if stale)',review['teacher_summary'] if review else ''],
        ['New tests since last review',(report['since_review'] or {}).get('new_tests')],
        ['Newly completed revision tasks',(report['since_review'] or {}).get('completed_tasks')],
        ['Interpretation',report['explanation']]])
    buf=BytesIO();wb.save(buf);wb.close()
    return Response(buf.getvalue(),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'attachment; filename=student-{student_id}-profile.xlsx'})
