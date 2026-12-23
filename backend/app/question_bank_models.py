"""Staff-authored, reusable questions. No dependency on an exam or answer key."""
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def utc_now() -> datetime:
    # SQLite's DateTime stores naive values; these timestamps are always UTC.
    return datetime.now(timezone.utc).replace(tzinfo=None)


class BankQuestion(Base):
    __tablename__ = "question_bank_questions"
    __table_args__ = (
        CheckConstraint("correct_option BETWEEN 0 AND 5"),
        CheckConstraint("difficulty IS NULL OR difficulty IN ('easy', 'medium', 'hard')"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("syllabus_nodes.id", ondelete="RESTRICT"), index=True)
    prompt: Mapped[str] = mapped_column(Text)
    options: Mapped[list[str]] = mapped_column(JSON)
    correct_option: Mapped[int]  # Legacy first index. An explicit empty correct_options list means no key.
    correct_options: Mapped[list[int] | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    details: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    explanation: Mapped[str | None] = mapped_column(Text)
    difficulty: Mapped[str | None] = mapped_column(String(10))
    search_text: Mapped[str] = mapped_column(Text)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)


class QuestionTagRequest(Base):
    """Keep proposals separate from the live syllabus until an admin approves them."""
    __tablename__ = "question_tag_requests"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'approved', 'rejected')"),
        CheckConstraint("level IN ('chapter', 'topic', 'subtopic')"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("question_bank_questions.id"), index=True)
    original_node_id: Mapped[int]
    curriculum_id: Mapped[int]
    subject_id: Mapped[int]
    parent_id: Mapped[int | None]
    level: Mapped[str] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(160))
    path: Mapped[str] = mapped_column(Text)
    syllabus_label: Mapped[str] = mapped_column(Text)
    submitted_by_id: Mapped[int | None] = mapped_column(ForeignKey("app_users.id", ondelete="SET NULL"), index=True)
    submitted_by: Mapped[str] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)
    review_note: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[str | None] = mapped_column(String(160))
    approved_node_id: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)


class BankAiJob(Base):
    """Durable Cursor requests, including the source needed to recover submission."""
    __tablename__ = "question_bank_ai_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_users.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(12))
    option_count: Mapped[int]
    source_hash: Mapped[str] = mapped_column(String(64))
    request_body: Mapped[dict] = mapped_column(JSON)
    run_id: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(32), default="SUBMITTING")
    result: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    error: Mapped[str | None] = mapped_column(Text)
    question_id: Mapped[int | None] = mapped_column(ForeignKey("question_bank_questions.id", ondelete="SET NULL"))
    expected_updated_at: Mapped[datetime | None] = mapped_column(DateTime)
    applied: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)
