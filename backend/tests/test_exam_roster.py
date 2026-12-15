import json
from datetime import date
from uuid import uuid4

from conftest import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import Exam, ExamSheet, OmrLayout, Student


def build_case():
    tag = uuid4().hex[:8]
    with SessionLocal() as db:
        layout = OmrLayout(slug=tag, name=tag, total_questions=1, config_json="{}")
        db.add(layout)
        db.flush()
        exam = Exam(name=tag, exam_type="Mock", exam_date=date(2026, 12, 10), layout_id=layout.id,
                    class_name=f"Roster {tag}", section="A, B", batch="Batch 1",
                    answer_key_json=json.dumps({"1": "A"}), status="evaluated")
        db.add(exam)
        db.flush()
        members = [
            Student(roll_no=f"{tag}0{n}", name=f"Learner {n}", class_name=exam.class_name,
                    section=section, session=batch)
            for n, (section, batch) in enumerate([("A", "Batch 1"), ("B", "Batch 1"), ("A", "Old batch")])
        ]
        db.add_all(members)
        db.flush()
        db.add(ExamSheet(exam_id=exam.id, student_id=members[0].id, filename="accepted.png",
                         stored_path="unused", status="evaluated", detected_roll=members[0].roll_no,
                         answers_json=json.dumps({"1": "A"})))
        keys = (exam.id, *(student.id for student in members))
        db.commit()
        return keys


def test_roster_distinguishes_confirmed_absence_from_missing_and_blocks_release():
    exam, first, second, outside = build_case()
    client = TestClient(app)
    root = f"/api/exams/{exam}"
    preview = client.get(f"{root}/roster").json()
    assert preview["captured_at"] is None
    assert [row["student_id"] for row in preview["students"]] == [first, second]
    assert preview["counts"]["ready"] == preview["counts"]["missing_scan"] == 1
    assert client.put(f"{root}/roster/{second}/attendance", json={"absent": True}).status_code == 409
    assert client.post(f"{root}/roster/capture").status_code == 200
    assert client.post(f"{root}/publish").status_code == 400
    assert client.put(f"{root}/roster/{first}/attendance", json={"absent": True}).status_code == 409
    assert client.put(f"{root}/roster/{outside}/attendance", json={"absent": True}).status_code == 404
    assert client.delete(f"/api/students/{second}").status_code == 409
    response = client.put(f"{root}/roster/{second}/attendance", json={"absent": True})
    assert response.status_code == 200
    assert response.json()["ready_to_publish"]
    assert client.get(f"{root}/results").json()["roster_check"]["absent"] == 1
    assert client.post(f"{root}/publish").status_code == 200
    assert client.put(f"{root}/roster/{second}/attendance", json={"absent": False}).status_code == 409
    assert client.post(f"{root}/roster/capture").status_code == 409


def test_saved_roster_refresh_keeps_absences_and_flags_outside_results():
    exam, first, second, outside = build_case()
    client = TestClient(app)
    root = f"/api/exams/{exam}"
    assert client.post(f"{root}/roster/capture").status_code == 200
    assert client.put(f"{root}/roster/{second}/attendance", json={"absent": True}).status_code == 200
    with SessionLocal() as db:
        db.get(Student, outside).session = "Batch 1"
        db.add(ExamSheet(exam_id=exam, student_id=outside, filename="outside.png",
                         stored_path="unused", status="evaluated"))
        db.commit()
    before = client.get(f"{root}/roster").json()
    assert len(before["students"]) == 2 and before["outside_roster"][0]["student_id"] == outside
    assert client.post(f"{root}/publish").status_code == 400
    after = client.post(f"{root}/roster/capture").json()
    assert len(after["students"]) == 3 and not after["outside_roster"]
    assert after["counts"]["absent"] == 1
    assert client.post(f"{root}/publish").status_code == 200
    assert client.delete(root).status_code == 200
    assert client.delete(f"/api/students/{second}").status_code == 200


def test_legacy_exam_without_roster_keeps_original_publish_rules():
    exam, *_ = build_case()
    client = TestClient(app)
    assert client.post(f"/api/exams/{exam}/publish").status_code == 200


def test_publisher_can_review_key_changes_and_release_history():
    exam, *_ = build_case()
    client = TestClient(app)
    root = f"/api/exams/{exam}"
    assert client.post(f"{root}/publish").status_code == 200
    assert client.put(f"{root}/answer-key", json={"answer_key": {"1": "B"}}).status_code == 200
    assert client.post(f"{root}/publish").status_code == 200
    assert client.post(f"{root}/publish").status_code == 200
    audit = client.get(f"{root}/audit").json()
    assert [row["action"] for row in audit] == ["publish", "answer_key", "publish"]
    assert audit[0]["details"].startswith("Republished")
    assert all(row["actor"] for row in audit)
