"""Staff directory records and academic assignments, separate from app accounts."""

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint, func, or_, select, text
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from .academic import AcademicClass, AcademicSection, exam_classes, key
from .database import Base
from .models import Exam


class Teacher(Base):
    __tablename__ = "teachers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    staff_code: Mapped[str | None] = mapped_column(String(40))
    staff_code_key: Mapped[str | None] = mapped_column(String, unique=True)
    is_active: Mapped[bool] = mapped_column(default=True)

    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id"), nullable=True)
    phone: Mapped[str] = mapped_column(String(40), default='')
    email: Mapped[str] = mapped_column(String(254), default='')
    user_id: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"), nullable=True, unique=True)
    subject = relationship("Subject")
    login_user = relationship("AppUser", backref="teacher_profiles")

    assignments: Mapped[list["TeacherAssignment"]] = relationship(
        back_populates="teacher", cascade="all, delete-orphan", order_by="TeacherAssignment.id"
    )


class TeacherAssignment(Base):
    __tablename__ = "teacher_assignments"
    __table_args__ = (
        UniqueConstraint("teacher_id", "class_id", "section_id"),
        # SQLite treats two NULL section IDs as distinct in a UNIQUE constraint.
        Index(
            "uq_teacher_whole_class", "teacher_id", "class_id",
            unique=True, sqlite_where=text("section_id IS NULL"),
        ),
        Index("ix_teacher_assignment_scope", "class_id", "section_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("teachers.id"))
    class_id: Mapped[int] = mapped_column(ForeignKey("academic_classes.id"))
    section_id: Mapped[int | None] = mapped_column(ForeignKey("academic_sections.id"))

    teacher: Mapped[Teacher] = relationship(back_populates="assignments")
    academic_class: Mapped[AcademicClass] = relationship()
    academic_section: Mapped[AcademicSection | None] = relationship()


def teacher_assignments_reference(db: Session, class_id: int, section_id: int | None = None) -> bool:
    """Protect assignments (even inactive ones) when deleting a class or section."""
    statement = select(TeacherAssignment.id).where(TeacherAssignment.class_id == class_id)
    if section_id is not None:
        statement = statement.where(TeacherAssignment.section_id == section_id)
    return db.scalar(statement.limit(1)) is not None


def assigned_teachers_for_exam(db: Session, exam: Exam) -> list[Teacher]:
    """Return unique active teachers for the selected exam classes.

    A blank section means a whole-class exam. Otherwise a teacher must be
    assigned either to the whole class or to a selected section of that class.
    A missing or unregistered class never matches, even if a section is named.
    """
    class_keys = {key(name) for name in exam_classes(exam)}
    if not class_keys:
        return []

    classes = select(AcademicClass.id).where(AcademicClass.name_key.in_(class_keys))
    assignment = (
        select(TeacherAssignment.id)
        .where(TeacherAssignment.teacher_id == Teacher.id, TeacherAssignment.class_id.in_(classes))
    )
    section_keys = {normalized for name in (exam.section or "").split(",") if (normalized := key(name))}
    sections = select(AcademicSection.id).where(AcademicSection.class_id == TeacherAssignment.class_id)
    if section_keys:
        sections = sections.where(AcademicSection.name_key.in_(section_keys))
    # Check the section against its class even for legacy/invalid data.
    assignment = assignment.where(
        or_(TeacherAssignment.section_id.is_(None), TeacherAssignment.section_id.in_(sections))
    )
    return list(db.scalars(
        select(Teacher)
        .where(Teacher.is_active.is_(True), assignment.exists())
        .order_by(func.lower(Teacher.name), Teacher.id)
    ))
