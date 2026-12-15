import json
from pathlib import Path
from uuid import uuid4

import pytest

from app.main import app
from app.omr.studio_validation import studio_layout_problems
from app.omr.studio_render import _geo, _timing_rows
from conftest import TestClient


CASES = json.loads((Path(__file__).resolve().parents[2] / "frontend/tests/layout-cases.json").read_text())


@pytest.mark.parametrize("example", CASES, ids=lambda c: c["name"])
def test_browser_and_backend_agree_on_layout_problems(example):
    config = {"studio_geometry": example.get("geometry", {}), "studio_blocks": example["blocks"]}
    codes = {p["code"] for p in studio_layout_problems(config, 2)}
    assert codes == set(example["expected"])


def test_backend_timing_rows_respect_corner_keepouts():
    g = _geo({"studio_geometry": {"syncTimingToBubbleRows": False}})
    rows = _timing_rows(g, CASES[0]["blocks"])
    assert 0 not in rows and 5 in rows and 44 not in rows


def test_api_rejects_collisions_on_save_update_and_import():
    client = TestClient(app)
    payload = {"name": uuid4().hex, "total_questions": 2, "options": "ABCD", "blocks": CASES[0]["blocks"]}
    saved = client.post("/api/layouts/studio", json=payload)
    assert saved.status_code == 200, saved.text
    layout_id = saved.json()["id"]
    bad_blocks = next(c["blocks"] for c in CASES if c["name"] == "right timing track")
    try:
        invalid = {**payload, "name": uuid4().hex, "blocks": bad_blocks}
        for response in (client.post("/api/layouts/studio", json=invalid),
                         client.put(f"/api/layouts/{layout_id}/studio", json=invalid)):
            assert response.status_code == 400
            assert "timing track" in response.json()["detail"]
        snapshot = {"kind": "gyana-omr-studio", "config": {"title": uuid4().hex, "questionCount": 10}, "blocks": bad_blocks}
        response = client.post("/api/layouts/studio/import", files={"file": ("bad.json", json.dumps(snapshot), "application/json")})
        assert response.status_code == 400
        assert "timing track" in response.json()["detail"]
        assert client.get(f"/api/layouts/{layout_id}").json()["name"] == payload["name"]
    finally:
        client.delete(f"/api/layouts/{layout_id}")


def test_legacy_saved_collisions_cannot_be_printed_or_evaluated():
    from app.database import SessionLocal
    from app.models import OmrLayout
    from app.omr.processor import evaluate_image
    from app.omr.studio_render import generate_studio_sheet

    blocks = next(c["blocks"] for c in CASES if c["name"] == "right timing track")
    config = {"studio": True, "studio_blocks": blocks, "studio_geometry": {}, "total_questions": 2}
    with SessionLocal() as db:
        row = OmrLayout(slug=uuid4().hex, name=uuid4().hex, total_questions=2, options="ABCD",
                        config_json=json.dumps(config), is_builtin=False)
        db.add(row)
        db.commit()
        layout_id = row.id
    client = TestClient(app)
    try:
        for path in ("blank-sheet", "blank-sheet.pdf"):
            response = client.get(f"/api/layouts/{layout_id}/{path}")
            assert response.status_code == 400
            assert "timing track" in response.json()["detail"]
        with pytest.raises(ValueError, match="timing track"):
            evaluate_image(generate_studio_sheet(config), config)
        # The editor must still be able to load the layout for repair.
        assert client.get(f"/api/layouts/{layout_id}").status_code == 200
    finally:
        client.delete(f"/api/layouts/{layout_id}")


def test_studio_persists_numeric_options_inferred_from_blocks():
    client = TestClient(app)
    blocks = [
        {**block, "options": "1234"} if block["blockType"] == "GRID_MCQ" else block
        for block in CASES[0]["blocks"]
    ]
    payload = {"name": uuid4().hex, "total_questions": 2, "blocks": blocks}
    saved = client.post("/api/layouts/studio", json=payload)
    assert saved.status_code == 200, saved.text
    layout_id = saved.json()["id"]
    try:
        assert saved.json()["options"] == "1234"
        assert saved.json()["studio_config"]["optionSet"] == "1234"
        letter_blocks = [{**block, "options": "ABCD"} for block in blocks]
        mismatch = client.put(f"/api/layouts/{layout_id}/studio", json={**payload, "options": "1234", "blocks": letter_blocks})
        assert mismatch.status_code == 400
        assert "every question block" in mismatch.json()["detail"]
        assert client.get(f"/api/layouts/{layout_id}").json()["options"] == "1234"
    finally:
        client.delete(f"/api/layouts/{layout_id}")


@pytest.mark.parametrize("options", ["1234", "ABCDE", "ABDF"])
def test_legacy_grids_build_requested_labels(options):
    from app.omr.layouts import a4_design_layout, custom_grid_layout

    for build in (a4_design_layout, custom_grid_layout):
        layout = build(name="Test", slug="test", total_questions=8, columns=2, options=options)
        assert layout["options"] == options
        assert len(layout["questions"]) == 8
        assert all("".join(choice["label"] for choice in row["options"]) == options for row in layout["questions"])


def test_legacy_design_update_preserves_geometry_and_refreshes_sample_when_relabelled():
    from app.database import SessionLocal
    from app.models import OmrLayout

    client = TestClient(app)
    name = uuid4().hex
    saved = client.post("/api/layouts/design", json={"name": name, "total_questions": 8, "options": "ABCD"})
    assert saved.status_code == 200, saved.text
    layout_id = saved.json()["id"]

    def saved_layout():
        with SessionLocal() as db:
            row = db.get(OmrLayout, layout_id)
            return json.loads(row.config_json), row.sample_path

    try:
        before, sample_before = saved_layout()
        updated = client.put(f"/api/layouts/{layout_id}", data={"name": name, "total_questions": 8, "options": "1234"})
        assert updated.status_code == 200, updated.text
        after, sample_after = saved_layout()
        assert after["options"] == "1234"
        assert before["questions"] == [
            {**question, "options": [{**choice, "label": "ABCD"[i]} for i, choice in enumerate(question["options"])]}
            for question in after["questions"]
        ]
        assert all("".join(choice["label"] for choice in question["options"]) == "1234" for question in after["questions"])
        assert sample_after != sample_before
    finally:
        client.delete(f"/api/layouts/{layout_id}")
