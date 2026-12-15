"""Versioned Analytics 2.0 settings with institution defaults."""

from __future__ import annotations

import copy
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Audience = Literal["student", "admin"]
ExamPolicyKind = Literal["daily", "chapter", "unit", "monthly", "mock", "grand", "unknown"]


class DisplayToggle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student: bool
    admin: bool


class AppearanceSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    school_name: str = "Gyana Vikash English Medium School"
    logo_enabled: bool = True
    footer_text: str = "Confidential · For counselling use"
    font_family: str = "Arial"
    navy: str = "#183653"
    green: str = "#16856B"
    amber: str = "#D99A27"
    red: str = "#C84949"
    purple: str = "#8055A5"
    margin_mm: float = 10.0
    body_pt: float = 9.5
    heading_pt: float = 12.0


class AnalyticsRules(BaseModel):
    model_config = ConfigDict(extra="forbid")
    min_topic_evidence: int = Field(5, ge=1, le=100)
    accuracy_threshold: float = Field(90.0, ge=0, le=100)
    coverage_threshold: float = Field(90.0, ge=0, le=100)
    skip_severity_pct: float = Field(25.0, ge=0, le=100)
    wrong_severity_pct: float = Field(25.0, ge=0, le=100)
    peer_min_cohort: int = Field(10, ge=1, le=500)
    peer_bands: list[float] = Field(default_factory=lambda: [80.0, 60.0, 40.0, 20.0])
    student_page_cap: int = Field(2, ge=2, le=2)
    admin_page_max: int = Field(8, ge=1, le=8)
    priority_weights: dict[str, float] = Field(
        default_factory=lambda: {
            "marks_gap": 35,
            "error_skip": 25,
            "persistence": 20,
            "difficulty": 10,
            "syllabus": 10,
        }
    )
    weighted_priority_enabled: bool = False  # stored only; sorting stays on marks gap until calibrated

    @model_validator(mode="after")
    def rules_are_ordered(self):
        total = sum(self.priority_weights.values())
        if abs(total - 100.0) > 0.01:
            raise ValueError("Analytics Rules priority weights must sum to 100.")
        if self.peer_bands != sorted(self.peer_bands, reverse=True):
            raise ValueError("Peer correct bands must be in descending order.")
        if any(band < 0 or band > 100 for band in self.peer_bands):
            raise ValueError("Peer correct bands must be between 0 and 100.")
        if len(set(self.peer_bands)) != len(self.peer_bands):
            raise ValueError("Peer correct bands must be distinct.")
        return self


class ExamTypePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    student_rank: bool = False
    student_percentile: bool = False
    batch_average: bool = False
    batch_highest: bool = False


class GeneralSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = True
    feature_flag: bool = True
    default_audience: Audience = "student"
    bulk_limit: int = Field(50, ge=1, le=500)
    preserve_legacy_reports: bool = True
    retention_days: int = Field(7, ge=1, le=90)


class AnalyticsSettings(BaseModel):
    """Effective display policies; numeric thresholds are starting values."""

    model_config = ConfigDict(extra="forbid")
    general: GeneralSettings = Field(default_factory=GeneralSettings)
    appearance: AppearanceSettings = Field(default_factory=AppearanceSettings)
    rules: AnalyticsRules = Field(default_factory=AnalyticsRules)
    display: dict[str, DisplayToggle] = Field(default_factory=dict)
    exam_policies: dict[str, ExamTypePolicy] = Field(default_factory=dict)

    @field_validator("display")
    @classmethod
    def known_display_keys(cls, value: dict[str, DisplayToggle]):
        return value

    @model_validator(mode="after")
    def lock_student_privacy_and_pages(self):
        notes = self.display.get("confidential_notes")
        charts = self.display.get("detailed_peer_charts")
        if notes and notes.student:
            raise ValueError("Confidential notes cannot be enabled for students.")
        if charts and charts.student:
            raise ValueError("Detailed peer charts cannot be enabled for students.")
        if self.rules.student_page_cap != 2:
            raise ValueError("Student single-test reports are limited to exactly 2 pages.")
        if self.rules.admin_page_max > 8:
            raise ValueError("Administrative reports cannot exceed 8 pages.")
        return self


DEFAULT_DISPLAY: dict[str, DisplayToggle] = {
    "official_score": DisplayToggle(student=True, admin=True),
    "subject_scores": DisplayToggle(student=True, admin=True),
    "accuracy_attempt": DisplayToggle(student=True, admin=True),
    "rwl_counts": DisplayToggle(student=True, admin=True),
    "strengths": DisplayToggle(student=True, admin=True),
    "flag_topics": DisplayToggle(student=True, admin=True),
    "question_refs": DisplayToggle(student=True, admin=True),
    "marks_recovery": DisplayToggle(student=True, admin=True),
    "chapter_heatmap": DisplayToggle(student=True, admin=True),
    "personal_targets": DisplayToggle(student=True, admin=True),
    "score_scenarios": DisplayToggle(student=True, admin=True),
    "detailed_peer_charts": DisplayToggle(student=False, admin=True),
    "peer_recommendations": DisplayToggle(student=True, admin=True),
    "batch_average": DisplayToggle(student=False, admin=True),
    "batch_highest": DisplayToggle(student=False, admin=True),
    "routine_rank": DisplayToggle(student=False, admin=True),
    "competitive_rank_percentile": DisplayToggle(student=True, admin=True),
    "difficulty_indicator": DisplayToggle(student=True, admin=True),
    "historical_self": DisplayToggle(student=True, admin=True),
    "teacher_recommendations": DisplayToggle(student=True, admin=True),
    "confidential_notes": DisplayToggle(student=False, admin=True),
}

DEFAULT_EXAM_POLICIES: dict[str, ExamTypePolicy] = {
    "daily": ExamTypePolicy(),
    "chapter": ExamTypePolicy(),
    "unit": ExamTypePolicy(student_rank=False, student_percentile=False),
    "monthly": ExamTypePolicy(student_rank=False, student_percentile=False),
    "mock": ExamTypePolicy(student_rank=True, student_percentile=True, batch_average=True),
    "grand": ExamTypePolicy(student_rank=True, student_percentile=True, batch_average=True, batch_highest=True),
    "unknown": ExamTypePolicy(),
}

DEFAULT_ANALYTICS_SETTINGS = AnalyticsSettings(
    display=copy.deepcopy(DEFAULT_DISPLAY),
    exam_policies=copy.deepcopy(DEFAULT_EXAM_POLICIES),
)


def validate_settings(payload: dict[str, Any] | AnalyticsSettings) -> AnalyticsSettings:
    if isinstance(payload, AnalyticsSettings):
        return payload
    merged = merge_settings(payload)
    return AnalyticsSettings.model_validate(merged.model_dump())


def merge_settings(override: dict[str, Any] | None = None) -> AnalyticsSettings:
    base = DEFAULT_ANALYTICS_SETTINGS.model_dump()
    if not override:
        return AnalyticsSettings.model_validate(base)
    return AnalyticsSettings.model_validate(_deep_merge(base, override))


def _deep_merge(base: Any, override: Any) -> Any:
    if isinstance(base, dict) and isinstance(override, dict):
        out = dict(base)
        for key, value in override.items():
            out[key] = _deep_merge(base.get(key), value) if key in base else value
        return out
    return override


def policy_for_exam_type(settings: AnalyticsSettings, exam_type: str) -> ExamTypePolicy:
    key = _normalize_exam_kind(exam_type)
    return settings.exam_policies.get(key) or settings.exam_policies.get("unknown") or ExamTypePolicy()


def _normalize_exam_kind(exam_type: str) -> ExamPolicyKind:
    text = (exam_type or "").casefold()
    if "grand" in text:
        return "grand"
    if "mock" in text or "full syllabus" in text:
        return "mock"
    if "month" in text:
        return "monthly"
    if "unit" in text:
        return "unit"
    if "chapter" in text or "daily" in text:
        return "chapter" if "chapter" in text else "daily"
    return "unknown"


def allow(settings: AnalyticsSettings, key: str, audience: Audience) -> bool:
    toggle = settings.display.get(key)
    if not toggle:
        return audience == "admin"
    return toggle.student if audience == "student" else toggle.admin
