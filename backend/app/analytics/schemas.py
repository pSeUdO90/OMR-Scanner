"""Typed Analytics 2.0 snapshot DTOs (shared by student/admin serializers)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Audience = Literal["student", "admin"]


class AnalyticsMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    analytics_version: str = "2.0"
    settings_version: int
    exam_id: int
    exam_name: str
    exam_date: date | None = None
    exam_type: str = ""
    sheet_id: int
    student_id: int | None = None
    audience: Audience
    generated_at: datetime
    limitations: list[str] = Field(default_factory=list)
    omitted_topic_count: int = 0


class ScoreSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    official_score: float
    max_score: float
    percentage: float | None
    right: int
    wrong: int
    skipped: int
    invalid: int
    partial: int = 0
    grace: int = 0
    accuracy: float | None
    coverage: float | None
    attempt_rate: float | None
    correct_share: float | None = None
    marks_gap: float
    negative_marks: float = 0
    correct_marks: float | None = None
    wrong_marks: float | None = None
    blank_marks: float | None = None
    recomputed_score: float | None = None
    discrepancy: float | None = None


class SubjectSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject_id: int | None
    subject_name: str
    right: int
    wrong: int
    skipped: int
    invalid: int
    score: float
    max_score: float
    accuracy: float | None
    marks_gap: float


class PeerEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    peers: int
    peer_right: int
    peer_wrong: int
    peer_left: int
    response_denominator: int
    correct_share: float | None
    band: str | None
    suppressed: bool = False
    recommendation: str = ""


class TopicFlagRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    path: str
    subject_name: str
    chapter_topic: str
    category: Literal["both", "skip_only", "wrong_only"]
    view: Literal["direct", "rollup"] = "direct"
    skip_questions: list[int] = Field(default_factory=list)
    wrong_questions: list[int] = Field(default_factory=list)
    skip_count: int = 0
    wrong_count: int = 0
    eligible: int = 0
    marks_gap: float = 0
    severity: str = ""
    peers: PeerEvidence | None = None


class StrengthRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    path: str
    subject_name: str
    chapter_topic: str
    questions: list[int]
    accuracy: float | None
    coverage: float | None
    eligible: int
    right: int = 0
    band: str
    view: Literal["direct", "rollup"] = "direct"


class PriorityRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    label: str
    subject_name: str
    category: str
    marks_gap: float
    questions: list[int]
    peer_signal: str = ""
    action: str = ""


class ScoreScenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str
    converted_skips: int
    converted_wrongs: int
    projected_score: float
    gain: float


class ChapterCell(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject_name: str
    chapter: str
    marks_gap: float
    skip_count: int
    wrong_count: int
    questions: list[int] = Field(default_factory=list)


class QuestionCell(BaseModel):
    """One grid cell for the question performance map."""

    model_config = ConfigDict(extra="forbid")
    question_no: int
    subject_name: str
    outcome: Literal["right", "wrong", "blank", "invalid", "partial", "grace"]


class HistoryPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    exam_id: int
    exam_name: str
    exam_date: date | None = None
    score: float
    max_score: float
    percentage: float | None
    comparable: bool = True


class ActionItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    label: str
    status: str
    due_date: date | None = None
    shared: bool = False


class CohortStanding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cohort_name: str
    cohort_size: int
    rank: int | None = None
    percentile: float | None = None
    batch_average: float | None = None
    batch_highest: float | None = None
    method: str = "competition"
    shown: bool = False


class StudentIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    roll_no: str
    class_name: str = ""
    section: str = ""
    session: str = ""


class AnalyticsSnapshot(BaseModel):
    """Full snapshot; serializers strip admin-only fields for student audience."""

    model_config = ConfigDict(extra="forbid")
    meta: AnalyticsMeta
    student: StudentIdentity
    score: ScoreSummary
    subjects: list[SubjectSummary]
    strengths: list[StrengthRow]
    flags: dict[str, list[TopicFlagRow]]
    priorities: list[PriorityRow]
    scenarios: list[ScoreScenario]
    standing: CohortStanding | None = None
    history_available: bool = False
    history: list[HistoryPoint] = Field(default_factory=list)
    chapters: list[ChapterCell] = Field(default_factory=list)
    questions: list[QuestionCell] = Field(default_factory=list)
    actions: list[ActionItem] = Field(default_factory=list)
    target_label: str = ""
    target_approved: bool = False
    legacy_strengths: list[str] = Field(default_factory=list)
    confidential_notes: list[str] = Field(default_factory=list)
    internal_alerts: list[str] = Field(default_factory=list)
    page_budget: dict[str, Any] = Field(default_factory=dict)


def student_view(snapshot: AnalyticsSnapshot, *, detailed_peers: bool = False) -> dict[str, Any]:
    """Allowlisted student payload. Peer identities, private notes and discrepancy stay out."""
    data = snapshot.model_dump(mode="json")
    data["confidential_notes"] = []
    data["internal_alerts"] = []
    data["legacy_strengths"] = []
    if data.get("score"):
        data["score"]["discrepancy"] = None
        data["score"]["recomputed_score"] = None
    data["actions"] = [row for row in data.get("actions", []) if row.get("shared")]
    for category in data.get("flags", {}).values():
        for row in category:
            peers = row.get("peers")
            if not peers:
                continue
            if peers.get("suppressed") or not detailed_peers:
                peers["peer_right"] = 0
                peers["peer_wrong"] = 0
                peers["peer_left"] = 0
                peers["response_denominator"] = 0
                peers["correct_share"] = None
                peers["band"] = None
            if peers.get("suppressed"):
                peers["peers"] = 0
    return data
