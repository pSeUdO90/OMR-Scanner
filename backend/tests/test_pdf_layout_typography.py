import json
from datetime import date
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np
import pypdfium2 as pdfium
import pytest

from conftest import TestClient
from app.database import SessionLocal
from app.main import app
from app.models import ExamSheet
from app.omr.pdf_layout import DPI, _layout_font, config_from_pdf_project, generate_pdf_layout_sheet


def project():
    p = json.loads((Path(__file__).parent / "fixtures/pdf_project.json").read_text(encoding="utf-8"))
    p["title"] = f"Measured typography {uuid4().hex[:8]}"
    return p


def test_native_typography_changes_text_without_moving_targets():
    p = project()
    p["texts"] = [{"id": "test", "text": "Test 1234\nABC", "x": 85, "y": 17,
                   "size": 4, "width": 13, "bold": True}]
    old = config_from_pdf_project(p)
    original = generate_pdf_layout_sheet(old)
    p["typography"] = {"questionFont": "sans", "labelFont": "sans"}
    assert np.array_equal(generate_pdf_layout_sheet(config_from_pdf_project(p)), original)

    p["typography"] = {"questionFont": "georgia", "questionSizeMm": 3.5, "questionStyle": "italic",
                       "labelFont": "verdana", "labelSizeMm": 2.7, "labelStyle": "bold-italic"}
    p["texts"][0].update(font="calibri", style="italic")
    cfg = config_from_pdf_project(p)
    result = generate_pdf_layout_sheet(cfg)
    assert cfg["questions"] == old["questions"]
    assert cfg["roll"] == old["roll"]
    scale = DPI / 25.4

    def region(image, x0, y0, x1, y1):
        x0, y0, x1, y1 = [round(n * scale) for n in (x0, y0, x1, y1)]
        return image[y0:y1, x0:x1]

    assert not np.array_equal(region(result, 84, 10, 100, 25), region(original, 84, 10, 100, 25))
    b = next(b for b in p["blocks"] if b["kind"] == "mcq")
    x, y = b["x"], b["y"]
    assert not np.array_equal(region(result, x - 10, y - 4, x - 3.8, y + 2),
                              region(original, x - 10, y - 4, x - 3.8, y + 2))
    assert not np.array_equal(region(result, x - 2, y - 8, x + 3, y - 3.8),
                              region(original, x - 2, y - 8, x + 3, y - 3.8))
    assert np.array_equal(region(result, x - 2, y - 2, x + 2, y + 2),
                          region(original, x - 2, y - 2, x + 2, y + 2))


@pytest.mark.parametrize("family", ["sans", "serif", "mono", "switzerland", "georgia", "verdana", "calibri"])
def test_native_font_family_has_four_distinct_faces(family):
    styles = ("regular", "bold", "italic", "bold-italic")
    masks = [bytes(_layout_font(family, 32, style).getmask("Sphinx 1234")) for style in styles]
    assert len(set(masks)) == len(styles)


def test_native_text_style_takes_precedence_over_legacy_weight():
    p = project()
    p["texts"] = [{"id": "test", "text": "Test 1234", "x": 85, "y": 17,
                   "size": 4, "width": 13, "bold": True}]

    def render():
        return generate_pdf_layout_sheet(config_from_pdf_project(p))

    old_bold = render()
    t = p["texts"][0]
    t["style"] = "bold"
    t["bold"] = False
    assert np.array_equal(render(), old_bold)
    t["style"] = "regular"
    old_regular = render()
    t["bold"] = True
    assert np.array_equal(render(), old_regular)
    del t["bold"]
    t["style"] = "bold-italic"
    assert not np.array_equal(render(), old_bold)


def test_signed_native_question_offset_moves_only_number_ink():
    p = project()
    p["typography"] = {"questionFont": "switzerland", "questionStyle": "italic"}
    b = next(b for b in p["blocks"] if b["kind"] == "mcq")
    old = config_from_pdf_project(p)
    original = generate_pdf_layout_sheet(old)
    scale = DPI / 25.4
    x0, x1 = [round(x * scale) for x in (b["x"] - 13, b["x"] - b["bubbleWidth"] / 2)]
    y0, y1 = [round(y * scale) for y in (b["y"] - 1.8, b["y"] + 1.8)]
    original_label_x = np.where(original[y0:y1, x0:x1, 0] < 128)[1].min()
    for offset in (3.81, -1.27):
        p["typography"]["questionNumberOffsetMm"] = offset
        cfg = config_from_pdf_project(p)
        assert cfg["questions"] == old["questions"]
        assert cfg["roll"] == old["roll"]
        result = generate_pdf_layout_sheet(cfg)
        label_x = np.where(result[y0:y1, x0:x1, 0] < 128)[1].min()
        assert label_x - original_label_x == pytest.approx(-offset * scale, abs=1)
        diff = np.any(original != result, axis=2)
        assert diff.any()
        for answer in (block for block in p["blocks"] if block["kind"] == "mcq"):
            # Only the strip left of the first bubble, alongside the number rows, may differ.
            left, right = [round(x * scale) for x in (answer["x"] - 15, answer["x"] - answer["bubbleWidth"] / 2)]
            top = round((answer["y"] - 2) * scale)
            bottom = round((answer["y"] + answer["rowOffsets"][-1] + 2) * scale)
            diff[top:bottom, left:right] = False
        assert not diff.any()


def test_native_question_padding_changes_only_printed_numbers():
    p = project()
    before = config_from_pdf_project(p)
    original = generate_pdf_layout_sheet(before)
    b = next(b for b in p["blocks"] if b["kind"] == "mcq")
    scale = DPI / 25.4
    x0, x1 = [round(x * scale) for x in (b["x"] - 13, b["x"] - b["bubbleWidth"] / 2)]
    y0, y1 = [round(y * scale) for y in (b["y"] - 1.8, b["y"] + 1.8)]
    left = []
    for digits in (2, 3):
        p["typography"] = {"questionNumberDigits": digits}
        config = config_from_pdf_project(p)
        assert config["questions"] == before["questions"]
        assert config["roll"] == before["roll"]
        printed = generate_pdf_layout_sheet(config)
        left.append(np.where(printed[y0:y1, x0:x1, 0] < 128)[1].min())
        assert not np.array_equal(printed, original)
    assert left[1] < left[0]


@pytest.mark.parametrize("value", [
    {"labelFont": "../fonts/a.ttf"}, {"questionFont": ["serif"]},
    {"questionSizeMm": True}, {"labelSizeMm": float("inf")}, {"questionSizeMm": 8.1}, None,
    {"questionStyle": "oblique"}, {"labelStyle": ["bold"]}, {"questionNumberOffsetMm": -2.01},
    {"questionNumberOffsetMm": 8.01}, {"questionNumberOffsetMm": True},
    {"questionNumberOffsetMm": float("inf")}, {"questionNumberOffsetMm": "2"},
    {"questionNumberDigits": "3"}, {"questionNumberDigits": 2.5}, {"questionNumberDigits": 4},
])
def test_native_typography_rejects_bad_settings(value):
    p = project()
    p["typography"] = value
    with pytest.raises(ValueError):
        config_from_pdf_project(p)


def test_native_rejects_unknown_text_font():
    p = project()
    p["texts"][0]["font"] = "../fonts/a.ttf"
    with pytest.raises(ValueError, match="font family"):
        config_from_pdf_project(p)


def test_native_rejects_unknown_text_style():
    p = project()
    p["texts"][0]["style"] = "oblique"
    with pytest.raises(ValueError, match="font style"):
        config_from_pdf_project(p)


@pytest.mark.parametrize("options", ["4321", "12CD", "ABBA"])
def test_native_rejects_ambiguous_option_sets(options):
    p = project()
    for b in p["blocks"]:
        if b["kind"] == "mcq":
            b["options"] = options
    with pytest.raises(ValueError, match="Answer blocks"):
        config_from_pdf_project(p)


@pytest.mark.parametrize("options", ["FADB", "ABCED", "FEDCBA"])
def test_native_keeps_custom_letter_orders(options):
    p = project()
    for b in p["blocks"]:
        if b["kind"] == "mcq":
            # Fit up to six options within the original grid's footprint.
            b["cols"] = len(options)
            b["bubbleWidth"] = 2
            b["colOffsets"] = [c * 3 for c in range(len(options))]
            b["pitchX"] = 3
            b["options"] = options
    cfg = config_from_pdf_project(p)
    assert cfg["options"] == options
    assert [b["label"] for b in cfg["questions"][0]["options"]] == list(options)


def test_saved_numeric_pdf_print_is_read_reviewed_and_scored():
    client = TestClient(app)
    p = project()
    p["typography"] = {"questionFont": "switzerland", "questionSizeMm": 2.3, "questionStyle": "bold-italic",
                       "labelFont": "georgia", "labelSizeMm": 2.2, "labelStyle": "italic",
                       "questionNumberOffsetMm": 2.5}
    p["texts"][0]["font"] = "sans"
    p["texts"][0]["size"] = 3.4
    p["texts"][0]["style"] = "bold-italic"
    for b in p["blocks"]:
        if b["kind"] == "mcq":
            b["options"] = "1234"
    saved = client.post("/api/layouts/pdf", json={"project": p})
    assert saved.status_code == 200, saved.text
    layout_id = saved.json()["id"]
    assert saved.json()["options"] == "1234"
    route = f"/api/layouts/{layout_id}"
    reopened = client.get(route + "/pdf-project").json()["project"]
    assert reopened["typography"] == p["typography"]
    assert reopened["texts"][0] == p["texts"][0]
    assert reopened["blocks"] == p["blocks"]

    exam = client.post("/api/exams", json={"name": p["title"], "exam_date": date.today().isoformat(),
                                         "exam_type": "Mock", "layout_id": layout_id})
    assert exam.status_code == 200, exam.text
    prefix = f"/api/exams/{exam.json()['id']}"
    key = "1234" * 45
    key_result = client.put(prefix + "/answer-key", json={"key_string": key})
    assert key_result.status_code == 200, key_result.text

    print_pdf = client.get(route + "/blank-sheet.pdf")
    assert print_pdf.status_code == 200, print_pdf.text
    pdf = pdfium.PdfDocument(print_pdf.content)
    page = pdf[0]
    image = cv2.cvtColor(np.array(page.render(scale=DPI/72).to_pil().convert("RGB")), cv2.COLOR_RGB2BGR)
    page.close()
    pdf.close()
    answer_block = next(b for b in reopened["blocks"] if b["enabled"] and b["kind"] == "mcq")
    scale = DPI / 25.4
    for offset in answer_block["colOffsets"]:
        x, y = round((answer_block["x"] + offset) * scale), round(answer_block["y"] * scale)
        assert 145 < image[y - 4:y + 5, x - 4:x + 5, 0].min() < 235
    digit_block = next(b for b in reopened["blocks"] if b["enabled"] and b["kind"] == "digit")
    for offset in digit_block["rowOffsets"]:
        x, y = round(digit_block["x"] * scale), round((digit_block["y"] + offset) * scale)
        assert 145 < image[y - 4:y + 5, x - 4:x + 5, 0].min() < 235

    # Fill the published geometry independently of the parser and sample generator.
    marks = {i: value for i, value in enumerate(key, start=1)}
    marks.update({1: "2", 2: "13", 3: ""})
    roll = "8" + str(int(uuid4().hex[:8], 16) % 10_000_000).zfill(7)
    for b in reopened["blocks"]:
        if not b["enabled"] or b["kind"] not in {"mcq", "digit"}:
            continue
        for r in range(b["rows"]):
            for c in range(b["cols"]):
                fill = (b["options"][c] in marks[b["firstQuestion"] + r] if b["kind"] == "mcq"
                        else b["rowLabels"][r] == roll[c])
                if fill:
                    x = round((b["x"] + b["colOffsets"][c]) * scale)
                    y = round((b["y"] + b["rowOffsets"][r]) * scale)
                    radii = round(b["bubbleWidth"]*.36*scale), round(b["bubbleHeight"]*.36*scale)
                    cv2.ellipse(image, (x, y), radii, 0, 0, 360, (0, 0, 0), -1)
    ok, encoded = cv2.imencode(".png", image)
    assert ok
    uploaded = client.post(prefix + "/sheets", files=[("files", ("numeric.png", encoded.tobytes(), "image/png"))])
    assert uploaded.status_code == 200, uploaded.text
    sheet_id = uploaded.json()[0]["id"]
    sheet_url = prefix + f"/sheets/{sheet_id}"
    evaluation = client.post(prefix + "/evaluate")
    assert evaluation.json() == {"evaluated": 1, "errors": []}, evaluation.text
    pending = client.get(prefix + "/sheets").json()[0]
    assert pending["status"] == "unmatched" and pending["detected_roll"] == roll
    assert client.get(sheet_url + "/image", params={"original": "false"}).status_code == 200
    student = client.post("/api/students", json={"name": "Numeric layout test", "roll_no": roll})
    assert student.status_code == 200, student.text
    reviewed = client.put(sheet_url + "/assign", json={"student_id": student.json()["id"]})
    assert reviewed.status_code == 200, reviewed.text
    row = reviewed.json()
    assert row["assigned_manually"] is True and row["status"] == "evaluated"
    assert [row[k] for k in ("right_count", "wrong_count", "invalid_count", "left_count", "raw_score")] == [177, 1, 1, 1, 706]
    with SessionLocal() as db:
        sheet = db.get(ExamSheet, sheet_id)
        expected = {str(q): value for q, value in marks.items()}
        expected["2"] = "MULTI"
        assert json.loads(sheet.answers_json) == expected

    assert client.delete(prefix).status_code == 200
    assert client.delete(route).status_code == 200
    assert client.delete(f"/api/students/{student.json()['id']}").status_code == 200
