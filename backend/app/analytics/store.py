"""Load and save versioned analytics settings."""

from __future__ import annotations

import json
import threading
from datetime import datetime

from sqlalchemy.orm import Session
from sqlalchemy import text

from ..analytics_models import AnalyticsExamOverride, AnalyticsSettingsVersion
from .settings import AnalyticsSettings, merge_settings, validate_settings
from .settings import _deep_merge

# Keeps an exam override revision from colliding with the institution version.
_OVERRIDE_STRIDE = 1_000_000
_SETTINGS_LOCK = threading.RLock()


def effective_settings_version(base_version: int, override_revision: int | None) -> int:
    """Report cache version. An exam override revision changes it; clearing the override restores the base."""
    if not override_revision:
        return int(base_version)
    return int(base_version) + int(override_revision) * _OVERRIDE_STRIDE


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
    override_revision = None
    if exam_id is not None:
        override = db.query(AnalyticsExamOverride).filter(AnalyticsExamOverride.exam_id == exam_id).first()
        if override and override.settings_json:
            settings = merge_settings(_deep_merge(settings.model_dump(), json.loads(override.settings_json)))
            override_revision = int(override.revision or 0)
    return settings, effective_settings_version(version, override_revision)


def save_settings(
    db: Session,
    payload: dict,
    *,
    author_user_id: int | None,
    notes: str = "",
    expected_version: int | None = None,
) -> AnalyticsSettingsVersion:
    with _SETTINGS_LOCK:
        # Serialize writers inside this process and acquire SQLite's write lock
        # before reading the current version. A concurrent stale save then gets
        # a deterministic 409 instead of creating a duplicate version.
        db.rollback()
        db.execute(text("BEGIN IMMEDIATE"))
        current = current_settings_row(db)
        current_version = current.version if current else 0
        if expected_version is not None and expected_version != current_version:
            db.rollback()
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
    with _SETTINGS_LOCK:
        db.rollback()
        db.execute(text("BEGIN IMMEDIATE"))
        base, version = load_settings(db)
        validate_settings(merge_settings(_deep_merge(base.model_dump(), payload)).model_dump())
        row = db.query(AnalyticsExamOverride).filter(AnalyticsExamOverride.exam_id == exam_id).first()
        if row is None:
            row = AnalyticsExamOverride(exam_id=exam_id, revision=0)
            db.add(row)
        row.settings_json = json.dumps(payload)
        row.revision = int(row.revision or 0) + 1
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
    with engine.begin() as conn:
        if "analytics_settings_versions" in tables:
            columns = {column["name"] for column in inspector.get_columns("analytics_settings_versions")}
            if "previous_json" not in columns:
                conn.execute(text("ALTER TABLE analytics_settings_versions ADD COLUMN previous_json TEXT DEFAULT '{}'"))
        if "analytics_exam_overrides" in tables:
            columns = {column["name"] for column in inspector.get_columns("analytics_exam_overrides")}
            if "revision" not in columns:
                conn.execute(text("ALTER TABLE analytics_exam_overrides ADD COLUMN revision INTEGER DEFAULT 1"))
