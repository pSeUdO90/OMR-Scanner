from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from ..analytics import ReportSettings
from ..database import get_db
from ..models import AnalyticsSettings, AppUser, Exam
from ..security import require_admin

router = APIRouter(prefix="/api/analytics", tags=["analytics"])

def scope_key(db, exam_id):
    if exam_id is None:
        return "institution"
    if db.get(Exam, exam_id) is None:
        raise HTTPException(404, "Exam not found")
    return f"exam:{exam_id}"

@router.get("/settings", response_model=ReportSettings)
def read_settings(exam_id: int | None = None, db: Session = Depends(get_db), user: AppUser = Depends(require_admin)):
    key = scope_key(db, exam_id)
    row = db.get(AnalyticsSettings, key) or db.get(AnalyticsSettings, "institution")
    return ReportSettings.model_validate_json(row.settings_json) if row else ReportSettings()

@router.put("/settings", response_model=ReportSettings)
def save_settings(payload: ReportSettings, exam_id: int | None = None, db: Session = Depends(get_db), user: AppUser = Depends(require_admin)):
    key = scope_key(db, exam_id)
    db.merge(AnalyticsSettings(scope=key, settings_json=payload.model_dump_json()))
    db.commit()
    return payload

@router.delete("/settings")
def reset_settings(exam_id: int | None = None, db: Session = Depends(get_db), user: AppUser = Depends(require_admin)):
    key = scope_key(db, exam_id)
    row = db.get(AnalyticsSettings, key)
    if row:
        db.delete(row)
        db.commit()
    return {"ok": True}
