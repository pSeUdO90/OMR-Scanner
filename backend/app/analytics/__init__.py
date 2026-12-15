"""GV OMR Analytics 2.0 — shared calculation and report snapshots."""

from .rules import (
    accuracy,
    attempt_rate,
    classify_topic_flags,
    coverage,
    marks_gap_for_outcome,
    peer_correct_band,
    priority_sort_key,
    rank_competition,
    rate,
    strength_band,
)
from .settings import DEFAULT_ANALYTICS_SETTINGS, AnalyticsSettings, merge_settings, validate_settings

__all__ = [
    "DEFAULT_ANALYTICS_SETTINGS",
    "AnalyticsSettings",
    "accuracy",
    "attempt_rate",
    "classify_topic_flags",
    "coverage",
    "marks_gap_for_outcome",
    "merge_settings",
    "peer_correct_band",
    "priority_sort_key",
    "rank_competition",
    "rate",
    "strength_band",
    "validate_settings",
]
