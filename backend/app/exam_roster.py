"""Exam-specific enrolment snapshots and attendance reconciliation."""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from .academic import exam_classes, key
from .database import Base
from .models import Exam, ExamSheet
from .scoring import assigned_students, parse_csv_values
from .teacher_models import assigned_teachers_for_exam


class ExamRoster(Base):
    __tablename__ = "exam_rosters"

    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), primary_key=True)
    scope_json: Mapped[str] = mapped_column(Text)
    captured_at: Mapped[str] = mapped_column(String(40))
    members: Mapped[list[ExamRosterMember]] = relationship(cascade="all, delete-orphan")


class ExamRosterMember(Base):
    __tablename__ = "exam_roster_members"

    exam_id: Mapped[int] = mapped_column(ForeignKey("exam_rosters.exam_id"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), primary_key=True, index=True)
    roll_no: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(200))
    class_name: Mapped[str] = mapped_column(String(40))
    section: Mapped[str] = mapped_column(String(20))
    absent: Mapped[bool] = mapped_column(default=False)
    absence_marked_by: Mapped[int | None] = mapped_column(ForeignKey("app_users.id"), nullable=True)


def _scope(exam: Exam) -> str:
    classes = sorted(set(exam_classes(exam)))
    # Keep the existing snapshot format for zero or one class.
    class_scope = classes if len(classes) > 1 else (classes or [""])[0]
    return json.dumps([class_scope, sorted(set(parse_csv_values(exam.section))), exam.batch or ""])


def _scoped(exam: Exam) -> bool:
    return bool(exam_classes(exam) or parse_csv_values(exam.section) or key(exam.batch))


def _roster_students(db: Session, exam: Exam):
    return assigned_students(db, exam) if _scoped(exam) else []


def _member(student) -> dict:
    captured = isinstance(student, ExamRosterMember)
    return {
        "student_id": student.student_id if captured else student.id,
        "roll_no": student.roll_no,
        "name": student.name,
        "class_name": student.class_name,
        "section": student.section,
        "absent": student.absent if captured else False,
    }


def _sheet_summary(sheet: ExamSheet) -> dict:
    return {
        "id": sheet.id,
        "filename": sheet.filename,
        "student_id": sheet.student_id,
        "status": sheet.status,
    }


def roster_view(db: Session, exam: Exam) -> dict:
    roster = db.get(ExamRoster, exam.id)
    scope_changed = bool(roster and roster.scope_json != _scope(exam))
    students = (
        [_member(row) for row in roster.members]
        if roster
        else [_member(student) for student in _roster_students(db, exam)]
    )
    expected_ids = {row["student_id"] for row in students}
    assigned: dict[int, list[ExamSheet]] = defaultdict(list)
    unassigned, outside_roster = [], []
    for sheet in exam.sheets:
        if sheet.student_id is None:
            unassigned.append(_sheet_summary(sheet))
        elif sheet.student_id not in expected_ids:
            outside_roster.append(_sheet_summary(sheet))
        else:
            assigned[sheet.student_id].append(sheet)

    counts = dict.fromkeys(("ready", "absent", "missing_scan", "needs_review", "duplicate", "absence_conflict"), 0)
    for student in students:
        sheets = assigned[student["student_id"]]
        if student["absent"]:
            status = "absence_conflict" if sheets else "absent"
        elif not sheets:
            status = "missing_scan"
        elif len(sheets) > 1:
            status = "duplicate"
        else:
            status = "ready" if sheets[0].status == "evaluated" else "needs_review"
        student.update(status=status, sheet_ids=[sheet.id for sheet in sheets])
        counts[status] += 1

    return {
        "captured_at": roster.captured_at if roster else None,
        "can_capture": _scoped(exam) and exam.status != "published",
        "scope_changed": scope_changed,
        "students": sorted(students, key=lambda row: row["roll_no"]),
        "teachers": [{"id": teacher.id, "name": teacher.name} for teacher in assigned_teachers_for_exam(db, exam)],
        "counts": counts,
        "unassigned": unassigned,
        "outside_roster": outside_roster,
        "ready_to_publish": bool(
            roster
            and not scope_changed
            and counts["ready"]
            and counts["ready"] + counts["absent"] == len(students)
            and not unassigned
            and not outside_roster
        ),
    }


def capture_roster(db: Session, exam: Exam) -> None:
    if exam.status == "published":
        raise HTTPException(409, "The roster of a published exam cannot be refreshed.")
    if not _scoped(exam):
        raise HTTPException(400, "Select a class, section, or batch on the exam before capturing the roster.")
    students = _roster_students(db, exam)
    if not students:
        raise HTTPException(400, "No students match this exam’s class, sections, and batch.")
    roster = db.get(ExamRoster, exam.id)
    if roster is None:
        roster = ExamRoster(exam_id=exam.id)
        db.add(roster)
    roster.scope_json = _scope(exam)
    roster.captured_at = datetime.now(timezone.utc).isoformat()
    existing = {row.student_id: row for row in roster.members}
    members = []
    for student in students:
        row = existing.get(student.id)
        if row is None:
            row = ExamRosterMember(**_member(student))
        else:
            row.roll_no, row.name, row.class_name, row.section = (
                student.roll_no, student.name, student.class_name, student.section
            )
        members.append(row)
    roster.members = members


def set_absence(db: Session, exam: Exam, student_id: int, absent: bool, user_id: int) -> None:
    if exam.status == "published":
        raise HTTPException(409, "Attendance cannot be changed after results have been published.")
    roster = db.get(ExamRoster, exam.id)
    if roster is None or roster.scope_json != _scope(exam):
        raise HTTPException(409, "Capture or refresh the exam roster before recording attendance.")
    member = db.get(ExamRosterMember, (exam.id, student_id))
    if member is None:
        raise HTTPException(404, "Student is not on this exam roster.")
    if absent and any(sheet.student_id == student_id for sheet in exam.sheets):
        raise HTTPException(409, "This student has a linked scan. Resolve it before recording an absence.")
    member.absent = absent
    member.absence_marked_by = user_id if absent else None


def require_reconciled_roster(db: Session, exam: Exam) -> None:
    if db.get(ExamRoster, exam.id) is None:
        return  # Exams that have not opted in keep their existing publish rules.
    view = roster_view(db, exam)
    if view["scope_changed"]:
        raise HTTPException(400, "Refresh the exam roster after changing its class, sections, or batch.")
    if not view["ready_to_publish"]:
        raise HTTPException(400, "Reconcile the exam roster: resolve missing scans, attendance conflicts, and out-of-roster sheets.")
