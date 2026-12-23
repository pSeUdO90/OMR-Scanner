from fastapi import HTTPException
from collections import defaultdict
from sqlalchemy.orm import joinedload, object_session
from .teacher_models import Teacher
from .syllabus_models import QuestionMapping

def assigned_teachers(exam):
    db=object_session(exam)
    ids=exam.teacher_ids or []
    return db.query(Teacher).options(joinedload(Teacher.subject)).filter(Teacher.id.in_(ids)).order_by(Teacher.name).all() if ids else []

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
    tagged={number for (number,) in db.query(QuestionMapping.question_no).filter(QuestionMapping.exam_id==exam.id,QuestionMapping.concepts.any())}
    if online:
        cid=exam.syllabus_assignment.curriculum_id if exam.syllabus_assignment else None
        tagged.update(online.get(f'{exam.id}:{cid}',[]))
    return _tagging_rows(exam, tagged, assigned_teachers(exam))


def tagging_status_many(db, exams):
    """Read tag numbers and teachers in batches, without loading concept rows."""
    tagged = defaultdict(set)
    exam_ids = [exam.id for exam in exams]
    teacher_ids = sorted({tid for exam in exams for tid in (exam.teacher_ids or [])})
    teachers = {}
    for start in range(0, len(exam_ids), 400):
        for exam_id, number in db.query(QuestionMapping.exam_id, QuestionMapping.question_no).filter(
            QuestionMapping.exam_id.in_(exam_ids[start:start + 400]),
            QuestionMapping.concepts.any(),
        ):
            tagged[exam_id].add(number)
    for start in range(0, len(teacher_ids), 400):
        for teacher in db.query(Teacher).options(joinedload(Teacher.subject)).filter(
            Teacher.id.in_(teacher_ids[start:start + 400])
        ):
            teachers[teacher.id] = teacher
    return {exam.id: _tagging_rows(
        exam, tagged[exam.id],
        sorted((teachers[tid] for tid in (exam.teacher_ids or []) if tid in teachers), key=lambda row: row.name),
    ) for exam in exams}


def _tagging_rows(exam, tagged, teachers):
    rows=[]
    for teacher in teachers:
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
