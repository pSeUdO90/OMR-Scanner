"""Shared academic account links and versioned Studio documents."""
from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base

class StudentAccount(Base):
    __tablename__ = "academic_student_accounts"
    user_id: Mapped[int] = mapped_column(ForeignKey("app_users.id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), unique=True, index=True)

class AcademicDocument(Base):
    __tablename__ = "academic_documents"
    name: Mapped[str] = mapped_column(String(120), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    body: Mapped[str] = mapped_column(Text, default="null")

class AcademicReceipt(Base):
    __tablename__ = "academic_receipts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_users.id"))
    digest: Mapped[str] = mapped_column(String(64))
    body: Mapped[str] = mapped_column(Text)
