from fastapi import HTTPException
from sqlalchemy.orm import object_session
from .teacher_models import Teacher
from .syllabus_models import QuestionMapping

def assigned_teachers(exam):
    db=object_session(exam)
    ids=exam.teacher_ids or []
    return db.query(Teacher).filter(Teacher.id.in_(ids)).order_by(Teacher.name).all() if ids else []

def set_teachers(db,exam,ids):
    if ids is None:return
    if len(ids)!=len(set(ids)):raise HTTPException(400,'Choose each teacher only once.')
    rows=db.query(Teacher).filter(Teacher.id.in_(ids)).all() if ids else []
    if len(rows)!=len(ids):raise HTTPException(400,'Choose existing teachers.')
    db.flush();db.expire(exam,["subject_maps"])
    subjects={m.subject_id for m in exam.subject_maps}
    for row in rows:
        if not row.is_active or not row.login_user or not row.login_user.is_active or row.login_user.role!='teacher':raise HTTPException(400,'Allotted teachers must have an active teacher login.')
        if row.subject_id not in subjects:raise HTTPException(400,f'{row.name} does not teach a subject included in this exam.')
    exam.teacher_ids=sorted(ids)

def tagging_status(exam,online=None):
    db=object_session(exam)
    tagged={r.question_no for r in db.query(QuestionMapping).filter_by(exam_id=exam.id) if r.concepts}
    if online:
        cid=exam.syllabus_assignment.curriculum_id if exam.syllabus_assignment else None
        tagged.update(online.get(f'{exam.id}:{cid}',[]))
    rows=[]
    for teacher in assigned_teachers(exam):
        questions={q for m in exam.subject_maps if m.subject_id==teacher.subject_id for q in range(m.start_q,m.end_q+1)}
        mapped=len(questions&tagged)
        rows.append({'teacher_id':teacher.id,'teacher_name':teacher.name,'subject':teacher.subject.name if teacher.subject else '',
                     'total':len(questions),'tagged':mapped,
                     'status':'complete' if questions and mapped==len(questions) else 'incomplete'})
    if rows:
        return rows
    # No teachers allotted yet — still show subject-range progress on exam cards.
    for mapping in exam.subject_maps:
        questions=set(range(mapping.start_q,mapping.end_q+1))
        mapped=len(questions&tagged)
        rows.append({
            'teacher_id':-(mapping.subject_id or 0),
            'teacher_name':'Unassigned',
            'subject':mapping.subject.name if mapping.subject else '',
            'total':len(questions),'tagged':mapped,
            'status':'complete' if questions and mapped==len(questions) else 'incomplete',
        })
    return rows
