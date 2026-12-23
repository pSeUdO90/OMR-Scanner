"""Analytics 2.0 API — settings, snapshots, PDFs and counselling records."""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from ..analytics.jobs import create_report_job, job_download, job_payload, require_audience
from ..analytics.service import build_snapshot, require_analytics_access, serialize_snapshot
from ..analytics.settings import DEFAULT_ANALYTICS_SETTINGS
from ..analytics.store import clear_exam_override, load_settings, save_exam_override, save_settings
from ..analytics.guidance import (
    GuidanceItem,
    export_missing,
    parse_import,
    queue_entry,
    suggest_with_ollama,
    topic_key,
)
from ..analytics_models import (
    AnalyticsDiagnosis,
    AnalyticsGuidanceEntry,
    AnalyticsIntervention,
    AnalyticsNote,
    AnalyticsReportJob,
    AnalyticsTarget,
)
from ..database import get_db
from ..models import AppUser, Exam, ExamSheet, Student
from ..analytics.rules import marking_signature, pooled_accuracy, schemes_comparable
from ..permissions import user_can
from ..security import get_current_user

router = APIRouter(prefix="/api/analytics", tags=["analytics"])
RecordId = Annotated[int, Path(gt=0, le=2**63 - 1)]
Audience = Literal["student", "admin"]
INTERVENTION_STATUSES = {
    "identified",
    "assigned",
    "revision_completed",
    "reassessment_pending",
    "verified",
    "reopened",
}
DIAGNOSIS_REASONS = {
    "unprepared",
    "concept",
    "recall",
    "calculation",
    "misread",
    "option_confusion",
    "time",
    "confidence",
    "negative_marking",
    "guess",
    "other",
    "unknown",
}
DIAGNOSIS_SOURCES = {"student_reported", "counsellor_observed", "teacher_verified", "unknown"}


class SettingsUpdate(BaseModel):
    settings: dict = Field(default_factory=dict)
    notes: str = ""
    expected_version: int | None = None


class ReportRequest(BaseModel):
    exam_id: int = Field(gt=0)
    sheet_id: int = Field(gt=0)
    audience: Audience = "student"


class BulkReportRequest(BaseModel):
    exam_id: int = Field(gt=0)
    sheet_ids: list[int] = Field(min_length=1, max_length=500)
    audience: Audience = "student"


class InterventionIn(BaseModel):
    student_id: int = Field(gt=0)
    exam_id: int | None = None
    label: str = Field(min_length=1, max_length=240)
    status: str = "identified"
    due_date: date | None = None
    evidence: str = ""
    reassessment_exam_id: int | None = None
    shared_with_student: bool = False


class InterventionPatch(BaseModel):
    status: str | None = None
    due_date: date | None = None
    evidence: str | None = None
    shared_with_student: bool | None = None
    reassessment_exam_id: int | None = None


class DiagnosisIn(BaseModel):
    student_id: int = Field(gt=0)
    exam_id: int = Field(gt=0)
    question_no: int = Field(gt=0)
    reasons: list[str] = Field(min_length=1)
    notes: str = ""
    source: str = "unknown"


class TargetIn(BaseModel):
    student_id: int = Field(gt=0)
    exam_id: int | None = None
    label: str = Field(min_length=1, max_length=240)
    target_score: float | None = None
    approved: bool = False


class NoteIn(BaseModel):
    student_id: int = Field(gt=0)
    exam_id: int | None = None
    body: str = Field(min_length=1, max_length=2000)


def _edit_counselling(user: AppUser, db: Session) -> None:
    require_analytics_access(user, db)
    if user.role != "admin" and not user_can(user, "reports", "edit", db):
        raise HTTPException(403, "Editing counselling records requires reports edit permission.")


def _require_student(db: Session, student_id: int) -> None:
    if db.get(Student, student_id) is None:
        raise HTTPException(404, "Student not found.")


def _require_exam(db: Session, exam_id: int | None) -> None:
    if exam_id is not None and db.get(Exam, exam_id) is None:
        raise HTTPException(404, "Exam not found.")


def _settings_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ValidationError):
        message = exc.errors()[0]["msg"] if exc.errors() else "Invalid settings."
        return HTTPException(422, message)
    return HTTPException(422, str(exc))


@router.get("/settings")
def get_analytics_settings(
    exam_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    require_analytics_access(user, db)
    settings, version = load_settings(db, exam_id=exam_id)
    source = "institution"
    if exam_id is not None:
        from ..analytics_models import AnalyticsExamOverride

        override = db.query(AnalyticsExamOverride).filter(AnalyticsExamOverride.exam_id == exam_id).first()
        source = "exam_override" if override else "institution"
    return {
        "version": version,
        "settings": settings.model_dump(),
        "source": source,
        "defaults": DEFAULT_ANALYTICS_SETTINGS.model_dump(),
    }


@router.get("/settings/defaults")
def analytics_defaults(user: AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    require_analytics_access(user, db)
    return {"settings": DEFAULT_ANALYTICS_SETTINGS.model_dump()}


@router.put("/settings")
def put_analytics_settings(
    body: SettingsUpdate,
    exam_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    if not user_can(user, "settings", "edit", db) and user.role != "admin":
        raise HTTPException(403, "Only administrators can change analytics settings.")
    try:
        if exam_id is not None:
            if db.get(Exam, exam_id) is None:
                raise HTTPException(404, "Exam not found.")
            row = save_exam_override(db, exam_id, body.settings, author_user_id=user.id)
            settings, version = load_settings(db, exam_id=exam_id)
            return {"version": version, "settings": settings.model_dump(), "source": "exam_override", "override_id": row.id}
        row = save_settings(
            db,
            body.settings,
            author_user_id=user.id,
            notes=body.notes,
            expected_version=body.expected_version,
        )
    except ValidationError as exc:
        raise _settings_error(exc) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"version": row.version, "settings": json.loads(row.settings_json), "source": "institution"}


@router.delete("/settings/override/{exam_id}")
def delete_exam_override(
    exam_id: RecordId,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    if user.role != "admin":
        raise HTTPException(403, "Only administrators can reset an exam override.")
    clear_exam_override(db, exam_id)
    settings, version = load_settings(db, exam_id=exam_id)
    return {"version": version, "settings": settings.model_dump(), "source": "institution"}


@router.get("/students/{student_sheet}/exams/{exam_id}/snapshot")
def analytics_snapshot(
    exam_id: RecordId,
    student_sheet: RecordId,
    audience: Audience = Query(default="student"),
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    """student_sheet is the evaluated ExamSheet id (scorecard sheet)."""
    require_analytics_access(user, db)
    require_audience(user, audience)
    settings, version = load_settings(db, exam_id=exam_id)
    snapshot = build_snapshot(
        db,
        exam_id=exam_id,
        sheet_id=student_sheet,
        audience=audience,
        settings=settings,
        settings_version=version,
        user=user,
    )
    payload = serialize_snapshot(snapshot, audience, settings)
    payload["cache_control"] = "private"
    return payload


@router.get("/status")
def analytics_status(
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    require_analytics_access(user, db)
    settings, version = load_settings(db)
    return {
        "enabled": settings.general.enabled and settings.general.feature_flag,
        "version": version,
        "analytics_version": "2.0",
        "preserve_legacy_reports": settings.general.preserve_legacy_reports,
        "student_page_cap": settings.rules.student_page_cap,
        "admin_page_max": settings.rules.admin_page_max,
    }


@router.post("/reports")
def post_report(
    body: ReportRequest,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    job = create_report_job(
        db,
        user=user,
        exam_id=body.exam_id,
        sheet_id=body.sheet_id,
        audience=body.audience,
    )
    return job_payload(job)


@router.post("/reports/bulk")
def post_bulk_reports(
    body: BulkReportRequest,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    """One audience per archive. Student and administrative PDFs are never mixed."""
    require_analytics_access(user, db)
    require_audience(user, body.audience)
    settings, _version = load_settings(db, exam_id=body.exam_id)
    sheet_ids = list(dict.fromkeys(body.sheet_ids))
    if len(sheet_ids) > settings.general.bulk_limit:
        raise HTTPException(400, f"Bulk export is limited to {settings.general.bulk_limit} reports.")
    jobs = [
        create_report_job(db, user=user, exam_id=body.exam_id, sheet_id=sheet_id, audience=body.audience)
        for sheet_id in sheet_ids
    ]
    if {job.audience for job in jobs} != {body.audience}:
        raise HTTPException(400, "A bulk export cannot mix student and administrative PDFs.")
    return {"audience": body.audience, "reports": [job_payload(job) for job in jobs]}


@router.get("/reports/{job_id}")
def get_report_job(
    job_id: RecordId,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    require_analytics_access(user, db)
    job = db.get(AnalyticsReportJob, job_id)
    if job is None:
        raise HTTPException(404, "Report not found.")
    require_audience(user, job.audience)
    return job_payload(job)


@router.get("/reports/{job_id}/download")
def download_report(
    job_id: RecordId,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    return job_download(db, user, job_id)


@router.get("/exams/{exam_id}/students")
def analytics_students(
    exam_id: RecordId,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    require_analytics_access(user, db)
    exam = db.get(Exam, exam_id)
    if exam is None or exam.status != "published":
        raise HTTPException(404, "Published exam not found.")
    rows = (
        db.query(ExamSheet, Student)
        .join(Student, Student.id == ExamSheet.student_id)
        .filter(ExamSheet.exam_id == exam_id, ExamSheet.status == "evaluated")
        .order_by(Student.name)
        .all()
    )
    return {
        "exam_id": exam.id,
        "exam_name": exam.name,
        "published": True,
        "students": [
            {
                "sheet_id": sheet.id,
                "student_id": student.id,
                "name": student.name,
                "roll_no": student.roll_no,
                "class_name": student.class_name,
                "section": student.section,
                "score": sheet.raw_score,
                "max_score": sheet.max_score,
            }
            for sheet, student in rows
        ],
    }


@router.get("/exams/{exam_id}/academic")
def academic_summary(
    exam_id: RecordId,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    """Subject aggregates from the published scoring engine. No question map."""
    require_analytics_access(user, db)
    from ..routers.exams import _load_exam
    from ..scoring import build_analytics

    exam = _load_exam(db, exam_id, with_results=True)
    if exam.status != "published":
        raise HTTPException(409, "Publish the exam before opening academic analytics.")
    analytics = build_analytics(exam)
    subjects = []
    for row in analytics.get("subjects", []):
        subjects.append(
            {
                "subject_name": row.get("subject_name") or row.get("name"),
                "right": row.get("right"),
                "wrong": row.get("wrong"),
                "left": row.get("left"),
                "invalid": row.get("invalid"),
                "score": row.get("score"),
                "max_score": row.get("max_score"),
                "accuracy": row.get("valid_accuracy") or row.get("accuracy"),
            }
        )
    scores = [row["percentage"] for row in analytics.get("results", []) if row.get("percentage") is not None]
    buckets = {"0-40": 0, "40-60": 0, "60-80": 0, "80-100": 0}
    for value in scores:
        if value < 40:
            buckets["0-40"] += 1
        elif value < 60:
            buckets["40-60"] += 1
        elif value < 80:
            buckets["60-80"] += 1
        else:
            buckets["80-100"] += 1
    return {
        "exam_id": exam.id,
        "exam_name": exam.name,
        "students": len(analytics.get("results", [])),
        "subjects": subjects,
        "distribution": buckets,
        "question_map": None,
    }


@router.get("/cumulative")
def cumulative_series(
    student_id: int = Query(gt=0),
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    """Pooled rates across comparable published tests. Incomparable tests are listed, not averaged."""
    require_analytics_access(user, db)
    student = db.get(Student, student_id)
    if student is None:
        raise HTTPException(404, "Student not found.")
    rows = (
        db.query(ExamSheet, Exam)
        .join(Exam, Exam.id == ExamSheet.exam_id)
        .filter(
            ExamSheet.student_id == student_id,
            ExamSheet.status == "evaluated",
            Exam.status == "published",
        )
        .order_by(Exam.exam_date, Exam.id)
        .all()
    )
    series = []
    comparable_pairs: list[tuple[int, int, int]] = []
    anchor = None
    for sheet, exam in rows:
        try:
            scheme = marking_signature(exam)
        except (ValueError, TypeError, AttributeError):
            scheme = None
        if anchor is None:
            anchor = scheme
        comparable = scheme is not None and anchor is not None and schemes_comparable(scheme, anchor)
        accuracy = None
        valid = sheet.right_count + sheet.wrong_count + (sheet.partial_count or 0)
        if valid:
            accuracy = 100.0 * sheet.right_count / valid
        max_score = scheme[5] if scheme is not None else sheet.max_score
        series.append(
            {
                "exam_id": exam.id,
                "sheet_id": sheet.id,
                "exam_name": exam.name,
                "exam_date": exam.exam_date.isoformat() if exam.exam_date else None,
                "score": sheet.raw_score,
                "max_score": max_score,
                "right": sheet.right_count,
                "wrong": sheet.wrong_count,
                "partial": sheet.partial_count or 0,
                "skipped": sheet.left_count,
                "accuracy": round(accuracy, 2) if accuracy is not None else None,
                "comparable": comparable,
            }
        )
        if comparable:
            comparable_pairs.append((sheet.right_count, sheet.wrong_count, sheet.partial_count or 0))
    return {
        "student_id": student.id,
        "name": student.name,
        "roll_no": student.roll_no,
        "series": series,
        "pooled_accuracy": pooled_accuracy(comparable_pairs),
        "note": "Pooled accuracy uses summed counts from comparable tests only. A topic not tested again is not marked resolved.",
    }


@router.get("/interventions")
def list_interventions(
    student_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    require_analytics_access(user, db)
    query = db.query(AnalyticsIntervention)
    if student_id is not None:
        query = query.filter(AnalyticsIntervention.student_id == student_id)
    rows = query.order_by(AnalyticsIntervention.id.desc()).limit(200).all()
    return {"interventions": [_intervention_out(row) for row in rows]}


@router.post("/interventions")
def create_intervention(
    body: InterventionIn,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    _edit_counselling(user, db)
    if body.status not in INTERVENTION_STATUSES:
        raise HTTPException(422, "Unknown intervention status.")
    _require_student(db, body.student_id)
    _require_exam(db, body.exam_id)
    _require_exam(db, body.reassessment_exam_id)
    row = AnalyticsIntervention(
        student_id=body.student_id,
        exam_id=body.exam_id,
        label=body.label.strip(),
        status=body.status,
        owner_user_id=user.id,
        due_date=body.due_date,
        evidence=body.evidence[:2000],
        reassessment_exam_id=body.reassessment_exam_id,
        shared_with_student=body.shared_with_student,
        author_user_id=user.id,
        created_at=datetime.now(),
        updated_at=datetime.now(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _intervention_out(row)


@router.put("/interventions/{intervention_id}")
def patch_intervention(
    intervention_id: RecordId,
    body: InterventionPatch,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    _edit_counselling(user, db)
    row = db.get(AnalyticsIntervention, intervention_id)
    if row is None:
        raise HTTPException(404, "Intervention not found.")
    if body.status is not None:
        if body.status not in INTERVENTION_STATUSES:
            raise HTTPException(422, "Unknown intervention status.")
        row.status = body.status
    if body.due_date is not None:
        row.due_date = body.due_date
    if body.evidence is not None:
        row.evidence = body.evidence[:2000]
    if body.shared_with_student is not None:
        row.shared_with_student = body.shared_with_student
    if body.reassessment_exam_id is not None:
        _require_exam(db, body.reassessment_exam_id)
        row.reassessment_exam_id = body.reassessment_exam_id
    row.updated_at = datetime.now()
    db.commit()
    db.refresh(row)
    return _intervention_out(row)


@router.get("/diagnoses")
def list_diagnoses(
    student_id: int = Query(gt=0),
    exam_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    require_analytics_access(user, db)
    query = db.query(AnalyticsDiagnosis).filter(AnalyticsDiagnosis.student_id == student_id)
    if exam_id is not None:
        query = query.filter(AnalyticsDiagnosis.exam_id == exam_id)
    rows = query.order_by(AnalyticsDiagnosis.question_no, AnalyticsDiagnosis.id).all()
    return {"diagnoses": [_diagnosis_out(row) for row in rows]}


@router.post("/diagnoses")
def create_diagnosis(
    body: DiagnosisIn,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    _edit_counselling(user, db)
    if body.source not in DIAGNOSIS_SOURCES:
        raise HTTPException(422, "Unknown diagnosis source.")
    unknown = [reason for reason in body.reasons if reason not in DIAGNOSIS_REASONS]
    if unknown:
        raise HTTPException(422, "Unknown diagnosis reason.")
    _require_student(db, body.student_id)
    _require_exam(db, body.exam_id)
    row = AnalyticsDiagnosis(
        student_id=body.student_id,
        exam_id=body.exam_id,
        question_no=body.question_no,
        reasons_json=json.dumps(body.reasons),
        notes=body.notes[:2000],
        source=body.source,
        author_user_id=user.id,
        created_at=datetime.now(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _diagnosis_out(row)


@router.get("/targets")
def list_targets(
    student_id: int = Query(gt=0),
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    require_analytics_access(user, db)
    rows = (
        db.query(AnalyticsTarget)
        .filter(AnalyticsTarget.student_id == student_id)
        .order_by(AnalyticsTarget.id.desc())
        .all()
    )
    return {"targets": [_target_out(row) for row in rows]}


@router.post("/targets")
def create_target(
    body: TargetIn,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    _edit_counselling(user, db)
    if body.approved and user.role != "admin":
        raise HTTPException(403, "Only an administrator can approve a target.")
    _require_student(db, body.student_id)
    _require_exam(db, body.exam_id)
    row = AnalyticsTarget(
        student_id=body.student_id,
        exam_id=body.exam_id,
        label=body.label.strip(),
        target_score=body.target_score,
        approved=body.approved,
        approved_by=user.id if body.approved else None,
        author_user_id=user.id,
        created_at=datetime.now(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _target_out(row)


@router.post("/notes")
def create_note(
    body: NoteIn,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    if user.role != "admin":
        raise HTTPException(403, "Confidential notes are limited to administrators.")
    _require_student(db, body.student_id)
    _require_exam(db, body.exam_id)
    row = AnalyticsNote(
        student_id=body.student_id,
        exam_id=body.exam_id,
        body=body.body.strip(),
        author_user_id=user.id,
        created_at=datetime.now(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "student_id": row.student_id, "body": row.body}


def _intervention_out(row: AnalyticsIntervention) -> dict:
    return {
        "id": row.id,
        "student_id": row.student_id,
        "exam_id": row.exam_id,
        "label": row.label,
        "status": row.status,
        "due_date": row.due_date.isoformat() if row.due_date else None,
        "evidence": row.evidence,
        "reassessment_exam_id": row.reassessment_exam_id,
        "shared_with_student": row.shared_with_student,
        "updated_at": row.updated_at.isoformat(timespec="seconds") if row.updated_at else None,
    }


def _diagnosis_out(row: AnalyticsDiagnosis) -> dict:
    return {
        "id": row.id,
        "student_id": row.student_id,
        "exam_id": row.exam_id,
        "question_no": row.question_no,
        "reasons": json.loads(row.reasons_json or "[]"),
        "notes": row.notes,
        "source": row.source,
        "created_at": row.created_at.isoformat(timespec="seconds") if row.created_at else None,
    }


class GuidanceImportBody(BaseModel):
    payload: dict = Field(default_factory=dict)


class GuidanceDraftBody(BaseModel):
    subject: str = ""
    chapter: str = ""
    topic: str = Field(min_length=1, max_length=180)
    category: str = ""
    use_ollama: bool = False


def _guidance_out(row: AnalyticsGuidanceEntry) -> dict:
    return {
        "id": row.id,
        "subject": row.subject_name,
        "chapter": row.chapter,
        "topic": row.topic,
        "category": row.category,
        "intervention": row.intervention,
        "guidance": row.guidance,
        "source": row.source,
        "status": row.status,
        "provider": row.provider,
        "model": row.model,
        "duplicate_of": row.duplicate_of,
        "created_at": row.created_at.isoformat(timespec="seconds") if row.created_at else None,
        "approved_at": row.approved_at.isoformat(timespec="seconds") if row.approved_at else None,
    }


@router.get("/guidance")
def list_guidance(
    status: str = Query(default=""),
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    require_analytics_access(user, db)
    query = db.query(AnalyticsGuidanceEntry).order_by(AnalyticsGuidanceEntry.id.desc())
    if status:
        query = query.filter(AnalyticsGuidanceEntry.status == status)
    rows = query.limit(300).all()
    return {"entries": [_guidance_out(row) for row in rows]}


@router.post("/guidance/export")
def export_guidance(
    body: GuidanceDraftBody,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    """One topic, or an empty topic meaning 'describe the shape'. No student identifiers."""
    require_analytics_access(user, db)
    packet = export_missing([{
        "subject": body.subject,
        "chapter": body.chapter,
        "topic": body.topic,
        "category": body.category,
        "questions": [],
        "marks_gap": None,
    }])
    return packet


@router.post("/guidance/import")
def import_guidance(
    body: GuidanceImportBody,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    if user.role != "admin":
        raise HTTPException(403, "Importing guidance is limited to administrators.")
    try:
        packet = parse_import(body.payload)
    except (ValidationError, ValueError) as exc:
        raise HTTPException(422, f"Guidance import failed validation: {exc}") from exc
    created = []
    duplicates = []
    for item in packet.entries:
        key = topic_key(item.topic)
        existing = (
            db.query(AnalyticsGuidanceEntry)
            .filter(
                AnalyticsGuidanceEntry.topic_key == key,
                AnalyticsGuidanceEntry.intervention == item.intervention,
                AnalyticsGuidanceEntry.guidance == item.guidance,
                AnalyticsGuidanceEntry.status.in_(("pending", "approved")),
            )
            .first()
        )
        row = queue_entry(
            db,
            item,
            source=packet.source or "chatgpt",
            user_id=user.id,
            duplicate_of=existing.id if existing else None,
        )
        db.flush()
        if existing:
            duplicates.append(row.id)
        created.append(_guidance_out(row))
    db.commit()
    return {"created": created, "duplicate_ids": duplicates, "published": False}


@router.post("/guidance/{entry_id}/approve")
def approve_guidance(
    entry_id: RecordId,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    if user.role != "admin":
        raise HTTPException(403, "Approving guidance is limited to administrators.")
    row = db.get(AnalyticsGuidanceEntry, entry_id)
    if row is None:
        raise HTTPException(404, "Guidance entry not found.")
    row.status = "approved"
    row.approved_by = user.id
    row.approved_at = datetime.now()
    db.commit()
    db.refresh(row)
    return _guidance_out(row)


@router.post("/guidance/{entry_id}/reject")
def reject_guidance(
    entry_id: RecordId,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    if user.role != "admin":
        raise HTTPException(403, "Rejecting guidance is limited to administrators.")
    row = db.get(AnalyticsGuidanceEntry, entry_id)
    if row is None:
        raise HTTPException(404, "Guidance entry not found.")
    row.status = "rejected"
    row.approved_by = user.id
    row.approved_at = datetime.now()
    db.commit()
    return _guidance_out(row)


@router.post("/guidance/suggest")
def suggest_guidance(
    body: GuidanceDraftBody,
    db: Session = Depends(get_db),
    user: AppUser = Depends(get_current_user),
):
    """Queue a pending suggestion. Ollama is optional and never writes an approved row."""
    require_analytics_access(user, db)
    suggestion = suggest_with_ollama(body.topic) if body.use_ollama else None
    if suggestion is None:
        from ..analytics.guidance import choose_label, rule_text

        label = choose_label(body.category or "both", correct_share=None, partial_strength=False)
        text = rule_text(label, body.topic)
        source = "rule"
    else:
        label, text = suggestion
        source = "ollama"
    item = GuidanceItem(
        subject=body.subject or "General",
        topic=body.topic,
        chapter=body.chapter,
        category=body.category,
        intervention=label,
        guidance=text,
    )
    row = queue_entry(db, item, source=source, user_id=user.id)
    db.commit()
    db.refresh(row)
    return _guidance_out(row)


def _target_out(row: AnalyticsTarget) -> dict:
    return {
        "id": row.id,
        "student_id": row.student_id,
        "exam_id": row.exam_id,
        "label": row.label,
        "target_score": row.target_score,
        "approved": row.approved,
    }
