from contextlib import closing
from uuid import uuid4

import numpy as np
import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient as RawClient

from app.database import UPLOAD_DIR
from app.main import app
from conftest import TestClient


PRINT = "/api/layouts/studio/blank-sheet.pdf"


@pytest.fixture
def draft():
    return {
        "name": f"Print sheet {uuid4().hex[:8]}",
        "total_questions": 10,
        "options": "1234",
        "config": {"decorations": {"questionBands": True, "shadingTransparencyPct": 50, "frameBottomGapMm": 2.75}},
        "geometry": {"pageWidthMm": 212, "pageHeightMm": 300},
        "blocks": [
            {"id": "q1", "blockId": "q1", "blockType": "GRID_MCQ", "label": "Q. No. . Responses",
             "col0": 4, "row0": 6, "cols": 5, "rows": 10, "options": "1234", "startQ": 1, "endQ": 10,
             "presentation": {"frame": True, "showAnswerHeader": False}},
        ],
    }


def test_studio_print_renders_current_unsaved_sheet_without_creating_a_layout(draft):
    client = TestClient(app)
    before = client.get("/api/layouts").json()
    files = set((UPLOAD_DIR / "layouts").glob("*"))
    response = client.post(PRINT, json=draft)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith('inline; filename="print-sheet-')
    with closing(pdfium.PdfDocument(response.content)) as document:
        assert len(document) == 1
        with closing(document[0]) as page:
            assert page.get_size() == pytest.approx((212 * 72 / 25.4, 300 * 72 / 25.4), abs=0.01)
            with closing(page.render()) as bitmap:
                assert np.count_nonzero(np.array(bitmap.to_pil()) < 128) > 500
    assert client.get("/api/layouts").json() == before
    assert set((UPLOAD_DIR / "layouts").glob("*")) == files

    saved = client.post("/api/layouts/studio", json=draft)
    assert saved.status_code == 200, saved.text
    assert saved.json()["studio_config"]["decorations"]["frameBottomGapMm"] == 2.75
    layout_id = saved.json()["id"]
    path = f"/api/layouts/{layout_id}/blank-sheet.pdf"
    assert client.get(path).content == response.content

    # Printing a modified draft with the same name must not load or update the saved sheet.
    draft["config"]["decorations"]["frameBottomGapMm"] = 0
    modified = client.post(PRINT, json=draft)
    assert modified.status_code == 200, modified.text
    assert modified.content != response.content
    assert client.get(path).content == response.content


def test_studio_print_rejects_invalid_geometry_and_requires_layout_view(draft):
    admin = TestClient(app)
    username = f"print-{uuid4().hex}"
    password = "temporary-123"
    result = admin.post("/api/users", json={"username": username, "password": password, "role": "user"})
    assert result.status_code == 200, result.text
    viewer = RawClient(app)
    assert viewer.post(PRINT, json=draft).status_code == 401
    login = viewer.post("/api/auth/login", json={"username": username, "password": password})
    assert login.status_code == 200, login.text
    viewer.headers["Authorization"] = f"Bearer {login.json()['token']}"
    assert viewer.post("/api/layouts/studio", json=draft).status_code == 403
    assert viewer.post(PRINT, json=draft).status_code == 200
    for bad in (-1, True, "1.5"):
        invalid_draft = {**draft, "config": {"decorations": {"frameBottomGapMm": bad}}}
        invalid = viewer.post(PRINT, json=invalid_draft)
        assert invalid.status_code == 400
        assert "Bottom frame gap" in invalid.json()["detail"]
    draft["blocks"][0]["startQ"] = 2
    invalid = viewer.post(PRINT, json=draft)
    assert invalid.status_code == 400
    assert "quality check" in invalid.json()["detail"].lower()


def test_numbered_layout_uses_numeric_answer_choices_in_exams(draft):
    client = TestClient(app)
    saved = client.post("/api/layouts/studio", json=draft)
    assert saved.status_code == 200, saved.text
    layout_id = saved.json()["id"]
    exam_id = None
    try:
        subjects = client.get("/api/subjects").json()
        created = client.post("/api/exams", json={
            "name": draft["name"], "exam_date": "2026-03-26", "layout_id": layout_id,
            "subject_maps": [{"subject_id": subjects[0]["id"], "start_q": 1, "end_q": 10}],
        })
        assert created.status_code == 200, created.text
        exam_id = created.json()["id"]
        assert created.json()["options"] == "1234"
        path = f"/api/exams/{exam_id}/answer-key"
        expected = {str(q): choice for q, choice in enumerate("1234123412", start=1)}
        result = client.put(path, json={"key_string": "1234123412"})
        assert result.status_code == 200, result.text
        assert result.json()["answer_key"] == expected
        csv_key = "question,answer\n" + "".join(f"{q},{choice}\n" for q, choice in expected.items())
        uploaded = client.post(f"{path}/upload", files={"file": ("key.csv", csv_key, "text/csv")})
        assert uploaded.status_code == 200, uploaded.text
        assert uploaded.json()["answer_key"] == expected
        assert client.put(path, json={"key_string": "ABCD"}).status_code == 400
    finally:
        if exam_id is not None:
            assert client.delete(f"/api/exams/{exam_id}").status_code == 200
        assert client.delete(f"/api/layouts/{layout_id}").status_code == 200
