"""Staff-side record of changes that affect publication and student attribution."""
from datetime import datetime, timezone

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, Session, mapped_column

from .database import Base
from .models import AppUser


class ExamAuditEvent(Base):
    __tablename__ = "exam_audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), index=True)
    # Keep the actor's label even when their account is renamed or removed.
    actor_id: Mapped[int] = mapped_column()
    actor_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(30))
    details: Mapped[str] = mapped_column(String(300))


def record_exam_change(db: Session, exam_id: int, user: AppUser, action: str, details: str) -> None:
    db.add(ExamAuditEvent(
        exam_id=exam_id,
        actor_id=user.id,
        actor_name=user.display_name or user.username,
        created_at=datetime.now(timezone.utc).isoformat(),
        action=action,
        details=details,
    ))
