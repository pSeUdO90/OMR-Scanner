import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base, get_db
from app.models import Exam, ExamSheet, OmrLayout, Student
from app.permissions import default_permissions, save_role_permissions
from app.routers import exams
from app.scoring import score_sheet
from app.security import get_current_user


@pytest.fixture
def scan_review(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'review.db').as_posix()}")
    Base.metadata.create_all(engine)

    def test_db():
        with Session(engine) as db:
            yield db

    def scan(exam, filename, status):
        source = tmp_path / filename
        source.write_bytes(f"original {filename}".encode())
        return ExamSheet(exam=exam, filename=filename, stored_path=str(source), status=status)

    with Session(engine) as db:
        layout = OmrLayout(slug="scan-review", name="Scan Review", options="ABCD", total_questions=2, config_json="{}")
        key = json.dumps({"1": "A", "2": "D"})
        exam = Exam(name="Scan review", layout=layout, exam_date=date(2026, 12, 10), exam_type="Test",
                    answer_key_json=key, status="evaluated")
        other_exam = Exam(name="Another exam", layout=layout, exam_date=date(2026, 12, 10), exam_type="Test", answer_key_json=key)
        student = Student(name="Previously accepted", roll_no="00123456")
        retry_student = Student(name="Retried student", roll_no="00123457")
        accepted = scan(exam, "accepted.png", "uploaded")
        unresolved = scan(exam, "unresolved.png", "unmatched")
        failed = scan(exam, "failed.png", "error")
        foreign = scan(other_exam, "foreign.png", "uploaded")
        db.add_all([accepted, unresolved, failed, foreign, student, retry_student])
        db.flush()
        score_sheet(db, exam, accepted, {"1": "A", "2": "B"}, student.roll_no, alignment={"reliable": True})
        overlay = tmp_path / "accepted-overlay.png"
        from PIL import Image
        Image.new('RGB', (20, 30), (0, 200, 0)).save(overlay)
        accepted.overlay_path = str(overlay)
        db.commit()
        ids = SimpleNamespace(exam=exam.id, student=retry_student.id, accepted=accepted.id, unresolved=unresolved.id,
                              failed=failed.id, foreign=foreign.id)

    calls = []

    def evaluate_image(path, layout):
        calls.append(path.name)
        if path.name == "failed.png":
            raise ValueError("Could not establish sheet alignment")
        return {"roll": "00123457", "answers": {"1": "A", "2": "D"}, "alignment": {"reliable": True}, "overlay": b"detected overlay"}

    monkeypatch.setattr(exams, "load_image", Path)
    monkeypatch.setattr(exams, "evaluate_image", evaluate_image)
    monkeypatch.setattr(exams, "save_image", lambda path, image: Path(path).write_bytes(image))
    user = SimpleNamespace(role="admin")
    app = FastAPI()
    app.include_router(exams.router)
    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(app) as client:
        yield SimpleNamespace(engine=engine, client=client, prefix=f"/api/exams/{ids.exam}", ids=ids, calls=calls, user=user)
    engine.dispose()


def _snapshot(sheet):
    return (
        sheet.status, sheet.student_id, sheet.detected_roll, sheet.raw_score, sheet.answers_json, sheet.alignment_json,
        Path(sheet.overlay_path).read_bytes(),
        [(row.id, row.question_no, row.marked, row.rwl) for row in sorted(sheet.question_results, key=lambda row: row.question_no)],
    )


def test_targeted_retry_changes_only_selected_scan(scan_review):
    f = scan_review
    with Session(f.engine) as db:
        accepted = _snapshot(db.get(ExamSheet, f.ids.accepted))
    response = f.client.post(f.prefix + "/evaluate", json={"ids": [f.ids.unresolved, f.ids.unresolved]})
    assert response.status_code == 200, response.text
    assert response.json() == {"evaluated": 1, "errors": []}
    assert f.calls == ["unresolved.png"]
    with Session(f.engine) as db:
        assert _snapshot(db.get(ExamSheet, f.ids.accepted)) == accepted
        retried = db.get(ExamSheet, f.ids.unresolved)
        assert (retried.status, retried.student_id, retried.raw_score) == ("evaluated", f.ids.student, 8)
        assert Path(retried.stored_path).read_bytes() == b"original unresolved.png"
        assert Path(retried.overlay_path).read_bytes() == b"detected overlay"
        assert db.get(ExamSheet, f.ids.failed).error_message == ""


def test_failed_retry_keeps_existing_evaluation(scan_review):
    f = scan_review
    response = f.client.post(f.prefix + "/evaluate", json={"ids": [f.ids.failed]})
    assert response.json() == {
        "evaluated": 0, "errors": [{"sheet_id": f.ids.failed, "error": "Could not establish sheet alignment"}],
    }
    assert f.calls == ["failed.png"]
    with Session(f.engine) as db:
        assert db.get(Exam, f.ids.exam).status == "evaluated"
        assert db.get(ExamSheet, f.ids.accepted).status == "evaluated"


def test_selection_rejects_nonmembers_and_accepted_scans_without_partial_retry(scan_review):
    f = scan_review
    route = f.prefix + "/evaluate"
    assert f.client.post(route, json={"ids": [f.ids.unresolved, f.ids.foreign]}).status_code == 404
    assert f.client.post(route, json={"ids": [f.ids.unresolved, f.ids.accepted]}).status_code == 409
    assert f.client.post(route, json={"ids": []}).status_code == 400
    assert f.client.post(route, json={"sheet_ids": [f.ids.unresolved]}).status_code == 422
    assert f.client.post(route, json={"ids": [str(f.ids.unresolved)]}).status_code == 422
    assert f.calls == []


@pytest.mark.parametrize("body", [{}, {"json": {}}, {"content": "{}", "headers": {"Content-Type": "text/plain;charset=UTF-8"}}])
def test_legacy_evaluate_retries_every_sheet_without_selection(scan_review, body):
    f = scan_review
    response = f.client.post(f.prefix + "/evaluate", **body)
    assert response.status_code == 200, response.text
    assert response.json()["evaluated"] == 2
    assert sorted(f.calls) == ["accepted.png", "failed.png", "unresolved.png"]


@pytest.mark.parametrize("detected", ["123457", "00123?57"])
def test_targeted_retry_does_not_guess_a_student(scan_review, monkeypatch, detected):
    f = scan_review
    monkeypatch.setattr(exams, "evaluate_image", lambda *_: {
        "roll": detected, "answers": {"1": "A", "2": "D"}, "alignment": {"reliable": True}, "overlay": b"unresolved",
    })
    response = f.client.post(f.prefix + "/evaluate", json={"ids": [f.ids.unresolved]})
    assert response.status_code == 200, response.text
    with Session(f.engine) as db:
        retried = db.get(ExamSheet, f.ids.unresolved)
        assert (retried.status, retried.student_id, retried.detected_roll) == ("unmatched", None, detected)


def test_source_and_overlay_keep_evaluation_permissions(scan_review):
    f = scan_review
    with Session(f.engine) as db:
        matrix = default_permissions()
        matrix["user"]["evaluation"] = ["view"]
        save_role_permissions(db, matrix)
    f.user.role = "user"
    accepted_image = f.prefix + f"/sheets/{f.ids.accepted}/image"
    unresolved_image = f.prefix + f"/sheets/{f.ids.unresolved}/image"
    with Session(f.engine) as db:
        overlay_bytes = Path(db.get(ExamSheet, f.ids.accepted).overlay_path).read_bytes()
    assert f.client.get(accepted_image).content == overlay_bytes
    assert f.client.get(accepted_image, params={"original": "true"}).content == b"original accepted.png"
    assert f.client.get(accepted_image, params={"original": "false"}).content == overlay_bytes
    assert f.client.get(unresolved_image).content == b"original unresolved.png"
    assert f.client.get(unresolved_image, params={"original": "false"}).status_code == 404
    assert f.client.get(f.prefix + f"/sheets/{f.ids.foreign}/image", params={"original": "true"}).status_code == 404
    assert f.client.post(f.prefix + "/evaluate", json={"ids": [f.ids.unresolved]}).status_code == 403
    assert f.calls == []
    with Session(f.engine) as db:
        matrix["user"]["evaluation"] = []
        save_role_permissions(db, matrix)
    assert f.client.get(accepted_image, params={"original": "true"}).status_code == 403
