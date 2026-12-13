import json

from sqlalchemy import text

from app.database import Base, SessionLocal, engine
from app.main import app, _ensure_columns
from app.models import Exam, OmrLayout, Student
from app.omr.layouts import gyana_vikash_180
from app.scoring import assigned_students, exam_classes
from app.seed import seed_reference_data
from conftest import TestClient


def setup_module():
    Base.metadata.create_all(bind=engine)
    _ensure_columns()
    with SessionLocal() as db:
        seed_reference_data(db)
        for roll, name, class_name, section in (
            ("90100001", "Multi Class Nine", "9", "A"),
            ("90100002", "Multi Class Ten", "10", "B"),
            ("90100003", "Multi Class Eleven", "11", "A"),
        ):
            if not db.query(Student).filter(Student.roll_no == roll).first():
                db.add(
                    Student(
                        roll_no=roll,
                        name=name,
                        gender="M",
                        class_name=class_name,
                        section=section,
                        session="2026-27",
                    )
                )
        db.commit()


def _layout_id() -> int:
    cfg = gyana_vikash_180()
    cfg["slug"] = "test-multi-class-180"
    cfg["name"] = "Test Multi Class 180"
    with SessionLocal() as db:
        row = db.query(OmrLayout).filter(OmrLayout.slug == "test-multi-class-180").one_or_none()
        if not row:
            row = OmrLayout(
                slug="test-multi-class-180",
                name="Test Multi Class 180",
                description="Test layout",
                total_questions=180,
                options="ABCD",
                config_json=json.dumps(cfg),
                is_builtin=False,
            )
            db.add(row)
            db.commit()
        return row.id


def _exam_payload(client: TestClient, **overrides) -> dict:
    payload = {
        "name": "Multi class mock",
        "exam_date": "2026-09-01",
        "exam_type": "Unit Test",
        "duration_minutes": 180,
        "correct_marks": 4,
        "wrong_marks": -1,
        "unattempted_marks": 0,
        "layout_id": _layout_id(),
        "batch": "2026-27",
        "subject_maps": [],
        "answer_key": {},
    }
    payload.update(overrides)
    return payload


def test_create_exam_with_several_classes():
    client = TestClient(app)
    created = client.post("/api/exams", json=_exam_payload(client, class_names=["9", "10"], section="A, B"))
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["class_names"] == ["9", "10"]
    assert body["class_name"] == "9, 10"

    fetched = client.get(f"/api/exams/{body['id']}").json()
    assert fetched["class_names"] == ["9", "10"]

    listed = next(row for row in client.get("/api/exams").json() if row["id"] == body["id"])
    assert listed["class_names"] == ["9", "10"]


def test_classes_are_trimmed_and_deduplicated():
    client = TestClient(app)
    created = client.post("/api/exams", json=_exam_payload(client, class_names=[" 10 ", "9", "10", ""]))
    assert created.status_code == 200, created.text
    assert created.json()["class_names"] == ["10", "9"]


def test_single_class_payload_still_works():
    client = TestClient(app)
    created = client.post("/api/exams", json=_exam_payload(client, class_name="11"))
    assert created.status_code == 200, created.text
    assert created.json()["class_name"] == "11"
    assert created.json()["class_names"] == ["11"]


def test_comma_separated_class_string_is_split():
    client = TestClient(app)
    created = client.post("/api/exams", json=_exam_payload(client, class_name="9, 10"))
    assert created.status_code == 200, created.text
    assert created.json()["class_names"] == ["9", "10"]


def test_update_exam_replaces_the_class_selection():
    client = TestClient(app)
    created = client.post("/api/exams", json=_exam_payload(client, class_names=["9", "10"]))
    exam_id = created.json()["id"]
    edited = client.put(f"/api/exams/{exam_id}", json=_exam_payload(client, class_names=["11"]))
    assert edited.status_code == 200, edited.text
    assert edited.json()["class_names"] == ["11"]
    assert edited.json()["class_name"] == "11"

    cleared = client.put(f"/api/exams/{exam_id}", json=_exam_payload(client, class_names=[]))
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["class_names"] == []
    assert cleared.json()["class_name"] == ""


def test_too_many_classes_are_rejected():
    client = TestClient(app)
    created = client.post(
        "/api/exams",
        json=_exam_payload(client, class_names=[f"class-{n}" for n in range(40)]),
    )
    assert created.status_code == 422


def test_rows_written_before_multi_class_still_read_back():
    client = TestClient(app)
    created = client.post("/api/exams", json=_exam_payload(client, class_names=["9", "10"]))
    exam_id = created.json()["id"]
    with engine.begin() as conn:
        conn.execute(text("UPDATE exams SET class_name = '12' WHERE id = :id"), {"id": exam_id})
    fetched = client.get(f"/api/exams/{exam_id}").json()
    assert fetched["class_name"] == "12"
    assert fetched["class_names"] == ["12"]


def test_assigned_students_span_every_selected_class():
    with SessionLocal() as db:
        exam = Exam(class_name="9, 10", section="", batch="2026-27")
        rolls = [student.roll_no for student in assigned_students(db, exam)]
        assert "90100001" in rolls
        assert "90100002" in rolls
        assert "90100003" not in rolls

        exam.section = "A"
        rolls = [student.roll_no for student in assigned_students(db, exam)]
        assert rolls == ["90100001"]

        exam.class_name = ""
        exam.section = ""
        rolls = [student.roll_no for student in assigned_students(db, exam)]
        assert {"90100001", "90100002", "90100003"} <= set(rolls)


def test_exam_classes_reads_the_stored_column():
    assert exam_classes(Exam(class_name="9, 10")) == ["9", "10"]
    assert exam_classes(Exam(class_name="")) == []
