"""Exercise the same scanned-sheet workflow used by the browser."""
import base64
import csv
import json
from contextlib import closing
from io import BytesIO, StringIO
from uuid import uuid4

import cv2
import numpy as np
import pypdfium2 as pdfium
import pytest
from openpyxl import load_workbook

from app.database import SessionLocal
from app.main import app
from app.models import OmrLayout
from app.omr.processor import evaluate_image, parse_layout, read_digit_grid_columns
from app.omr.studio_render import _cell_center, _cell_origin, _geo, generate_studio_sheet
from conftest import TestClient


def scanned_sheet(blank, config, roll, answers, angle):
    image = blank.copy()
    layout = parse_layout(json.dumps(config))
    h, w = image.shape[:2]
    targets = [b for b in layout["roll"]["bubbles"] if roll[b["col"]] == b["digit"]]
    targets += [b for q in layout["questions"] for b in q["options"] if b["label"] in answers.get(str(q["number"]), "")]
    for b in targets:
        cv2.circle(image, (int(b["x"] * w), int(b["y"] * h)), max(4, int(b["r"] * min(w, h))), (0, 0, 0), -1)
    image = cv2.copyMakeBorder(image, 180, 180, 180, 180, cv2.BORDER_CONSTANT, value=(255, 255, 255))
    h, w = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1)
    image = cv2.warpAffine(image, matrix, (w, h), borderValue=(255, 255, 255))
    ok, encoded = cv2.imencode(".jpg", image)
    assert ok
    return encoded.tobytes()


@pytest.mark.parametrize("options", ["ABCD", "1234"])
def test_scanned_upload_process_evaluate_publish_and_export(tmp_path, options):
    client = TestClient(app)
    client.put("/api/settings", json={"processed_images_dir": str(tmp_path / "processed")})
    blocks = [
        dict(id="roll", blockId="roll", label="Roll", dbColumnBinding="candidates.roll_number",
             blockType="GRID_DIGIT", col0=3, row0=3, cols=8, rows=10),
        dict(id="q1", blockId="q1", label="Questions 1–10", dbColumnBinding="responses.q1",
             blockType="GRID_MCQ", col0=3, row0=15, cols=5, rows=10, options=options, startQ=1, endQ=10),
        dict(id="q2", blockId="q2", label="Questions 11–20", dbColumnBinding="responses.q2",
             blockType="GRID_MCQ", col0=9, row0=15, cols=5, rows=10, options=options, startQ=11, endQ=20),
    ]
    studio_config = {"optionSet": options}
    if options == "1234":
        studio_config["typography"] = {"questionFont": "mono", "questionSizeMm": 2.3, "labelFont": "serif", "labelSizeMm": 1.8}
    layout_response = client.post("/api/layouts/studio", json={
        "name": uuid4().hex, "total_questions": 20, "options": options, "blocks": blocks, "config": studio_config,
    })
    assert layout_response.status_code == 200, layout_response.text
    layout_id = layout_response.json()["id"]
    assert layout_response.json()["options"] == options
    config = {"studio": True, "studio_blocks": blocks, "studio_geometry": {}, "total_questions": 20,
              "studio_config": studio_config, "options": options}
    key = {str(q): options[(q - 1) % 4] for q in range(1, 21)}
    cases = [("07110001", "Perfect", key, 4, (20, 0, 0, 0, 80)),
             ("07110002", "Mixed", {"1": options[0], "2": options[0], "4": options[0] + options[3]}, -3, (1, 1, 17, 1, 2)),
             ("07110003", "Blank", {}, 0, (0, 0, 20, 0, 0))]
    student_ids = []
    exam_id = None
    try:
        sheet = client.get(f"/api/layouts/{layout_id}/blank-sheet")
        assert sheet.status_code == 200, sheet.text
        blank = cv2.imdecode(np.frombuffer(sheet.content, dtype=np.uint8), cv2.IMREAD_COLOR)
        assert blank is not None
        h, w = blank.shape[:2]
        blank_layout = parse_layout(json.dumps(config))
        for choice in blank_layout["questions"][0]["options"] + blank_layout["roll"]["bubbles"][:10]:
            x, y = round(choice["x"] * w), round(choice["y"] * h)
            center = blank[y - 5:y + 6, x - 5:x + 6, 0]
            assert 145 < center.min() < 235  # The watermark survived JPEG but is above the fill cutoff.
        for roll, name, *_ in cases:
            response = client.post("/api/students", json={"roll_no": roll, "name": name, "class_name": "12", "section": "A"})
            assert response.status_code == 200, response.text
            student_ids.append(response.json()["id"])
        subjects = {s["name"]: s["id"] for s in client.get("/api/subjects").json()}
        exam = client.post("/api/exams", json={
            "name": uuid4().hex, "exam_date": "2026-11-28", "layout_id": layout_id,
            "subject_maps": [
                {"subject_id": subjects["Physics"], "start_q": 1, "end_q": 10},
                {"subject_id": subjects["Chemistry"], "start_q": 11, "end_q": 20},
            ],
        })
        assert exam.status_code == 200, exam.text
        assert exam.json()["options"] == options
        exam_id = exam.json()["id"]
        prefix = f"/api/exams/{exam_id}"
        upload_key = client.post(prefix + "/answer-key/upload", files={"file": ("key.txt", (options * 5).encode(), "text/plain")})
        assert upload_key.status_code == 200, upload_key.text
        files = [("files", (name + ".jpg", scanned_sheet(blank, config, roll, answers, angle), "image/jpeg"))
                 for roll, name, answers, angle, _ in cases]
        upload = client.post(prefix + "/sheets", files=files)
        assert upload.status_code == 200, upload.text
        assert [s["detected_roll"] for s in upload.json()] == [case[0] for case in cases]
        processed = client.post(prefix + "/process-omr")
        assert processed.status_code == 200, processed.text
        assert (processed.json()["processed"], processed.json()["failed"]) == (3, 0)
        evaluated = client.post(prefix + "/evaluate")
        assert evaluated.status_code == 200, evaluated.text
        assert evaluated.json() == {"evaluated": 3, "errors": []}
        report = client.get(prefix + "/results").json()
        assert report["appeared"] == 3 and report["excluded_sheets"] == 0
        assert report["average_score"] == 27.33
        for row, (roll, name, _, _, expected) in zip(report["results"], cases):
            assert row["roll_no"] == roll
            assert (row["right"], row["wrong"], row["left"], row["invalid"], row["score"]) == expected
            assert row["max_score"] == 80
        unpublished = client.get(prefix + "/results.xlsx")
        assert unpublished.status_code == 200
        draft_summary = load_workbook(BytesIO(unpublished.content))["Rank list summary"]
        draft_cells = [row[-1] for row in list(draft_summary.rows)[1:]]
        assert len(draft_cells) == 3
        assert all(cell.value == "Not published" and cell.hyperlink is None for cell in draft_cells)
        assert client.post(prefix + "/publish").status_code == 200
        csv_response = client.get(prefix + "/results.csv")
        assert csv_response.status_code == 200
        csv_rows = list(csv.DictReader(StringIO(csv_response.text)))
        app_origin = "http://192.0.2.10:5175"
        excel_response = client.get(app_origin + prefix + "/results.xlsx")
        assert excel_response.status_code == 200
        wb = load_workbook(BytesIO(excel_response.content), data_only=True, rich_text=True)
        assert wb.sheetnames == ["Rank list", "Overall RWL", "Item analysis", "Rank list summary", "Result sheet"]
        excel_rows = list(wb["Rank list"].values)
        summary = wb["Rank list summary"]
        summary_rows = list(summary.values)
        assert wb.active == summary
        assert summary.freeze_panes == "D2" and summary.auto_filter.ref == "A1:O4"
        assert summary_rows[0] == ("Rank", "Roll No", "Name", "Class", "Section", "Score", "R", "W", "L", "TOT",
                                   "PHY - R/W/L", "PHY", "CHE - R/W/L", "CHE", "Student scorecard")
        subject_counts = [("10 / 00 / 00", "10 / 00 / 00"), ("01 / 02 / 07", "00 / 00 / 10"),
                          ("00 / 00 / 10", "00 / 00 / 10")]
        subject_marks = [(40, 40), (2, 0), (0, 0)]
        result_sheet = wb["Result sheet"]
        assert result_sheet["A1"].value == "GYANA VIKASH ENTRANCE DIVISION"
        assert result_sheet["A2"].value == f"{exam.json()['name'].upper()} : 28.11.2026 RESULT"
        assert set(str(rng) for rng in result_sheet.merged_cells.ranges) == {"A1:F1", "A2:F2"}
        assert list(result_sheet.values)[2] == ("Roll No", "Name", "PHY\n40", "CHE\n40", "TOTAL\n80", "RANK")
        for i, (roll, name, _, _, expected) in enumerate(cases):
            assert csv_rows[i]["Roll No"] == roll
            assert float(csv_rows[i]["Score"]) == expected[-1]
            assert int(csv_rows[i]["Invalid"]) == expected[3]
            assert excel_rows[i + 1][1:3] == (roll, name)
            assert excel_rows[i + 1][5:10] == expected
            compact = summary_rows[i + 1]
            right, wrong, left, invalid, score = expected
            assert compact[:10] == (i + 1, roll, name, "12", "A", f"{score}/80", right, wrong + invalid, left, score)
            for counts, expected_counts in zip((compact[10], compact[12]), subject_counts[i]):
                assert str(counts) == expected_counts
                assert counts[1].font.b and counts[1].text == expected_counts.split(" / ")[1]
            assert (compact[11], compact[13]) == subject_marks[i]
            assert all(summary.cell(i + 2, col).font.bold for col in (8, 10, 12, 14))
            assert list(result_sheet.values)[i + 3] == (roll, name, *subject_marks[i], score, i + 1)
            scorecard_path = f"/exams/{exam_id}/scorecards/{report['results'][i]['sheet_id']}"
            assert summary[f"O{i + 2}"].hyperlink.target == app_origin + scorecard_path
            assert client.get("/api" + scorecard_path).status_code == 200
        assert len(list(wb["Item analysis"].values)) == 21
        if options == "1234":
            roll = cases[0][0]
            sample = client.post(prefix + "/sample-sheet", data={"roll": roll})
            assert sample.status_code == 200, sample.text
            image = client.get(prefix + f"/sheets/{sample.json()['id']}/image")
            assert image.status_code == 200
            filled = cv2.imdecode(np.frombuffer(image.content, dtype=np.uint8), cv2.IMREAD_COLOR)
            with SessionLocal() as db:
                layout = parse_layout(db.get(OmrLayout, layout_id).config_json)
            assert np.array_equal(filled, generate_studio_sheet(layout, roll, {int(q): a for q, a in key.items()}))
            detected = evaluate_image(filled, layout)
            assert detected["roll"] == roll and detected["answers"] == key
    finally:
        if exam_id is not None:
            client.delete(f"/api/exams/{exam_id}")
        for student_id in student_ids:
            client.delete(f"/api/students/{student_id}")
        client.delete(f"/api/layouts/{layout_id}")


@pytest.mark.parametrize(("date_cols", "grouped", "expected_date"), [
    (6, True, "281126"), (6, False, "281126"), (8, False, "28112026"),
])
def test_styled_prefilled_pdf_regenerates_sheet_at_saved_size_without_thumbnail(date_cols, grouped, expected_date):
    client = TestClient(app)
    batch = uuid4().hex[:8]
    blocks = [
        dict(id="roll", blockId="roll", label="Roll", dbColumnBinding="candidates.roll_number",
             blockType="GRID_DIGIT", col0=3, row0=3, cols=8, rows=10),
        dict(id="calendar", blockId="calendar", label="Date", dbColumnBinding="exams.exam_date",
             blockType="GRID_DATE", col0=14, row0=3, cols=date_cols, rows=10),
        dict(id="q1", blockId="q1", label="Questions 1–10", dbColumnBinding="responses.q1",
             blockType="GRID_MCQ", col0=3, row0=15, cols=5, rows=10, options="1234", startQ=1, endQ=10),
    ]
    if grouped:
        blocks[0].update(offsetXMm=0.65, offsetYMm=0.35, labelAlign="right",
                         presentation={"frame": True, "headingSpacingMm": 1})
        blocks[1].update(dateGrouped=True, offsetXMm=-0.8, offsetYMm=1.5,
                         presentation={"frame": True, "showHeading": False})
        blocks[2].update(offsetXMm=1.4, offsetYMm=-0.7,
                         presentation={"frame": True, "showHeading": False, "headingSpacingMm": 1})
    config = {"typography": {"labelFont": "serif", "labelSizeMm": 2.4, "questionNumberDigits": 3}}
    if grouped:
        config["typography"]["labelAlign"] = "center"
        config["typography"]["questionNumberOffsetMm"] = 2.5
        config["decorations"] = {"questionBands": True, "digitBands": True, "digitBoxes": True,
                                 "digitBoxWidthMm": 4.7, "digitBoxHeightMm": 4.2,
                                 "questionNumberLabel": "Q No.", "responseLabel": "Response",
                                 "shadingColor": "#0044aa", "shadingTransparencyPct": 50}
    ok, white_thumbnail = cv2.imencode(".jpg", np.full((32, 24, 3), 255, dtype=np.uint8))
    assert ok
    response = client.post("/api/layouts/studio", json={
        "name": batch, "total_questions": 10, "options": "1234", "blocks": blocks,
        "config": config,
        "geometry": {"pageWidthMm": 212, "pageHeightMm": 300},
        "thumbnail_base64": base64.b64encode(white_thumbnail).decode(),
    })
    assert response.status_code == 200, response.text
    layout_id = response.json()["id"]
    student_id = exam_id = None
    roll = "00816429"
    try:
        person = client.post("/api/students", json={"name": "Prefill student", "roll_no": roll, "session": batch})
        assert person.status_code == 200, person.text
        student_id = person.json()["id"]
        response = client.post("/api/exams", json={
            "name": batch, "exam_date": "2026-11-28", "layout_id": layout_id, "batch": batch,
        })
        assert response.status_code == 200, response.text
        exam_id = response.json()["id"]
        images = []
        for route in (f"/api/layouts/{layout_id}/blank-sheet.pdf", f"/api/exams/{exam_id}/prefilled-omr"):
            pdf_response = client.get(route)
            assert pdf_response.status_code == 200, pdf_response.text
            with closing(pdfium.PdfDocument(pdf_response.content)) as document:
                assert len(document) == 1
                with closing(document[0]) as page:
                    assert page.get_size() == pytest.approx((212 * 72 / 25.4, 300 * 72 / 25.4), abs=0.01)
                    with closing(page.render(scale=200 / 72)) as bitmap:
                        images.append(cv2.cvtColor(np.array(bitmap.to_pil().convert("RGB")), cv2.COLOR_RGB2BGR))
        with SessionLocal() as db:
            layout = parse_layout(db.get(OmrLayout, layout_id).config_json)
        assert layout["studio_config"]["typography"]["questionNumberDigits"] == 3
        assert layout["studio_config"].get("decorations") == config.get("decorations")
        assert layout["date"]["cols"] == date_cols
        assert len(layout["date"]["bubbles"]) == 10 * date_cols
        geom = _geo(layout)
        offsets = [0, 1, 3, 4, 6, 7] if grouped else range(date_cols)
        dx, dy = (-0.8, 1.5) if grouped else (0, 0)
        assert [b["x"] for b in layout["date"]["bubbles"][::10]] == pytest.approx([
            (_cell_center(14 + offset, 3, geom)[0] + dx) / geom["pageWidthMm"] for offset in offsets
        ])
        if grouped:
            h, w = images[0].shape[:2]
            assert [b["presentation"] for b in layout["studio_blocks"]] == [b["presentation"] for b in blocks]
            x, y = _cell_origin(4, 20, geom)
            px = round((x + 1.4 + 0.6) / geom["pageWidthMm"] * w)
            py = round((y - 0.7 + 1.1) / geom["pageHeightMm"] * h)
            for image in images:
                assert image[py, px].tolist() == pytest.approx([250, 245, 241], abs=3)
            for gap in (2, 5):
                x, y = _cell_center(14 + gap, 3, geom)
                px = round((x + dx) / geom["pageWidthMm"] * w)
                py = round((y + dy) / geom["pageHeightMm"] * h)
                assert np.all(images[0][py - 5:py + 6, px - 5:px + 6] == 255)
        detected = evaluate_image(images[1], layout)
        assert detected["roll"] == roll
        assert "".join(col["digit"] for col in read_digit_grid_columns(detected["aligned"], layout["date"])) == expected_date
        assert detected["answers"] == {str(question): "" for question in range(1, 11)}
        for field in ("name_text", "date_text"):
            h, w = images[0].shape[:2]
            x, y = round(layout[field]["x"] * w), round(layout[field]["y"] * h)
            field_region = np.s_[y - 19:y + 3, x:x + 155, 0]
            assert np.count_nonzero(images[0][field_region] < 128) < np.count_nonzero(images[1][field_region] < 128)
    finally:
        if exam_id is not None:
            client.delete(f"/api/exams/{exam_id}")
        if student_id is not None:
            client.delete(f"/api/students/{student_id}")
        client.delete(f"/api/layouts/{layout_id}")
