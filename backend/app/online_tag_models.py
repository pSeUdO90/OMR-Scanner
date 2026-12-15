"""Local receipts and review queue for online exam tags."""
from sqlalchemy import JSON, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base


class OnlineTagSnapshot(Base):
    __tablename__ = "online_tag_snapshots"
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), primary_key=True)
    curriculum_id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(String(64))


class OnlineTagReview(Base):
    __tablename__ = "online_tag_reviews"
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), primary_key=True)
    curriculum_id: Mapped[int] = mapped_column(primary_key=True)
    question_no: Mapped[int] = mapped_column(primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSON)
    state: Mapped[str] = mapped_column(String(12))
    reason: Mapped[str] = mapped_column(String(180), default="")
