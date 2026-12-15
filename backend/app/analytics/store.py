"""Load and save versioned analytics settings."""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy.orm import Session

from ..analytics_models import AnalyticsExamOverride, AnalyticsSettingsVersion
from .settings import AnalyticsSettings, merge_settings, validate_settings


def current_settings_row(db: Session) -> AnalyticsSettingsVersion | None:
    return (
        db.query(AnalyticsSettingsVersion)
        .order_by(AnalyticsSettingsVersion.version.desc())
        .first()
    )


def load_settings(db: Session, *, exam_id: int | None = None) -> tuple[AnalyticsSettings, int]:
    row = current_settings_row(db)
    if row is None:
        settings = merge_settings()
        version = 0
    else:
        settings = validate_settings(json.loads(row.settings_json or "{}"))
        version = row.version
    if exam_id is not None:
        override = db.query(AnalyticsExamOverride).filter(AnalyticsExamOverride.exam_id == exam_id).first()
        if override and override.settings_json:
            settings = merge_settings({**settings.model_dump(), **json.loads(override.settings_json)})
    return settings, version


def save_settings(
    db: Session,
    payload: dict,
    *,
    author_user_id: int | None,
    notes: str = "",
    expected_version: int | None = None,
) -> AnalyticsSettingsVersion:
    current = current_settings_row(db)
    current_version = current.version if current else 0
    if expected_version is not None and expected_version != current_version:
        raise ValueError(f"Settings version conflict: expected {expected_version}, found {current_version}.")
    validated = validate_settings(merge_settings(payload).model_dump())
    previous = current.settings_json if current else "{}"
    row = AnalyticsSettingsVersion(
        version=current_version + 1,
        settings_json=json.dumps(validated.model_dump()),
        previous_json=previous or "{}",
        notes=notes[:500],
        author_user_id=author_user_id,
        created_at=datetime.now(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def save_exam_override(
    db: Session,
    exam_id: int,
    payload: dict,
    *,
    author_user_id: int | None,
) -> AnalyticsExamOverride:
    base, version = load_settings(db)
    validate_settings(merge_settings({**base.model_dump(), **payload}).model_dump())
    row = db.query(AnalyticsExamOverride).filter(AnalyticsExamOverride.exam_id == exam_id).first()
    if row is None:
        row = AnalyticsExamOverride(exam_id=exam_id)
        db.add(row)
    row.settings_json = json.dumps(payload)
    row.base_version = version
    row.author_user_id = author_user_id
    row.updated_at = datetime.now()
    db.commit()
    db.refresh(row)
    return row


def clear_exam_override(db: Session, exam_id: int) -> None:
    row = db.query(AnalyticsExamOverride).filter(AnalyticsExamOverride.exam_id == exam_id).first()
    if row is not None:
        db.delete(row)
        db.commit()


def ensure_analytics_columns(engine) -> None:
    """Add columns introduced after the first Analytics 2.0 table create."""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    if "analytics_settings_versions" not in tables:
        return
    columns = {column["name"] for column in inspector.get_columns("analytics_settings_versions")}
    if "previous_json" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE analytics_settings_versions ADD COLUMN previous_json TEXT DEFAULT '{}'"))
