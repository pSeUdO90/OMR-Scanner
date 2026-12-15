from datetime import date
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import windows_scanner
from app.database import Base, get_db
from app.models import Exam, ExamSheet, OmrLayout, Student
from app.permissions import default_permissions, save_role_permissions
from app.routers import exams
from app.security import get_current_user


ORIGIN = "http://127.0.0.1:5180"
HEADERS = {"Origin": ORIGIN, "Authorization": "Bearer mock-session"}
SCAN = {"scanner_id": "test-scanner", "black_and_white": True}


def png():
    with BytesIO() as data:
        Image.new("L", (20, 30), 255).save(data, format="PNG")
        return data.getvalue()


@pytest.fixture
def capture_route(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{(tmp_path / 'scanner.db').as_posix()}")
    Base.metadata.create_all(engine)

    def test_db():
        with Session(engine) as db:
            yield db

    with Session(engine) as db:
        layout = OmrLayout(slug="scanner", name="Scanner layout", options="ABCD", total_questions=1, config_json="{}")
        exam = Exam(name="Scanner exam", layout=layout, exam_date=date(2026, 12, 11), exam_type="Test", status="published")
        student = Student(name="Scanner student", roll_no="1234")
        db.add_all([exam, student])
        db.commit()
        ids = SimpleNamespace(exam=exam.id, student=student.id)

    user = SimpleNamespace(role="admin")
    app = FastAPI()
    app.include_router(exams.router)
    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_current_user] = lambda: user
    monkeypatch.setattr(exams, "UPLOAD_DIR", tmp_path / "uploads")
    with TestClient(app, base_url=ORIGIN, client=("127.0.0.1", 50000)) as client:
        yield SimpleNamespace(
            app=app, client=client, engine=engine, exam_id=ids.exam, student_id=ids.student, user=user,
            route=f"/api/exams/{ids.exam}/sheets/scan",
        )
    engine.dispose()


def test_capture_passes_through_normal_sheet_ingest(capture_route, monkeypatch):
    f = capture_route
    raw = png()

    def capture(device, directory, black_and_white):
        assert (device, black_and_white) == ("test-scanner", True)
        paths = [directory / f"{index}.png" for index in range(3)]
        for path in paths:
            path.write_bytes(raw)
        return paths

    monkeypatch.setattr(exams, "capture_feeder", capture)

    def detect(image, layout):
        assert image.shape[:2] == (30, 20)
        return {"roll": "1234", "alignment": {"reliable": True}}

    monkeypatch.setattr(exams, "evaluate_image", detect)
    response = f.client.post(f.route, headers=HEADERS, json=SCAN)
    assert response.status_code == 200, response.text
    sheets = response.json()
    assert len(sheets) == 3
    with Session(f.engine) as db:
        for index, sheet in enumerate(sheets, 1):
            assert sheet["filename"].startswith("Scanner-") and sheet["filename"].endswith(f"-{index:03d}.png")
            assert (sheet["detected_roll"], sheet["student_id"], sheet["status"]) == ("1234", f.student_id, "uploaded")
            assert Path(db.get(ExamSheet, sheet["id"]).stored_path).read_bytes() == raw
        assert db.get(Exam, f.exam_id).status == "evaluated"


@pytest.mark.parametrize("message", ["A feeder scan is already running.", "Paper jam. No sheets were added."])
def test_scanner_error_does_not_change_exam(capture_route, monkeypatch, message):
    def capture(*args):
        raise windows_scanner.ScannerError(409, message)

    f = capture_route
    monkeypatch.setattr(exams, "capture_feeder", capture)
    response = f.client.post(f.route, headers=HEADERS, json=SCAN)
    assert (response.status_code, response.json()) == (409, {"detail": message})
    with Session(f.engine) as db:
        assert db.query(ExamSheet).count() == 0
        assert db.get(Exam, f.exam_id).status == "published"
    assert not exams.UPLOAD_DIR.exists()


def unexpected_capture(*args):
    pytest.fail("The Windows feeder must not start")


@pytest.mark.parametrize(
    "headers,status",
    [
        ({"Authorization": HEADERS["Authorization"]}, 403),
        ({**HEADERS, "Origin": "http://localhost:5181"}, 403),
        ({**HEADERS, "X-Forwarded-Host": "omr.example.test"}, 403),
        ({"Origin": ORIGIN}, 401),
    ],
)
def test_scan_rejects_nonlocal_or_unauthorized_requests(capture_route, monkeypatch, headers, status):
    monkeypatch.setattr(exams, "capture_feeder", unexpected_capture)
    f = capture_route
    assert f.client.post(f.route, headers=headers, json=SCAN).status_code == status


def test_scan_rejects_remote_client_even_with_loopback_origin(capture_route, monkeypatch):
    monkeypatch.setattr(exams, "capture_feeder", unexpected_capture)
    f = capture_route
    with TestClient(f.app, base_url=ORIGIN, client=("192.0.2.1", 50000)) as client:
        assert client.post(f.route, headers=HEADERS, json=SCAN).status_code == 403


def test_scan_requires_evaluation_edit_permission(capture_route, monkeypatch):
    monkeypatch.setattr(exams, "capture_feeder", unexpected_capture)
    f = capture_route
    f.user.role = "user"
    with Session(f.engine) as db:
        permissions = default_permissions()
        permissions["user"]["evaluation"] = ["view"]
        save_role_permissions(db, permissions)
    assert f.client.post(f.route, headers=HEADERS, json=SCAN).status_code == 403


def test_missing_exam_does_not_open_scanner(capture_route, monkeypatch):
    monkeypatch.setattr(exams, "capture_feeder", unexpected_capture)
    response = capture_route.client.post("/api/exams/999999/sheets/scan", headers=HEADERS, json=SCAN)
    assert response.status_code == 404
    assert response.json() == {"detail": "Exam not found"}


@pytest.mark.skipif(os.name != "nt", reason="Tests the Windows capture adapter")
@pytest.mark.parametrize("result, expected_status", [(0, None), (3, 404), (4, 422), (6, 409), (7, 422), (8, 409), (1, 502), ("timeout", 504)])
def test_driver_result_and_temp_cleanup(monkeypatch, tmp_path, result, expected_status):
    paths = []
    raw = png()

    def run(args, **kwargs):
        assert "-STA" in args
        folder = Path(kwargs["env"]["OMR_SCAN_FOLDER"])
        path = folder / "test.png"
        paths.append(path)
        if result == "timeout":
            raise subprocess.TimeoutExpired(args, kwargs["timeout"])
        if result == 0:
            path.write_bytes(raw)
        return SimpleNamespace(returncode=result, stdout=json.dumps([path.name]).encode())

    monkeypatch.setattr(windows_scanner.subprocess, "run", run)
    if expected_status:
        with pytest.raises(windows_scanner.ScannerError) as error:
            windows_scanner.capture_feeder("test-scanner", tmp_path)
        assert error.value.status == expected_status
    else:
        assert windows_scanner.capture_feeder("test-scanner", tmp_path) == [tmp_path / "0001.png"]
    assert not paths[0].parent.exists()
    assert not windows_scanner._capture_lock.locked()


def test_invalid_capture_is_not_treated_as_an_uploaded_image(tmp_path):
    path = tmp_path / "scan"
    path.write_bytes(b"not an image")
    with pytest.raises(windows_scanner.ScannerError, match="could not be saved"):
        windows_scanner._encode_capture(path, tmp_path, 1, False)


def test_split_tiff_frames_and_preserve_order_with_optional_one_bit_storage(tmp_path, monkeypatch):
    def scan(script, timeout, **env):
        assert "MaxNumberOfPages = 0" in script
        assert "ScanFilesToFolderAsync($source" in script
        assert env["OMR_SCAN_DEVICE"] == "test-scanner"
        folder = Path(env["OMR_SCAN_FOLDER"])
        first = Image.new("L", (32, 32), 90)
        first.save(folder / "z.tif", save_all=True, append_images=[Image.new("L", (32, 32), 220)])
        Image.new("L", (32, 32), 50).save(folder / "a.png")
        return ["z.tif", "a.png"]

    monkeypatch.setattr(windows_scanner, "_run", scan)
    gray = windows_scanner.capture_feeder("test-scanner", tmp_path, False)
    for path, sample in zip(gray, [90, 220, 50], strict=True):
        with Image.open(path) as image:
            assert (image.mode, image.getpixel((0, 0))) == ("L", sample)
    mono = windows_scanner.capture_feeder("test-scanner", tmp_path, True)
    for path, sample in zip(mono, [0, 255, 0], strict=True):
        with Image.open(path) as image:
            assert (image.mode, image.getpixel((0, 0))) == ("1", sample)


def test_compressed_omr_reads_clear_marks_and_saves_space(tmp_path):
    from app.omr.generator import generate_sheet
    from app.omr.layouts import gyana_vikash_180
    from app.omr.processor import evaluate_image, load_image, save_image

    layout = gyana_vikash_180()
    source = tmp_path / "captured.png"
    save_image(source, generate_sheet(layout, "24001001", {1: "A", 2: "C"}))
    gray, = windows_scanner._encode_capture(source, tmp_path, 1, False)
    mono, = windows_scanner._encode_capture(source, tmp_path, 2, True)
    assert mono.stat().st_size < gray.stat().st_size
    for path in (gray, mono):
        result = evaluate_image(load_image(path), layout)
        assert result["roll"] == "24001001"
        assert [result["answers"][str(q)] for q in (1, 2, 3)] == ["A", "C", ""]


def test_scanner_discovery_returns_installed_names(capture_route, monkeypatch):
    devices = [{"name": "Office Scanner", "id": "test-scanner"}]
    monkeypatch.setattr(exams, "list_scanners", lambda: devices)
    f = capture_route
    route = f"/api/exams/{f.exam_id}/sheets/scanners"
    assert f.client.post(route, headers=HEADERS).json() == devices
    assert f.client.post(route, headers={"Origin": "https://external.test"}).status_code == 403


def test_upload_accepts_a_multi_page_pdf_when_feeder_is_unavailable(capture_route, monkeypatch):
    f = capture_route
    with BytesIO() as data:
        page = Image.new("RGB", (40, 60), "white")
        page.save(data, format="PDF", save_all=True, append_images=[page.copy()])
        pdf = data.getvalue()
    monkeypatch.setattr(exams, "evaluate_image", lambda *_: {"roll": "1234", "alignment": {}})
    response = f.client.post(f"/api/exams/{f.exam_id}/sheets", headers=HEADERS,
                             files={"files": ("Stack.pdf", pdf, "application/pdf")})
    assert response.status_code == 200, response.text
    assert [sheet["filename"] for sheet in response.json()] == ["Stack (page 1).png", "Stack (page 2).png"]


def test_storage_failure_does_not_leave_half_a_batch(capture_route, monkeypatch):
    def capture(device, directory, black_and_white):
        good = directory / "one.png"
        good.write_bytes(png())
        return [good, directory / "missing.png"]

    f = capture_route
    monkeypatch.setattr(exams, "capture_feeder", capture)
    response = f.client.post(f.route, headers=HEADERS, json=SCAN)
    assert response.status_code == 507
    with Session(f.engine) as db:
        assert db.query(ExamSheet).count() == 0
        assert db.get(Exam, f.exam_id).status == "published"
    assert not list(exams.UPLOAD_DIR.rglob("*.png"))
