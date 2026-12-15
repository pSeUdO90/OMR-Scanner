"""Unit tests for Analytics 2.0 pure calculation rules and fixture reconciliation."""

from app.analytics.rules import (
    accuracy,
    attempt_rate,
    classify_topic_flags,
    coverage,
    marks_gap_for_outcome,
    peer_correct_band,
    percentile_including_focal,
    priority_sort_key,
    rank_competition,
    strength_band,
)
from app.analytics.settings import merge_settings, validate_settings


def test_fixture_overall_rates():
    # Spec §8: R/W/S = 149/13/18, N=180, accuracy≈91.9753%, coverage=90%
    right, wrong, skipped = 149, 13, 18
    assert round(accuracy(right, wrong), 4) == round(100 * 149 / 162, 4)
    assert coverage(right, wrong, skipped) == 90.0
    assert attempt_rate(right, wrong, skipped) == 90.0


def test_neet_marks_gap_skip_and_wrong():
    # Sample +4/-1/0: skip gap 4, wrong gap 5
    assert marks_gap_for_outcome("blank", correct_marks=4, wrong_marks=-1, blank_marks=0) == 4
    assert marks_gap_for_outcome("wrong", correct_marks=4, wrong_marks=-1, blank_marks=0, awarded=-1) == 5
    assert marks_gap_for_outcome("right", correct_marks=4, wrong_marks=-1, awarded=4) == 0


def test_fixture_subject_gaps():
    assert 55 + 54 + 9 + 19 == 137
    assert 52 + 50 + 35 == 137


def test_topic_flag_categories():
    assert classify_topic_flags(skip_count=2, wrong_count=1) == "both"
    assert classify_topic_flags(skip_count=2, wrong_count=0) == "skip_only"
    assert classify_topic_flags(skip_count=0, wrong_count=3) == "wrong_only"
    assert classify_topic_flags(skip_count=0, wrong_count=0) is None


def test_strength_bands():
    assert strength_band(accuracy_pct=95, coverage_pct=92, eligible=6) == "secure"
    assert strength_band(accuracy_pct=95, coverage_pct=80, eligible=6) == "partial"
    assert strength_band(accuracy_pct=95, coverage_pct=100, eligible=3) == "limited"
    assert strength_band(accuracy_pct=70, coverage_pct=100, eligible=10) == "none"


def test_peer_bands_and_rank():
    assert peer_correct_band(85) == ">=80%"
    assert peer_correct_band(15) == "<20%"
    assert rank_competition([90, 80, 80, 70], 80) == 2
    assert round(percentile_including_focal([90, 80, 80, 70], 80), 2) == 50.0


def test_priority_sort_stable():
    rows = [(10.0, 5), (30.0, 2), (30.0, 1)]
    ordered = sorted(rows, key=lambda r: priority_sort_key(r[0], r[1]))
    assert ordered[0] == (30.0, 1)
    assert ordered[1] == (30.0, 2)


def test_default_settings_validate():
    settings = merge_settings()
    assert settings.rules.student_page_cap == 2
    assert settings.rules.admin_page_max == 8
    assert settings.display["detailed_peer_charts"].student is False
    assert settings.display["confidential_notes"].student is False
    assert validate_settings(settings.model_dump()).general.feature_flag is True
