"""Profile details kept separate from account identity and academic imports."""
from datetime import date

from sqlalchemy import Date, ForeignKey, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class ProfileDetails:
    dob: Mapped[date | None] = mapped_column(Date)
    contact_email: Mapped[str] = mapped_column(String(254), default='')
    avatar: Mapped[str] = mapped_column(String(16), default='initials')
    photo: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    photo_type: Mapped[str | None] = mapped_column(String(20))


class StudentProfile(ProfileDetails, Base):
    __tablename__ = 'student_personal_profiles'

    student_id: Mapped[int] = mapped_column(ForeignKey('students.id', ondelete='CASCADE'), primary_key=True)
    phone: Mapped[str] = mapped_column(String(40), default='')


class TeacherProfile(ProfileDetails, Base):
    __tablename__ = 'teacher_personal_profiles'

    teacher_id: Mapped[int] = mapped_column(ForeignKey('teachers.id', ondelete='CASCADE'), primary_key=True)


class StudentSubject(Base):
    __tablename__ = 'student_profile_subjects'

    student_id: Mapped[int] = mapped_column(ForeignKey('students.id', ondelete='CASCADE'), primary_key=True)
    subject_id: Mapped[int] = mapped_column(ForeignKey('subjects.id', ondelete='CASCADE'), primary_key=True, index=True)
