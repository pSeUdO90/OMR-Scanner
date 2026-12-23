"""Analytics 2.0 formulas, classification and the anonymised calculation fixture."""

from app.analytics.engine import QuestionFact, analyse_questions, rollup_question_ids
from app.analytics.rules import (
    accuracy,
    attempt_rate,
    coverage,
    marks_gap_for_outcome,
    peer_guidance,
    pooled_accuracy,
    primary_topic_questions,
    proper_case,
    schemes_comparable,
    severity_label,
    snapshot_cache_key,
    venn_union_count,
)
from app.analytics.settings import merge_settings


def _facts():
    plan = (
        ("Physics", 32, 3, 10),
        ("Chemistry", 33, 6, 6),
        ("Botany", 43, 1, 1),
        ("Zoology", 41, 3, 1),
    )
    facts = []
    number = 1
    for subject, right, wrong, skipped in plan:
        for outcome, count, gap, marks in (
            ("right", right, 0, 4),
            ("wrong", wrong, 5, -1),
            ("blank", skipped, 4, 0),
        ):
            for _ in range(count):
                facts.append(
                    QuestionFact(
                        number=number,
                        outcome=outcome,
                        marks=marks,
                        gap=gap,
                        subject_name=subject,
                        concepts=[(number, f"{subject} / Chapter / Item {number}", subject, f"Chapter · Item {number}")],
                    )
                )
                number += 1
    return facts


def test_fixture_reconciles_score_gap_and_subjects():
    facts = _facts()
    assert len(facts) == 180
    assert sum(1 for row in facts if row.outcome == "right") == 149
    assert sum(1 for row in facts if row.outcome == "wrong") == 13
    assert sum(1 for row in facts if row.outcome == "blank") == 18
    assert round(sum(row.marks for row in facts), 2) == 583
    assert round(sum(row.gap for row in facts), 2) == 137
    by_subject = {}
    for row in facts:
        cell = by_subject.setdefault(row.subject_name, {"gap": 0, "score": 0})
        cell["gap"] += row.gap
        cell["score"] += row.marks
    assert [by_subject[name]["gap"] for name in ("Physics", "Chemistry", "Botany", "Zoology")] == [55, 54, 9, 19]
    assert [by_subject[name]["score"] for name in ("Physics", "Chemistry", "Botany", "Zoology")] == [125, 126, 171, 161]
    assert 55 + 54 + 9 + 19 == 52 + 50 + 35 == 137


def test_rates_exclude_invalid_and_grace_from_the_wrong_buckets():
    assert accuracy(0, 0) is None
    assert coverage(0, 0, 0) is None
    assert attempt_rate(0, 0, 0) is None
    assert accuracy(10, 0) == 100
    assert coverage(0, 0, 10) == 0
    assert attempt_rate(1, 1, 1, 1) == 50
    assert marks_gap_for_outcome("grace", correct_marks=4, wrong_marks=-1, awarded=4) == 0
    assert marks_gap_for_outcome("invalid", correct_marks=4, wrong_marks=-1, awarded=-1) == 5
    assert marks_gap_for_outcome("wrong", correct_marks=1, wrong_marks=-0.25, awarded=-0.25) == 1.25
    assert marks_gap_for_outcome("blank", correct_marks=1, wrong_marks=-0.25, blank_marks=0) == 1


def test_topic_rules_primary_tag_rollup_and_severity():
    assert venn_union_count(skip_only=9, both=4, wrong_only=7) == 20
    grouped = primary_topic_questions([(10, 1, True), (10, 2, False), (11, 2, True)])
    assert grouped[1] == [10]
    assert grouped[2] == [11]
    assert rollup_question_ids([[1, 2], [2, 3]]) == [1, 2, 3]
    assert severity_label(skips=2, wrongs=0, eligible=4) == "limited evidence"
    assert severity_label(skips=2, wrongs=2, eligible=8) == "high skip, high wrong"
    assert "revisit preparation" in peer_guidance(category="skip_only", correct_share=85, suppressed=False)
    assert "guided practice" in peer_guidance(category="skip_only", correct_share=15, suppressed=False)
    assert "review the solution" in peer_guidance(category="wrong_only", correct_share=90, suppressed=False)
    assert "revisit with a teacher" in peer_guidance(category="wrong_only", correct_share=10, suppressed=False)
    assert peer_guidance(category="both", correct_share=None, suppressed=True).startswith("Peer comparison unavailable")


def test_pooled_history_is_not_an_average_of_percentages():
    assert round(pooled_accuracy([(1, 1), (9, 1)]), 4) == round(100 * 10 / 12, 4)
    assert pooled_accuracy([]) is None
    assert pooled_accuracy([(3, 1, 2)]) == 50.0
    assert schemes_comparable((4, -1, 0, 720), (4, -1, 0, 720))
    assert not schemes_comparable((4, -1, 0, 720), (4, -1, 0, 300))
    assert snapshot_cache_key(student_id=1, exam_id=2, result_revision="583", settings_version=1, cohort_size=30) != (
        snapshot_cache_key(student_id=1, exam_id=2, result_revision="580", settings_version=1, cohort_size=30)
    )


def test_proper_case_keeps_acronyms_and_ph():
    assert proper_case("neet omr ph scale") == "NEET OMR pH Scale"


def test_direct_flags_do_not_add_secondary_tags():
    settings = merge_settings()
    questions = [
        QuestionFact(1, "blank", 0, 4, "Chemistry", [(7, "Chemistry / Organic / Aldol", "Chemistry", "Organic · Aldol"), (8, "Chemistry / Organic / Carbonyl", "Chemistry", "Organic · Carbonyl")]),
        QuestionFact(2, "wrong", -1, 5, "Chemistry", [(7, "Chemistry / Organic / Aldol", "Chemistry", "Organic · Aldol")]),
        QuestionFact(3, "right", 4, 0, "Chemistry", [(9, "Chemistry / Physical / pH", "Chemistry", "Physical · pH")]),
    ]
    strengths, flags, chapters, limitations = analyse_questions(questions, {1: [(100, "R")] * 12}, settings, audience="admin")
    assert any("primary tag" in note for note in limitations)
    assert flags["wrong_only"] == [] or all(row.id != 8 for row in flags["wrong_only"])
    aldol = [row for row in flags["both"] if row.id == 7]
    assert len(aldol) == 1
    assert aldol[0].view == "direct"
    assert any(row.chapter_topic == "Physical · pH" for row in strengths)
    assert chapters


def test_settings_reject_student_privacy_leaks_and_bad_weights():
    from pydantic import ValidationError

    from app.analytics.settings import validate_settings

    leaked = merge_settings().model_dump()
    leaked["display"]["confidential_notes"]["student"] = True
    try:
        validate_settings(leaked)
        raise AssertionError("student confidential notes should be rejected")
    except ValidationError:
        pass
    leaked = merge_settings().model_dump()
    leaked["display"]["detailed_peer_charts"]["student"] = True
    try:
        validate_settings(leaked)
        raise AssertionError("student peer charts should be rejected")
    except ValidationError:
        pass
    bad_weights = merge_settings().model_dump()
    bad_weights["rules"]["priority_weights"]["marks_gap"] = 10
    try:
        validate_settings(bad_weights)
        raise AssertionError("weights must sum to 100")
    except ValidationError:
        pass
    bad_bands = merge_settings().model_dump()
    bad_bands["rules"]["peer_bands"] = [20, 80, 40]
    try:
        validate_settings(bad_bands)
        raise AssertionError("bands must descend")
    except ValidationError:
        pass
