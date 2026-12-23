"""Guidance library, ChatGPT import rules and student PDF validation."""

from app.analytics.guidance import export_missing, parse_import, resolve_guidance, topic_key
from app.analytics.pdf_report import build_report_pdf
from app.analytics.settings import merge_settings
from app.analytics.template_v1 import validate_student_pdf

from test_analytics_pdf import _snapshot


def test_seed_guidance_is_reused_for_a_known_topic():
    label, text, source = resolve_guidance(topic="Aldol Condensation", category="both", correct_share=20)
    assert source == "library"
    assert label == "Teacher support"
    assert "Alpha-hydrogen" in text


def test_rules_cover_unknown_topics_without_calling_a_model():
    label, text, source = resolve_guidance(topic="Brand New Topic", category="wrong_only", correct_share=80)
    assert source == "rule"
    assert label == "Correct"
    assert "Brand New Topic" in text


def test_export_has_no_student_fields_and_import_rejects_identity():
    packet = export_missing([{"subject": "Physics", "topic": "Waves", "chapter": "Oscillations", "category": "skip_only", "questions": ["S3"], "marks_gap": 4}])
    assert "roll" not in packet["prompt"].lower() or "do not include" in packet["prompt"].lower()
    assert "student_name" not in packet
    try:
        parse_import({"version": 1, "source": "chatgpt", "student_name": "Hidden", "entries": []})
        raised = False
    except ValueError:
        raised = True
    assert raised
    parsed = parse_import({
        "version": 1,
        "source": "chatgpt",
        "entries": [{
            "subject": "Physics",
            "topic": "Waves",
            "intervention": "revise",
            "guidance": "Retry the flagged wave questions and the related concept.",
        }],
    })
    assert parsed.entries[0].intervention == "Revise"
    assert topic_key("Physics / Waves") == "waves"


def test_student_template_passes_structural_validation():
    data, pages = build_report_pdf(_snapshot("student", flags=12), merge_settings())
    assert pages == 2
    assert validate_student_pdf(data) == []


def test_import_stays_out_of_reports_until_a_teacher_approves_it():
    from app.analytics.guidance import load_approved
    from app.database import SessionLocal
    from app.main import app
    from conftest import TestClient

    admin = TestClient(app)
    packet = {
        "version": 1,
        "source": "chatgpt",
        "entries": [{
            "subject": "Physics",
            "topic": "Imported Wave Topic",
            "intervention": "Revise",
            "guidance": "Retry the imported wave questions before the next test.",
        }],
    }
    imported = admin.post("/api/analytics/guidance/import", json={"payload": packet})
    assert imported.status_code == 200, imported.text
    body = imported.json()
    assert body["published"] is False
    entry = body["created"][0]
    assert entry["status"] == "pending"
    with SessionLocal() as db:
        assert "imported wave topic" not in load_approved(db)
    approved = admin.post(f"/api/analytics/guidance/{entry['id']}/approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    with SessionLocal() as db:
        label, text = load_approved(db)["imported wave topic"]
    assert label == "Revise"
    assert "imported wave" in text
    again = admin.post("/api/analytics/guidance/import", json={"payload": packet})
    assert again.status_code == 200, again.text
    assert again.json()["duplicate_ids"]


def test_approved_library_overrides_the_seed():
    label, text, source = resolve_guidance(
        topic="Aldol Condensation",
        category="both",
        library={"aldol condensation": ("Correct", "Use the teacher-approved aldol sequence.")},
    )
    assert source == "approved"
    assert label == "Correct"
    assert "teacher-approved" in text
