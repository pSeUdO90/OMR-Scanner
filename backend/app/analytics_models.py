"""Persisted Analytics 2.0 settings, reports and counselling records.

These tables do not store or change published examination marks.
"""

from __future__ import annotations

from datetime import datetime, date

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class AnalyticsSettingsVersion(Base):
    __tablename__ = "analytics_settings_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    settings_json: Mapped[str] = mapped_column(Text, default="{}")
    previous_json: Mapped[str] = mapped_column(Text, default="{}")
    notes: Mapped[str] = mapped_column(String(500), default="")
    author_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class AnalyticsExamOverride(Base):
    __tablename__ = "analytics_exam_overrides"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), unique=True, index=True)
    settings_json: Mapped[str] = mapped_column(Text, default="{}")
    base_version: Mapped[int] = mapped_column(Integer, default=1)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    author_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)


class AnalyticsReportJob(Base):
    __tablename__ = "analytics_report_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cache_key: Mapped[str] = mapped_column(String(240), index=True, default="")
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), index=True)
    sheet_id: Mapped[int] = mapped_column(ForeignKey("exam_sheets.id"), index=True)
    audience: Mapped[str] = mapped_column(String(16), default="student")
    settings_version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="complete")
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    warnings_json: Mapped[str] = mapped_column(Text, default="[]")
    pdf_path: Mapped[str] = mapped_column(String(500), default="")
    author_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    expires_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class AnalyticsIntervention(Base):
    __tablename__ = "analytics_interventions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), index=True)
    exam_id: Mapped[int | None] = mapped_column(ForeignKey("exams.id"), nullable=True, index=True)
    label: Mapped[str] = mapped_column(String(240), default="")
    status: Mapped[str] = mapped_column(String(40), default="identified")
    owner_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"), nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    evidence: Mapped[str] = mapped_column(Text, default="")
    reassessment_exam_id: Mapped[int | None] = mapped_column(ForeignKey("exams.id"), nullable=True)
    shared_with_student: Mapped[bool] = mapped_column(Boolean, default=False)
    author_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)


class AnalyticsDiagnosis(Base):
    __tablename__ = "analytics_diagnoses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), index=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), index=True)
    question_no: Mapped[int] = mapped_column(Integer)
    reasons_json: Mapped[str] = mapped_column(Text, default="[]")
    notes: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(32), default="unknown")
    author_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class AnalyticsTarget(Base):
    __tablename__ = "analytics_targets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), index=True)
    exam_id: Mapped[int | None] = mapped_column(ForeignKey("exams.id"), nullable=True)
    label: Mapped[str] = mapped_column(String(240), default="")
    target_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"), nullable=True)
    author_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class AnalyticsGuidanceEntry(Base):
    """Versioned topic guidance. Only status='approved' may be rendered."""

    __tablename__ = "analytics_guidance_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subject_name: Mapped[str] = mapped_column(String(80), default="")
    chapter: Mapped[str] = mapped_column(String(180), default="")
    topic: Mapped[str] = mapped_column(String(180), default="")
    topic_key: Mapped[str] = mapped_column(String(180), index=True, default="")
    category: Mapped[str] = mapped_column(String(32), default="")
    intervention: Mapped[str] = mapped_column(String(40), default="")
    guidance: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(32), default="rule")
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    provider: Mapped[str] = mapped_column(String(40), default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    duplicate_of: Mapped[int | None] = mapped_column(Integer, nullable=True)
    author_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"), nullable=True)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AnalyticsNote(Base):
    __tablename__ = "analytics_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), index=True)
    exam_id: Mapped[int | None] = mapped_column(ForeignKey("exams.id"), nullable=True)
    body: Mapped[str] = mapped_column(Text, default="")
    author_user_id: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
