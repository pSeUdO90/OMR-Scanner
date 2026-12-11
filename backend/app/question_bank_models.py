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
    correct_option: Mapped[int]  # zero-based index into options (A = 0)
    explanation: Mapped[str | None] = mapped_column(Text)
    difficulty: Mapped[str | None] = mapped_column(String(10))
    search_text: Mapped[str] = mapped_column(Text)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)
