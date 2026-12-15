"""Optional report evidence; imported marks never create examination results."""
from datetime import datetime
from sqlalchemy import ForeignKey, String, Text, DateTime, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship, backref
from .database import Base


class HistoricalTest(Base):
    __tablename__ = 'student_historical_tests'
    __table_args__ = (UniqueConstraint('student_id', 'external_id'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey('students.id'), index=True)
    external_id: Mapped[str] = mapped_column(String(100))
    data_json: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    student = relationship('Student', backref=backref('historical_tests', cascade='all, delete-orphan'))


class ReportReview(Base):
    __tablename__ = 'student_report_reviews'
    __table_args__ = (UniqueConstraint('student_id', 'context_key'),)
    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey('students.id'), index=True)
    context_key: Mapped[str] = mapped_column(String(64))
    fingerprint: Mapped[str] = mapped_column(String(64))
    items_json: Mapped[str] = mapped_column(Text, default='{}')
    teacher_summary: Mapped[str] = mapped_column(Text, default='')
    baseline_json: Mapped[str] = mapped_column(Text, default='{}')
    reviewed_by: Mapped[str] = mapped_column(String(160))
    reviewed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    student = relationship('Student', backref=backref('report_reviews', cascade='all, delete-orphan'))
