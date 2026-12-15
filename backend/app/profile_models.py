"""Optional learning records; none of these tables change exam marks or accounts."""
from datetime import datetime
from sqlalchemy import ForeignKey, String, Text, Float, DateTime, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship, backref
from .database import Base

class StudentGoal(Base):
    __tablename__='student_profile_goals'
    student_id:Mapped[int]=mapped_column(ForeignKey('students.id'),primary_key=True)
    target_percentage:Mapped[float|None]=mapped_column(Float,nullable=True)
    subject_targets_json:Mapped[str]=mapped_column(Text,default='{}')
    updated_at:Mapped[datetime]=mapped_column(DateTime,default=datetime.now)
    student=relationship('Student',backref=backref('profile_goal',uselist=False,cascade='all, delete-orphan'))

class ConceptLearningState(Base):
    __tablename__='student_concept_states'
    __table_args__=(UniqueConstraint('student_id','node_id'),)
    id:Mapped[int]=mapped_column(primary_key=True)
    student_id:Mapped[int]=mapped_column(ForeignKey('students.id'),index=True)
    node_id:Mapped[int]=mapped_column(ForeignKey('syllabus_nodes.id'),index=True)
    teaching_status:Mapped[str]=mapped_column(String(20),default='not_recorded')
    importance:Mapped[int]=mapped_column(default=1)
    updated_at:Mapped[datetime]=mapped_column(DateTime,default=datetime.now)
    student=relationship('Student',backref=backref('concept_learning_states',cascade='all, delete-orphan'))

class QuestionReflection(Base):
    __tablename__='student_question_reflections'
    __table_args__=(UniqueConstraint('student_id','exam_id','question_no'),)
    id:Mapped[int]=mapped_column(primary_key=True)
    student_id:Mapped[int]=mapped_column(ForeignKey('students.id'),index=True)
    exam_id:Mapped[int]=mapped_column(ForeignKey('exams.id'),index=True)
    question_no:Mapped[int]=mapped_column()
    reason:Mapped[str]=mapped_column(String(30),default='not_reviewed')
    confidence:Mapped[str]=mapped_column(String(20),default='not_recorded')
    note:Mapped[str]=mapped_column(Text,default='')
    updated_at:Mapped[datetime]=mapped_column(DateTime,default=datetime.now)
    student=relationship('Student',backref=backref('question_reflections',cascade='all, delete-orphan'))
    exam=relationship('Exam',backref=backref('question_reflections',cascade='all, delete-orphan'))

class CohortSnapshot(Base):
    __tablename__='sheet_cohort_snapshots'
    sheet_id:Mapped[int]=mapped_column(ForeignKey('exam_sheets.id'),primary_key=True)
    student_id:Mapped[int]=mapped_column(ForeignKey('students.id'),index=True)
    class_name:Mapped[str]=mapped_column(String(40),default='')
    section:Mapped[str]=mapped_column(String(20),default='')
    session:Mapped[str]=mapped_column(String(40),default='')
    recorded_at:Mapped[datetime]=mapped_column(DateTime,default=datetime.now)
    sheet=relationship('ExamSheet',backref=backref('cohort_snapshot',uselist=False,cascade='all, delete-orphan'))

def record_cohort(db,sheet):
    if sheet.status!='evaluated' or not sheet.student_id:return
    from .models import Student
    row=db.get(CohortSnapshot,sheet.id)
    if row and row.student_id==sheet.student_id:return
    student=db.get(Student,sheet.student_id)
    if not student:return
    if not row:row=CohortSnapshot(sheet_id=sheet.id);db.add(row)
    row.student_id=student.id;row.class_name=student.class_name;row.section=student.section;row.session=student.session
    row.recorded_at=datetime.now()
