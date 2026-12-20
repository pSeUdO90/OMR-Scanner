"""Idempotent Analytics 2.0 PDF jobs. Files stay outside public static hosting."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..analytics_models import AnalyticsReportJob
from ..database import UPLOAD_DIR
from ..models import AppUser, ExamSheet
from .pdf_report import build_report_pdf
from .rules import snapshot_cache_key
from .service import build_snapshot, require_analytics_access
from .store import load_settings

REPORTS_DIR = UPLOAD_DIR / "analytics-reports"


def require_audience(user: AppUser, audience: str) -> None:
    if audience == "admin" and user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrative reports are limited to administrator accounts.")


def _revision(sheet: ExamSheet) -> str:
    return "|".join(
        str(value)
        for value in (
            sheet.raw_score,
            sheet.max_score,
            sheet.right_count,
            sheet.wrong_count,
            sheet.left_count,
            sheet.invalid_count,
            sheet.partial_count or 0,
        )
    )


def create_report_job(
    db: Session,
    *,
    user: AppUser,
    exam_id: int,
    sheet_id: int,
    audience: str,
) -> AnalyticsReportJob:
    require_analytics_access(user, db)
    require_audience(user, audience)
    # version includes the exam override revision, so a changed exam policy misses this cache.
    settings, version = load_settings(db, exam_id=exam_id)
    sheet = db.get(ExamSheet, sheet_id)
    if sheet is None or sheet.exam_id != exam_id:
        raise HTTPException(status_code=404, detail="Published scorecard not found.")
    cohort_size = (
        db.query(ExamSheet)
        .filter(
            ExamSheet.exam_id == exam_id,
            ExamSheet.status == "evaluated",
            ExamSheet.student_id.is_not(None),
        )
        .count()
    )
    from .guidance import load_approved

    library = load_approved(db) if audience == "student" else None
    cache_key = snapshot_cache_key(
        student_id=sheet.student_id,
        exam_id=exam_id,
        result_revision=_revision(sheet),
        settings_version=version,
        cohort_size=cohort_size,
        analytics_version="2.1-template-v1.2" if audience == "student" else "2.0",
    )
    now = datetime.now()
    existing = (
        db.query(AnalyticsReportJob)
        .filter(
            AnalyticsReportJob.cache_key == cache_key,
            AnalyticsReportJob.audience == audience,
            AnalyticsReportJob.status == "complete",
        )
        .order_by(AnalyticsReportJob.id.desc())
        .first()
    )
    if existing and existing.expires_at > now and existing.pdf_path:
        from pathlib import Path

        if Path(existing.pdf_path).exists():
            return existing

    snapshot = build_snapshot(
        db,
        exam_id=exam_id,
        sheet_id=sheet_id,
        audience=audience,  # type: ignore[arg-type]
        settings=settings,
        settings_version=version,
        user=user,
    )
    pdf, pages = build_report_pdf(snapshot, settings, library=library)
    if audience == "student" and pages != 2:
        raise HTTPException(status_code=500, detail=f"Student report rendered {pages} pages; expected 2.")
    if audience == "admin" and pages > settings.rules.admin_page_max:
        raise HTTPException(status_code=500, detail=f"Administrative report rendered {pages} pages.")
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORTS_DIR / f"{uuid4().hex}.pdf"
    path.write_bytes(pdf)
    warnings = list(snapshot.meta.limitations)
    if snapshot.meta.omitted_topic_count:
        warnings.append(f"{snapshot.meta.omitted_topic_count} topic rows kept in the profile rather than this PDF.")
    job = AnalyticsReportJob(
        cache_key=cache_key,
        exam_id=exam_id,
        sheet_id=sheet_id,
        audience=audience,
        settings_version=version,
        status="complete",
        page_count=pages,
        warnings_json=json.dumps(warnings),
        pdf_path=str(path),
        author_user_id=user.id,
        created_at=now,
        expires_at=now + timedelta(days=settings.general.retention_days),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def job_download(db: Session, user: AppUser, job_id: int) -> FileResponse:
    require_analytics_access(user, db)
    job = db.get(AnalyticsReportJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Report not found.")
    require_audience(user, job.audience)
    if job.expires_at <= datetime.now():
        raise HTTPException(status_code=410, detail="This download link has expired.")
    from pathlib import Path

    path = Path(job.pdf_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Report file is no longer available.")
    filename = f"analytics-{job.audience}-exam-{job.exam_id}-sheet-{job.sheet_id}.pdf"
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=filename,
        headers={"Cache-Control": "private, no-store"},
    )


def job_payload(job: AnalyticsReportJob) -> dict:
    return {
        "id": job.id,
        "exam_id": job.exam_id,
        "sheet_id": job.sheet_id,
        "audience": job.audience,
        "settings_version": job.settings_version,
        "status": job.status,
        "page_count": job.page_count,
        "warnings": json.loads(job.warnings_json or "[]"),
        "download_url": f"/api/analytics/reports/{job.id}/download",
        "expires_at": job.expires_at.isoformat(timespec="seconds"),
    }
