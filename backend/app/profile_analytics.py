"""Explainable observations from accepted answers, with no score predictions."""
from collections import defaultdict
from datetime import date
import json, math, statistics
from sqlalchemy import func,and_,or_
from .marking import JEE_ADV, question_award, rules_for
from .models import Student,ExamSheet,Subject,SheetQuestionResult
from .profile_models import StudentGoal,ConceptLearningState,QuestionReflection,CohortSnapshot
from .syllabus_models import PerformanceAttempt

def accuracy(rows):
    right=sum(q['outcome']=='R' for q in rows);valid=sum(q['outcome'] in ('R','W','P') for q in rows)
    return round(100*right/valid,2) if valid else None

def interval(right,valid):
    if not valid:return None
    z=1.96;p=right/valid;d=1+z*z/valid
    centre=(p+z*z/(2*valid))/d
    half=z*math.sqrt(p*(1-p)/valid+z*z/(4*valid*valid))/d
    return [round(max(0,centre-half)*100,1),round(min(1,centre+half)*100,1)]

def quantile(values,fraction):
    if not values:return None
    s=sorted(values);index=(len(s)-1)*fraction;lo=int(index);hi=min(lo+1,len(s)-1)
    return round(s[lo]+(s[hi]-s[lo])*(index-lo),2)

def benchmark(value,values):
    n=len(values)
    if not n:return {'size':0,'rank':None,'ties':0,'percentile':None,'median':None,'upper_quarter':None,'top_tenth':None,'gap_above_median':None}
    return {'size':n,'rank':1+sum(v>value for v in values),'ties':sum(v==value for v in values),
        'percentile':round(100*(sum(v<value for v in values)+.5*sum(v==value for v in values))/n,1) if n>=3 else None,
        'median':quantile(values,.5),'upper_quarter':quantile(values,.75),'top_tenth':quantile(values,.9),
        'gap_above_median':round(value-quantile(values,.5),2)}

def enrich(db,student_id,sheets,questions,history,topics,cohort='same_exam'):
    student=db.get(Student,student_id)
    goal=db.get(StudentGoal,student_id)
    goals={'target_percentage':goal.target_percentage if goal else None,'subject_targets':json.loads(goal.subject_targets_json) if goal else {}}
    reflections={(r.exam_id,r.question_no):r for r in db.query(QuestionReflection).filter_by(student_id=student_id).all()}
    for q in questions:
        review=reflections.get((q['exam_id'],q['question_no']))
        q['reflection']={'reason':review.reason,'confidence':review.confidence,'note':review.note} if review else {'reason':'not_reviewed','confidence':'not_recorded','note':''}
    from .report_evidence import evidence_label
    states={r.node_id:r for r in db.query(ConceptLearningState).filter_by(student_id=student_id).all()}
    direct_by_node=defaultdict(list);by_exam=defaultdict(list)
    for q in questions:
        by_exam[q['exam_id']].append(q)
        if not q['linked']:
            for node_id in q['all_concept_ids']:direct_by_node[node_id].append(q)
    suggestions=[]
    covered_ancestors={ancestor for t in topics if t['direct']['total'] for ancestor in t['ancestors']}
    for t in topics:
        state=states.get(t['id']);t['teaching_status']=state.teaching_status if state else 'not_recorded';t['importance']=state.importance if state else 1
        direct=direct_by_node[t['id']]
        valid=t['direct']['right']+t['direct']['wrong']+t['direct']['partial'];t['valid_accuracy']=accuracy(direct);t['accuracy_interval']=interval(t['direct']['right'],valid)
        t['evidence_confidence']=evidence_label(valid,t['direct_tests'])
        t['wrong_tests']=len({q['exam_id'] for q in direct if q['outcome']=='W'})
        days=(date.today()-date.fromisoformat(t['last_tested'])).days if t['last_tested'] else None
        t['retest_due']=bool(days is not None and days>=30 and t['teaching_status']!='not_taught')
        if t['teaching_status']=='not_taught':t['learning_status']='Not taught'
        elif not t['direct']['total'] and not t['linked']['total']:t['learning_status']='Not tested'
        elif not valid:t['learning_status']='No valid direct answers' if t['direct']['total'] else 'Linked evidence only'
        elif valid<10 or t['direct_tests']<3:t['learning_status']='Limited direct evidence'
        elif t['valid_accuracy']<60:t['learning_status']='Practice suggested'
        elif t['valid_accuracy']<80:t['learning_status']='Developing'
        else:t['learning_status']='High direct accuracy'
        if t['id'] not in covered_ancestors and not t['effective_archived'] and t['teaching_status']!='not_taught' and (t['wrong_tests']>=2 or t['retest_due']):
            reasons=[]
            if t['wrong_tests']>=2:reasons.append(f'Wrong direct answers across {t["wrong_tests"]} tests')
            if t['retest_due']:reasons.append('Not assessed for at least 30 days')
            suggestions.append({'node_id':t['id'],'path':t['path'],'priority':t['importance']*(2*t['direct']['wrong']+t['direct']['left']+int(t['retest_due'])),
                'reasons':reasons,'valid_accuracy':t['valid_accuracy']})
    # Historical enrolment is used where captured at evaluation. Older results are labelled explicitly.
    eids=[h['exam_id'] for h in history]
    candidates=db.query(ExamSheet).filter(ExamSheet.exam_id.in_(eids),ExamSheet.status=='evaluated',ExamSheet.student_id.is_not(None)).all() if eids else []
    approvals={(a.exam_id,a.student_id):a.sheet_id for a in db.query(PerformanceAttempt).filter(PerformanceAttempt.exam_id.in_(eids)).all()} if eids else {}
    students={s.id:s for s in db.query(Student).filter(Student.id.in_({s.student_id for s in candidates})).all()} if candidates else {}
    snapshots={s.sheet_id:s for s in db.query(CohortSnapshot).filter(CohortSnapshot.sheet_id.in_([s.id for s in candidates])).all()} if candidates else {}
    groups=defaultdict(list)
    for s in candidates:groups[(s.exam_id,s.student_id)].append(s)
    accepted=defaultdict(list)
    for key,options in groups.items():
        chosen=options[0] if len(options)==1 else next((s for s in options if s.id==approvals.get(key)),None)
        if chosen and chosen.max_score>0:accepted[key[0]].append(chosen)
    subject_names={s.id:s.name for s in db.query(Subject).all()}
    selected_sheets={s.exam_id:s for s in sheets};subject_benchmarks=[]
    # Aggregate peer answers in SQL instead of loading every peer's full answer history.
    peer_subject={}
    grace_filters=[and_(ExamSheet.exam_id==h['exam_id'],SheetQuestionResult.question_no.not_in(h['grace_questions'])) for h in history]
    if grace_filters:
        rows=db.query(SheetQuestionResult.sheet_id,SheetQuestionResult.subject_id,SheetQuestionResult.rwl,func.count(SheetQuestionResult.id)).join(ExamSheet,ExamSheet.id==SheetQuestionResult.sheet_id).filter(
            ExamSheet.status=='evaluated',ExamSheet.student_id.is_not(None),SheetQuestionResult.rwl.in_(['R','W','P']),or_(*grace_filters)).group_by(SheetQuestionResult.sheet_id,SheetQuestionResult.subject_id,SheetQuestionResult.rwl).all()
        for sheet_id,subject_id,outcome,count in rows:peer_subject.setdefault((sheet_id,subject_id),{'R':0,'W':0,'P':0})[outcome]=count
    def membership(s):
        snap=snapshots.get(s.id)
        return snap if snap and snap.student_id==s.student_id else students.get(s.student_id)
    exam_rules={s.exam_id:rules_for(s.exam) for s in sheets}
    for h in history:
        own=selected_sheets[h['exam_id']];target=membership(own);peers=[];fallback=False
        for peer in accepted[h['exam_id']]:
            if not math.isclose(peer.max_score,own.max_score):continue
            member=membership(peer)
            fields={'same_exam':(),'class':('class_name','session'),'section':('class_name','section','session'),'session':('session',)}[cohort]
            if fields and (not member or not target or any(not getattr(target,k,'') or getattr(member,k,'')!=getattr(target,k,'') for k in fields)):continue
            peers.append(peer)
            fallback |= peer.id not in snapshots or snapshots[peer.id].student_id!=peer.student_id
        h['comparison']=benchmark(h['percentage'],[round(s.raw_score/s.max_score*100,2) for s in peers])
        h['comparison']['membership_basis']='Current enrolment for older results; frozen at evaluation for newer results' if fallback else 'Enrolment captured at evaluation'
        own_questions=by_exam[h['exam_id']]
        if exam_rules[h['exam_id']]:
            h['marking_scheme']=JEE_ADV
        h['valid_accuracy']=accuracy(own_questions)
        h['mapping_percentage']=round(100*sum(bool(q['concept_ids']) for q in own_questions)/len(own_questions),1) if own_questions else None
        h['target_score']=round(goals['target_percentage']*h['max_score']/100,2) if goals['target_percentage'] is not None else None
        h['gap_to_target']=round(h['target_score']-h['score'],2) if h['target_score'] is not None else None
        for subject_id in {q['subject_id'] for q in own_questions if q['subject_id']}:
            own_rows=[q for q in own_questions if q['subject_id']==subject_id];values=[]
            for peer in peers:
                counts=peer_subject.get((peer.id,subject_id),{});valid=sum(counts.values())
                if valid:values.append(round(100*counts.get('R',0)/valid,2))
            value=accuracy(own_rows)
            if value is not None:subject_benchmarks.append({'exam_id':h['exam_id'],'exam_name':h['exam_name'],'subject_id':subject_id,'subject_name':subject_names.get(subject_id,'Unknown'),
                'accuracy':value,**benchmark(value,values)})
    series=defaultdict(list)
    for h in history:
        rules=exam_rules[h['exam_id']]
        marking=(None,None,None,tuple(sorted(rules.items()))) if rules else (h['correct_marks'],h['wrong_marks'],h['unattempted_marks'],())
        series[(h['exam_type'],h['curriculum_id'],h.get('total_questions'),*marking)].append(h)
    trends=[]
    for key,rows in series.items():
        recent=rows[:3];previous=rows[3:6]
        def mean(xs):return round(statistics.mean(x['percentage'] for x in xs),2) if xs else None
        delta=round(mean(recent)-mean(previous),2) if len(recent)==3 and len(previous)==3 else None
        trends.append({'exam_type':key[0],'curriculum_id':key[1],'total_questions':key[2],'correct_marks':key[3],'wrong_marks':key[4],
            **({'marking_scheme':JEE_ADV} if key[6] else {}),
            'tests':len(rows),'recent_count':len(recent),'previous_count':len(previous),'recent_percentage':mean(recent),'previous_percentage':mean(previous),'change_points':delta,
            'range':[min(h['percentage'] for h in rows[:6]),max(h['percentage'] for h in rows[:6])],
            'history':list(reversed(rows[:12]))})
    linked=defaultdict(lambda:{'right':0,'wrong':0,'partial':0,'total':0})
    for q in questions:
        if q['linked']:
            row=linked[tuple(sorted(q['concept_ids']))];row['total']+=1;row['right']+=int(q['outcome']=='R');row['wrong']+=int(q['outcome']=='W');row['partial']+=int(q['outcome']=='P')
    name_by_id={t['id']:t['path'] for t in topics}
    recovery=[]
    for s in sheets:
        qs=by_exam[s.exam_id]
        rules=exam_rules[s.exam_id]
        if rules:
            gains={'wrong':[],'blank':[],'partial':[]}
            groups={'W':'wrong','L':'blank','P':'partial'}
            for q in qs:
                group=groups.get(q['outcome'])
                if group:
                    rule=rules[q['question_no']]
                    _,award=question_award(rule,q['marked'] or '',q['correct'] or '')
                    gains[group].append(rule.correct_marks-award)
            recovery.append({'exam_id':s.exam_id,'exam_name':s.exam.name,
                             **{group:len(values) for group,values in gains.items()},
                             'gain_by_response':{group:sorted(values) for group,values in gains.items()}})
            continue
        wrong=sum(q['outcome']=='W' for q in qs);blank=sum(q['outcome']=='L' for q in qs)
        recovery.append({'exam_id':s.exam_id,'exam_name':s.exam.name,'wrong':wrong,'blank':blank,
            'wrong_to_correct_gain':round(s.exam.correct_marks-s.exam.wrong_marks,2),
            'blank_to_correct_gain':round(s.exam.correct_marks-s.exam.unattempted_marks,2)})
    total=len(questions);mapped=sum(bool(q['concept_ids']) for q in questions)
    return {'identity':{key:getattr(student,key) for key in ['name','roll_no','class_name','section','session']},'goals':goals,'trends':trends,'cohort':cohort,'subject_benchmarks':subject_benchmarks,
        'subject_catalog':[{'id':s.id,'name':s.name,'code':s.code} for s in db.query(Subject).all() if s.id in ({q['subject_id'] for q in questions}|{t['subject_id'] for t in topics})],
        'valid_accuracy':accuracy(questions),'mapping_percentage':round(100*mapped/total,1) if total else None,
        'unmapped_questions':total-mapped,'reviewed_questions':sum(q['reflection']['reason']!='not_reviewed' for q in questions),
        'revision_priorities':sorted(suggestions,key=lambda r:(-r['priority'],r['path']))[:5],
        'linked_combinations':[{'concept_ids':list(ids),'paths':[name_by_id.get(i,str(i)) for i in ids],**v} for ids,v in linked.items()],
        'marks_recovery':recovery,'teaching_recorded':len(states),'tested_concepts':sum(t['direct']['total']+t['linked']['total']>0 for t in topics),
        'explanation':'Comparable trend groups share test type, syllabus version, question count and marking rules. Scores are observations, not equated ability estimates.'}
