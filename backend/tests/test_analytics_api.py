"""Access control and counselling persistence for Analytics 2.0."""

from uuid import uuid4

from fastapi.testclient import TestClient as RawClient

from app.main import app
from conftest import TestClient


def test_analytics_requires_a_signed_in_staff_account():
    raw = RawClient(app)
    assert raw.get("/api/analytics/status").status_code == 401
    assert raw.get("/api/analytics/settings").status_code == 401


def test_staff_cannot_open_admin_audience_or_confidential_notes():
    admin = TestClient(app)
    username = "analytics-staff-" + uuid4().hex[:8]
    created = admin.post("/api/users", json={"username": username, "password": "pass12345", "role": "user", "display_name": "Staff"})
    assert created.status_code == 200, created.text
    raw = RawClient(app)
    login = raw.post("/api/auth/login", json={"username": username, "password": "pass12345"})
    assert login.status_code == 200, login.text
    headers = {"Authorization": f"Bearer {login.json()['token']}"}
    status = raw.get("/api/analytics/status", headers=headers)
    assert status.status_code == 200, status.text
    blocked = raw.get("/api/analytics/students/1/exams/1/snapshot?audience=admin", headers=headers)
    assert blocked.status_code == 403
    notes = raw.post("/api/analytics/notes", headers=headers, json={"student_id": 1, "body": "hidden"})
    assert notes.status_code == 403
    bulk = raw.post(
        "/api/analytics/reports/bulk",
        headers=headers,
        json={"exam_id": 1, "sheet_ids": [1], "audience": "admin"},
    )
    assert bulk.status_code == 403


def test_settings_version_conflict_and_privacy_validation():
    admin = TestClient(app)
    current = admin.get("/api/analytics/settings")
    assert current.status_code == 200, current.text
    version = current.json()["version"]
    leaked = current.json()["settings"]
    leaked["display"]["confidential_notes"]["student"] = True
    rejected = admin.put("/api/analytics/settings", json={"settings": leaked, "expected_version": version})
    assert rejected.status_code == 422, rejected.text
    saved = admin.put(
        "/api/analytics/settings",
        json={"settings": current.json()["settings"], "expected_version": version, "notes": "analytics test"},
    )
    assert saved.status_code == 200, saved.text
    conflict = admin.put(
        "/api/analytics/settings",
        json={"settings": current.json()["settings"], "expected_version": version, "notes": "stale"},
    )
    assert conflict.status_code == 409


def test_intervention_round_trip_uses_real_student_rows():
    admin = TestClient(app)
    roll = "AN" + uuid4().hex[:6]
    student = admin.post(
        "/api/students",
        json={"roll_no": roll, "name": "Analytics Sample", "class_name": "12", "section": "A"},
    )
    assert student.status_code == 200, student.text
    student_id = student.json()["id"]
    created = admin.post(
        "/api/analytics/interventions",
        json={
            "student_id": student_id,
            "label": "Guided practice on the flagged topic",
            "status": "assigned",
            "shared_with_student": False,
        },
    )
    assert created.status_code == 200, created.text
    updated = admin.put(
        f"/api/analytics/interventions/{created.json()['id']}",
        json={"status": "reassessment_pending", "shared_with_student": True},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "reassessment_pending"
    listed = admin.get(f"/api/analytics/interventions?student_id={student_id}")
    assert listed.status_code == 200
    assert any(row["id"] == created.json()["id"] for row in listed.json()["interventions"])
    diagnosis = admin.post(
        "/api/analytics/diagnoses",
        json={
            "student_id": student_id,
            "exam_id": 1,
            "question_no": 21,
            "reasons": ["concept", "unknown"],
            "source": "counsellor_observed",
            "notes": "Recorded during counselling. Not an inference from the OMR marks.",
        },
    )
    assert diagnosis.status_code == 200, diagnosis.text
    target = admin.post(
        "/api/analytics/targets",
        json={"student_id": student_id, "label": "Recover the two largest subject gaps", "approved": True},
    )
    assert target.status_code == 200, target.text
    assert target.json()["approved"] is True
    cumulative = admin.get(f"/api/analytics/cumulative?student_id={student_id}")
    assert cumulative.status_code == 200, cumulative.text
    assert cumulative.json()["series"] == []
    assert cumulative.json()["pooled_accuracy"] is None
