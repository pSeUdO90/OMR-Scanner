"""Page contract and text checks for anonymised Analytics 2.0 PDFs."""

from datetime import date, datetime
from pathlib import Path

import pypdfium2 as pdfium
import pytest

from app.analytics.pdf_report import build_report_pdf, pdf_text
from app.analytics.schemas import (
    AnalyticsMeta,
    AnalyticsSnapshot,
    ChapterCell,
    PeerEvidence,
    PriorityRow,
    CohortStanding,
    QuestionCell,
    ScoreScenario,
    ScoreSummary,
    StrengthRow,
    StudentIdentity,
    SubjectSummary,
    TopicFlagRow,
)
from app.analytics.settings import merge_settings

@pytest.fixture(autouse=True)
def isolated_pdf_previews(tmp_path, monkeypatch):
    # Tests must never overwrite or remove the owner's reviewed PDF samples.
    monkeypatch.setitem(globals(), "SAMPLES", tmp_path / "pdf-previews")


SAMPLES = None


def test_invalid_marks_are_included_in_student_recovery_without_changing_score():
    from app.analytics.template_v1 import _recovery_cards
    snapshot = _snapshot('student', flags=0)
    snapshot.score = snapshot.score.model_copy(update={
        'official_score':625, 'max_score':720, 'right':160, 'wrong':10,
        'skipped':5, 'invalid':5, 'marks_gap':95, 'correct_marks':4,
        'wrong_marks':-1, 'blank_marks':0,
    })
    snapshot.subjects = [SubjectSummary(subject_id=1, subject_name='Physics',
        right=160,wrong=10,skipped=5,invalid=5,score=625,max_score=720,
        accuracy=160/170*100,marks_gap=95)]
    card = _recovery_cards(snapshot)[0]
    assert card['gap_value'] == 720-625 == 95
    assert card['skip_marks'] == 20 and card['wrong_marks'] == 75
    pdf, pages = build_report_pdf(snapshot, merge_settings({}))
    text = pdf_text(pdf)
    assert pages == 2 and '95 Marks' in text and '75 wrong/invalid' in text
    assert snapshot.score.official_score == 625


def _flag(topic_id: int, category: str, subject: str, gap: float, peers: int = 28) -> TopicFlagRow:
    share = 8 / 56 * 100 if topic_id == 1 else 70
    return TopicFlagRow(
        id=topic_id,
        path=f"{subject} / Chapter / Topic {topic_id}",
        subject_name=subject,
        chapter_topic=f"Chapter · Topic {topic_id}" if topic_id != 1 else "Organic · Aldol Condensation",
        category=category,  # type: ignore[arg-type]
        skip_questions=[3, 10] if category != "wrong_only" else [],
        wrong_questions=[21] if category != "skip_only" else [],
        skip_count=0 if category == "wrong_only" else 2,
        wrong_count=0 if category == "skip_only" else 1,
        eligible=8,
        marks_gap=gap,
        severity="limited evidence",
        peers=PeerEvidence(
            peers=peers,
            peer_right=8 if topic_id == 1 else 20,
            peer_wrong=28 if topic_id == 1 else 6,
            peer_left=20 if topic_id == 1 else 4,
            response_denominator=56 if topic_id == 1 else 30,
            correct_share=share,
            band=">=20%" if topic_id == 1 else ">=60%",
            suppressed=peers < 10,
            recommendation="Review the solution path with the question references.",
        ),
    )


def _snapshot(audience: str, *, flags: int = 6, name: str = "Sample Student") -> AnalyticsSnapshot:
    categories = ("both", "skip_only", "wrong_only")
    grouped = {key: [] for key in categories}
    for index in range(flags):
        category = categories[index % 3]
        grouped[category].append(_flag(index + 1, category, "Chemistry" if index % 2 == 0 else "Physics", 50 - index, peers=28 if index else 4))
    strengths = [
        StrengthRow(
            id=14,
            path="Chemistry / Physical / pH",
            subject_name="Chemistry",
            chapter_topic="Physical · pH",
            questions=list(range(1, 15)),
            accuracy=100,
            coverage=82.35,
            eligible=17,
            right=14,
            band="partial",
        ),
        StrengthRow(
            id=15,
            path="Physics / Waves / Standing Waves",
            subject_name="Physics",
            chapter_topic="Waves · Standing Waves",
            questions=list(range(1, 9)),
            accuracy=100,
            coverage=80,
            eligible=10,
            right=8,
            band="partial",
        ),
    ]
    return AnalyticsSnapshot(
        meta=AnalyticsMeta(
            settings_version=1,
            exam_id=1,
            exam_name="Anonymised Fixture",
            exam_date=date(2026, 3, 1),
            exam_type="Grand Test",
            sheet_id=1,
            student_id=None,
            audience=audience,  # type: ignore[arg-type]
            generated_at=datetime(2026, 3, 2, 9, 0, 0),
            limitations=["Historical comparison is unavailable."],
        ),
        student=StudentIdentity(name=name, roll_no="ANON-001", class_name="12", section="A", session="2026"),
        score=ScoreSummary(
            official_score=583,
            max_score=720,
            percentage=round(583 / 720 * 100, 2),
            right=149,
            wrong=13,
            skipped=18,
            invalid=0,
            accuracy=round(100 * 149 / 162, 4),
            coverage=90,
            attempt_rate=90,
            marks_gap=137,
            negative_marks=-13,
            correct_marks=4,
            wrong_marks=-1,
            blank_marks=0,
        ),
        subjects=[
            SubjectSummary(subject_id=1, subject_name="Physics", right=32, wrong=3, skipped=10, invalid=0, score=125, max_score=180, accuracy=91.43, marks_gap=55),
            SubjectSummary(subject_id=2, subject_name="Chemistry", right=33, wrong=6, skipped=6, invalid=0, score=126, max_score=180, accuracy=84.62, marks_gap=54),
            SubjectSummary(subject_id=3, subject_name="Botany", right=43, wrong=1, skipped=1, invalid=0, score=171, max_score=180, accuracy=97.73, marks_gap=9),
            SubjectSummary(subject_id=4, subject_name="Zoology", right=41, wrong=3, skipped=1, invalid=0, score=161, max_score=180, accuracy=93.18, marks_gap=19),
        ],
        strengths=strengths,
        flags=grouped,
        priorities=[
            PriorityRow(id=index + 1, label=f"Topic {index + 1}", subject_name="Physics", category="Priority Learning Areas", marks_gap=50 - index, questions=[index + 1], action="Review the solution.")
            for index in range(5)
        ],
        scenarios=[
            ScoreScenario(label="Baseline (no change)", converted_skips=0, converted_wrongs=0, projected_score=583, gain=0),
            ScoreScenario(label="Convert 5 Skips And 5 Wrongs", converted_skips=5, converted_wrongs=5, projected_score=628, gain=45),
        ],
        chapters=[
            ChapterCell(subject_name="Physics", chapter="Mechanics", marks_gap=55, skip_count=10, wrong_count=3, questions=[3, 10, 21]),
            ChapterCell(subject_name="Chemistry", chapter="Organic", marks_gap=54, skip_count=6, wrong_count=6, questions=[27, 36]),
        ],
        questions=[
            QuestionCell(
                question_no=number,
                subject_name=["Physics", "Chemistry", "Botany", "Zoology"][(number - 1) // 45],
                outcome=(
                    "blank"
                    if number in {3, 10, 42, 43, 44, 45}
                    else "wrong"
                    if number in {21, 36, 47, 56}
                    else "right"
                ),
            )
            for number in range(1, 181)
        ],
        confidential_notes=["Internal sample note for administrators only."] if audience == "admin" else [],
        standing=CohortStanding(
            cohort_name="Anonymised Fixture · evaluated cohort",
            cohort_size=56,
            rank=4,
            percentile=72.5,
            batch_average=510.0 if audience == "admin" else None,
            batch_highest=680.0 if audience == "admin" else None,
            method="competition ranking (1, 2, 2, 4); internal percentile includes this student",
            shown=True,
        ),
    )


def _pages(data: bytes) -> int:
    document = pdfium.PdfDocument(data)
    try:
        return len(document)
    finally:
        document.close()


def _render_preview(data: bytes, stem: str) -> None:
    SAMPLES.mkdir(parents=True, exist_ok=True)
    target = SAMPLES / f"{stem}.pdf"
    try:
        target.write_bytes(data)
    except PermissionError:
        target = SAMPLES / f"{stem}-new.pdf"
        target.write_bytes(data)
    document = pdfium.PdfDocument(data)
    try:
        for index in range(len(document)):
            page = document[index]
            bitmap = page.render(scale=130 / 72)
            image = bitmap.to_pil()
            png = SAMPLES / f"{stem}-page-{index + 1}.png"
            try:
                image.save(png)
            except PermissionError:
                image.save(SAMPLES / f"{stem}-page-{index + 1}-new.png")
            page.close()
        # Drop stale pages from an older longer layout.
        for stale in SAMPLES.glob(f"{stem}-page-*.png"):
            try:
                number = int(stale.stem.rsplit("-", 1)[-1])
            except ValueError:
                continue
            if number > len(document):
                stale.unlink(missing_ok=True)
    finally:
        document.close()


def test_report_fonts_resolve_without_a_hardcoded_windows_directory():
    from app.analytics.pdf_report import _BUNDLED_FONTS, _find_font_pair

    source = Path(__file__).parents[1] / "app" / "analytics" / "pdf_report.py"
    assert r"C:\Windows\Fonts\arial.ttf" not in source.read_text(encoding="utf-8")
    pair = _find_font_pair([_BUNDLED_FONTS])
    assert pair is not None
    regular, bold = pair
    assert regular.name == "LiberationSans-Regular.ttf"
    assert bold.name == "LiberationSans-Bold.ttf"


def test_student_pdf_is_exactly_two_pages_and_names_the_fixture():
    settings = merge_settings()
    data, pages = build_report_pdf(_snapshot("student", flags=12), settings)
    assert pages == 2
    assert _pages(data) == 2
    text = pdf_text(data)
    assert "Sample Student" in text
    assert "583" in text
    assert "149" in text
    assert "pH" in text
    assert "Aldol" in text
    assert "595" in text
    assert "Where The Marks Can Be Recovered" in text
    assert "Learning Gaps" in text
    assert "Question Performance Map" not in text
    assert "performance map" not in text.lower()
    _render_preview(data, "student-anonymised")


def test_student_pdf_handles_long_names_and_no_flags():
    settings = merge_settings()
    long_name = "Sample Student " + ("Narayana " * 8)
    data, pages = build_report_pdf(_snapshot("student", flags=0, name=long_name.strip()), settings)
    assert pages == 2
    text = pdf_text(data)
    assert "None in this category" in text
    assert "Question Performance Map" not in text
    _render_preview(data, "student-no-flags")


def test_student_serializer_hides_admin_fields():
    from app.analytics.schemas import student_view

    view = student_view(_snapshot("admin", flags=3), detailed_peers=False)
    assert view["confidential_notes"] == []
    assert view["internal_alerts"] == []
    assert view["score"]["discrepancy"] is None
    for rows in view["flags"].values():
        for row in rows:
            assert row["peers"]["peer_right"] == 0
            assert row["peers"]["correct_share"] is None


def test_admin_pdf_stays_within_eight_pages_and_keeps_peer_detail():
    settings = merge_settings()
    data, pages = build_report_pdf(_snapshot("admin", flags=18), settings)
    assert 1 <= pages <= 8
    text = pdf_text(data)
    assert "Academic Diagnostic Report" in text
    assert "583" in text
    assert "Internal sample note" in text
    assert "Chapter Heatmap" in text or "Chapter" in text
    assert "Question Performance Map" not in text
    assert "competition rank 4" in text
    assert "internal percentile" in text
    _render_preview(data, "admin-anonymised")
