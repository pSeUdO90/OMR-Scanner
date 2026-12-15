"""Additive curriculum and learning metadata; existing scores are never rewritten."""
from datetime import date, datetime
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .database import Base


class Curriculum(Base):
    __tablename__ = 'syllabus_curricula'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    class_name: Mapped[str] = mapped_column(String(40), default='')
    version: Mapped[str] = mapped_column(String(80))
    identity_key: Mapped[str] = mapped_column(String(400), unique=True)
    description: Mapped[str] = mapped_column(Text, default='')
    archived: Mapped[bool] = mapped_column(Boolean, default=False)


class SyllabusNode(Base):
    __tablename__ = 'syllabus_nodes'
    __table_args__ = (UniqueConstraint('curriculum_id','subject_id','parent_key','name_key'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    curriculum_id: Mapped[int] = mapped_column(ForeignKey('syllabus_curricula.id'), index=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey('subjects.id'), index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey('syllabus_nodes.id'), nullable=True, index=True)
    parent_key: Mapped[int] = mapped_column(Integer, default=0)
    level: Mapped[str] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(160))
    name_key: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default='')
    class_name: Mapped[str] = mapped_column(String(40), default='')
    branch: Mapped[str] = mapped_column(String(160), default='')
    unit: Mapped[str] = mapped_column(String(80), default='')
    archived: Mapped[bool] = mapped_column(Boolean, default=False)


class ExamSyllabus(Base):
    __tablename__ = 'exam_syllabi'
    exam_id: Mapped[int] = mapped_column(ForeignKey('exams.id'), primary_key=True)
    curriculum_id: Mapped[int] = mapped_column(ForeignKey('syllabus_curricula.id'), index=True)
    revision: Mapped[int] = mapped_column(Integer, default=0)


class QuestionMapping(Base):
    __tablename__ = 'exam_question_mappings'
    __table_args__ = (UniqueConstraint('exam_id','question_no'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey('exams.id'), index=True)
    question_no: Mapped[int] = mapped_column(Integer)
    primary_concept_id: Mapped[int | None] = mapped_column(ForeignKey('syllabus_nodes.id'), nullable=True)
    difficulty: Mapped[str] = mapped_column(String(16), default='unspecified')
    skill: Mapped[str] = mapped_column(String(20), default='unspecified')
    note: Mapped[str] = mapped_column(Text, default='')
    concepts: Mapped[list['QuestionConcept']] = relationship(cascade='all, delete-orphan', order_by='QuestionConcept.node_id')


class QuestionConcept(Base):
    __tablename__ = 'question_concepts'
    __table_args__ = (UniqueConstraint('mapping_id','node_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    mapping_id: Mapped[int] = mapped_column(ForeignKey('exam_question_mappings.id'), index=True)
    node_id: Mapped[int] = mapped_column(ForeignKey('syllabus_nodes.id'), index=True)


class MappingAudit(Base):
    __tablename__ = 'question_mapping_audit'
    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey('exams.id'), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    user_id: Mapped[int] = mapped_column(ForeignKey('app_users.id'))
    source: Mapped[str] = mapped_column(String(24), default='')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    before_json: Mapped[str] = mapped_column(Text)
    after_json: Mapped[str] = mapped_column(Text)


class StudyAction(Base):
    __tablename__ = 'student_study_actions'
    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey('students.id'), index=True)
    node_id: Mapped[int] = mapped_column(ForeignKey('syllabus_nodes.id'), index=True)
    title: Mapped[str] = mapped_column(String(200))
    note: Mapped[str] = mapped_column(Text, default='')
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default='planned')
    retest_exam_id: Mapped[int | None] = mapped_column(ForeignKey('exams.id'), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    created_by: Mapped[int] = mapped_column(ForeignKey('app_users.id'))


class PerformanceAttempt(Base):
    __tablename__ = 'student_performance_attempts'
    __table_args__ = (UniqueConstraint('student_id','exam_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey('students.id'), index=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey('exams.id'), index=True)
    sheet_id: Mapped[int] = mapped_column(ForeignKey('exam_sheets.id'))
