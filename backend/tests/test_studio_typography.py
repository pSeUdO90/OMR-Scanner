import json
from contextlib import closing
from copy import deepcopy
from uuid import uuid4

import numpy as np
import pypdfium2
import pytest

from app.exam_validation import parse_key_text, validate_key
from app.main import app
from app.omr import studio_render, studio_typography
from app.omr.generator import generate_sheet
from app.omr.processor import evaluate_image, parse_layout
from app.omr.studio_json import studio_payload_from_json
from app.omr.studio_typography import studio_pillow_font
from app.omr.studio_validation import studio_layout_problems
from conftest import TestClient


TYPOGRAPHY = {"questionFont": "mono", "questionSizeMm": 3.2, "labelFont": "serif", "labelSizeMm": 3.3}
FACE_TYPOGRAPHY = {
    **TYPOGRAPHY,
    "questionFont": "switzerland",
    "questionStyle": "bold",
    "labelFont": "georgia",
    "labelStyle": "italic",
    "questionNumberOffsetMm": 4.5,
}


def _layout(options="1234"):
    return {
        "studio": True,
        "designed": True,
        "total_questions": 10,
        "options": options,
        "studio_config": {"title": "Gyana OMR", "optionSet": options, "questionCount": 10},
        "studio_geometry": {},
        "studio_blocks": [
            {"blockId": "roll", "blockType": "GRID_DIGIT", "label": "Roll", "rows": 10, "cols": 4,
             "col0": 3, "row0": 3},
            {"blockId": "answers", "blockType": "GRID_MCQ", "label": "Questions", "rows": 10,
             "cols": len(options) + 1, "col0": 3, "row0": 15, "options": options, "startQ": 1, "endQ": 10},
        ],
    }


def _styled_layout(*, faces=False):
    layout = _layout()
    layout["studio_config"]["typography"] = (FACE_TYPOGRAPHY if faces else TYPOGRAPHY).copy()
    layout["studio_blocks"][1].update(labelFont="sans", labelSizeMm=4.4)
    if faces:
        layout["studio_blocks"][1].update(labelFont="calibri", labelStyle="bold-italic")
    return layout


def test_studio_font_sizes_and_overrides_leave_scan_targets_and_bubbles_unchanged(monkeypatch):
    legacy, custom = _layout(), _styled_layout()
    font_requests = []

    def font(family, pixels):
        font_requests.append((family, pixels))
        return studio_pillow_font(family, pixels)

    monkeypatch.setattr(studio_render, "studio_pillow_font", font)
    blank = studio_render.generate_studio_sheet(legacy)
    assert font_requests == []
    legacy["studio_config"]["typography"] = {}
    assert np.array_equal(blank, studio_render.generate_studio_sheet(legacy))
    assert font_requests == []

    assert studio_layout_problems(custom, 10) == []
    styled = studio_render.generate_studio_sheet(custom)
    px = studio_render._px
    assert set(font_requests) == {
        ("mono", px(3.2)),        # Question numbers
        ("sans", px(4.4)),        # Overridden MCQ heading
        ("serif", px(3.3)),       # Roll heading
        ("serif", px(1.8 * 1.5)), # Column/option captions
        ("serif", px(4.2 * 1.5)), # Title
    }
    assert not np.array_equal(blank, styled)

    old_scan = parse_layout(json.dumps(legacy))
    new_scan = parse_layout(json.dumps(custom))
    assert old_scan["questions"] == new_scan["questions"]
    assert old_scan["roll"] == new_scan["roll"]
    for bubble in old_scan["roll"]["bubbles"] + [choice for q in old_scan["questions"] for choice in q["options"]]:
        h, w = blank.shape[:2]
        x, y = round(bubble["x"] * w), round(bubble["y"] * h)
        r = round(bubble["r"] * w)
        crop = np.s_[y - r : y + r + 1, x - r : x + r + 1]
        assert np.array_equal(blank[crop], styled[crop])
    assert np.array_equal(blank[:110, :110], styled[:110, :110])  # top-left fiducial


def test_studio_renders_real_face_requests_and_overrides_only_headings(monkeypatch):
    layout = _styled_layout(faces=True)
    layout["studio_blocks"][0].update(labelFont="verdana", labelStyle="regular")
    font_requests = []

    def font(family, pixels, face="regular"):
        font_requests.append((family, pixels, face))
        return studio_pillow_font(family, pixels, face)

    monkeypatch.setattr(studio_render, "studio_pillow_font", font)
    assert studio_layout_problems(layout, 10) == []
    studio_render.generate_studio_sheet(layout)
    px = studio_render._px
    assert set(font_requests) == {
        ("switzerland", px(3.2), "bold"),       # Question numbers
        ("calibri", px(4.4), "bold-italic"),    # MCQ heading
        ("verdana", px(3.3), "regular"),        # Roll heading, explicitly cancels italic
        ("georgia", px(1.8 * 1.5), "italic"),   # Column/option captions
        ("georgia", px(4.2 * 1.5), "italic"),   # Title
    }


def test_studio_number_padding_renders_leading_zeroes_without_moving_targets(monkeypatch):
    layout = _layout()
    before = parse_layout(json.dumps(layout))
    labels = []
    put = studio_render._StudioText.put

    def record(self, value, *args, **kwargs):
        if kwargs.get("question"):
            labels.append(value)
        return put(self, value, *args, **kwargs)

    monkeypatch.setattr(studio_render._StudioText, "put", record)
    for digits in (2, 3):
        layout["studio_config"]["typography"] = {"questionNumberDigits": digits}
        assert studio_layout_problems(layout, 10) == []
        studio_render.generate_studio_sheet(layout)
        assert labels == [str(q).zfill(digits) for q in range(1, 11)]
        labels.clear()
        assert parse_layout(json.dumps(layout))["questions"] == before["questions"]
    assert studio_typography.printed_question_number(101, {"questionNumberDigits": 2}) == "101"
    layout["studio_config"]["typography"]["questionNumberDigits"] = "3"
    assert any(p["code"] == "typography" for p in studio_layout_problems(layout, 10))


def test_grouped_date_mapping_reopens_with_six_digits_and_eight_cells():
    payload = studio_payload_from_json({
        "documentMetadata": {"pageSize": {"widthMm": 210, "heightMm": 297},
                             "grid": {"cellWidthMm": 6, "cellHeightMm": 6, "originXMm": 0, "originYMm": 0}},
        "dataBlocks": [{"blockType": "GRID_DATE", "blockId": "date", "dateGrouped": True,
                        "boundsRelative": {"xPct": 24 / 210 * 100, "yPct": 24 / 297 * 100,
                                           "widthPct": 48 / 210 * 100, "heightPct": 60 / 297 * 100},
                        "dimensions": {"cols": 6, "rows": 10}}],
    })
    block, = payload.blocks
    assert (block["cols"], block["rows"], block["col0"], block["dateGrouped"]) == (6, 10, 4, True)
    config = {"studio_geometry": payload.geometry, "studio_blocks": [block]}
    assert studio_layout_problems(config) == []
    block["col0"] = payload.geometry["gridCols"] - 7
    assert any(p["code"] == "block_geometry" for p in studio_layout_problems(config))


@pytest.mark.parametrize("offset_mm", [-2, 8])
@pytest.mark.parametrize("face", [None, "bold-italic"])
def test_question_number_offset_only_translates_question_glyphs(offset_mm, face):
    layout = _layout()
    typography = {"questionStyle": face} if face else {}
    layout["studio_config"]["typography"] = typography
    baseline = studio_render.generate_studio_sheet(layout)
    base_scan = parse_layout(json.dumps(layout))
    typography["questionNumberOffsetMm"] = 0
    assert np.array_equal(studio_render.generate_studio_sheet(layout), baseline)
    typography["questionNumberOffsetMm"] = offset_mm
    assert studio_layout_problems(layout, 10) == []
    shifted = studio_render.generate_studio_sheet(layout)
    shifted_scan = parse_layout(json.dumps(layout))
    assert shifted_scan["questions"] == base_scan["questions"]
    assert shifted_scan["roll"] == base_scan["roll"]

    remaining_changes = np.any(shifted != baseline, axis=2)
    block = layout["studio_blocks"][1]
    geometry = studio_render._geo(layout)
    design = studio_render._block_decoration_layout(block, geometry, typography, {})
    assert (design.question_number_shift > 0) == (offset_mm < 0)
    px = studio_render._px
    for row in range(block["rows"]):
        x, y = studio_render._cell_center(block["col0"], block["row0"] + row, geometry)
        divider_left = x + geometry["cellWidthMm"] / 2 - studio_render.RESPONSE_DIVIDER_MM
        region = np.s_[px(y - 2.5) : px(y + 2.5), px(x - 11) : px(divider_left)]
        base_y, base_x = np.where(baseline[region][:, :, 0] < 128)
        shifted_y, shifted_x = np.where(shifted[region][:, :, 0] < 128)
        assert base_x.size > 0
        assert np.array_equal(shifted_y, base_y)
        assert np.array_equal(shifted_x, base_x + px(x - offset_mm - design.question_number_shift) - px(x))
        remaining_changes[region] = False
    # No other ink moved, including outlines, light option watermarks and timing marks.
    assert not remaining_changes.any()


@pytest.mark.parametrize(
    "family,face,requested,fallback",
    [
        ("switzerland", "regular", "Switzerland", "arial.ttf"),
        ("switzerland", "bold-italic", "Switzerland-BoldItalic", "LiberationSans-BoldItalic.ttf"),
        ("georgia", "italic", "georgiai.ttf", "LiberationSerif-Italic.ttf"),
        ("verdana", "bold", "verdanab.ttf", "DejaVuSans-Bold.ttf"),
        ("calibri", "bold-italic", "calibriz.ttf", "arialbi.ttf"),
    ],
)
def test_studio_font_loader_prefers_requested_local_face_and_falls_back_in_same_style(
    monkeypatch, family, face, requested, fallback,
):
    monkeypatch.setattr(studio_typography, "installed_switzerland_face", lambda _: None)
    monkeypatch.setattr(studio_typography, "_local_font_paths", lambda filename: iter((filename,)))
    calls = []
    loaded_face = object()

    def fake_truetype(filename, pixels):
        calls.append((filename, pixels))
        if filename == available:
            return loaded_face
        raise OSError("face not installed")

    monkeypatch.setattr(studio_typography.ImageFont, "truetype", fake_truetype)
    try:
        for available in (requested, fallback):
            studio_pillow_font.cache_clear()
            calls.clear()
            assert studio_pillow_font(family, 20, face) is loaded_face
            assert calls[0] == (requested, 20)
            assert calls[-1] == (available, 20)
    finally:
        studio_pillow_font.cache_clear()


@pytest.mark.parametrize(
    "style,field",
    [
        (None, "object"),
        ({"questionFont": "C:/Windows/Fonts/arial.ttf"}, "questionFont"),
        ({"labelFont": []}, "labelFont"),
        ({"questionSizeMm": "2.2"}, "questionSizeMm"),
        ({"questionSizeMm": True}, "questionSizeMm"),
        ({"questionSizeMm": float("nan")}, "questionSizeMm"),
        ({"labelSizeMm": float("inf")}, "labelSizeMm"),
        ({"labelSizeMm": 8.01}, "labelSizeMm"),
        ({"questionStyle": "oblique"}, "questionStyle"),
        ({"labelStyle": []}, "labelStyle"),
        ({"labelStyle": None}, "labelStyle"),
        *[({"questionNumberOffsetMm": value}, "questionNumberOffsetMm")
          for value in (-2.01, 8.01, "4", True, None, float("nan"), float("inf"))],
    ],
)
def test_invalid_studio_typography_is_rejected(style, field):
    layout = _layout()
    layout["studio_config"]["typography"] = style
    assert any(p["code"] == "typography" and field in p["message"] for p in studio_layout_problems(layout, 10))


def test_block_typography_is_optional_and_validated():
    layout = _layout()
    layout["studio_config"]["typography"] = {"questionSizeMm": 0.8, "labelSizeMm": 8}
    layout["studio_blocks"][1].update(labelSizeMm=0.8, labelStyle="bold-italic")
    assert studio_layout_problems(layout, 10) == []
    layout["studio_blocks"][1].update(labelFont="custom", labelSizeMm=0.79, labelStyle="strong")
    messages = [p["message"] for p in studio_layout_problems(layout, 10) if p["code"] == "typography"]
    assert len(messages) == 3
    assert all("Questions" in message for message in messages)
    assert any("labelStyle" in message for message in messages)


def _mapping_document(count=4):
    return {
        "documentMetadata": {},
        "dataBlocks": [{
            "blockId": "answers",
            "blockType": "GRID_MCQ",
            "dimensions": {"rows": 10, "cols": count},
            "boundsRelative": {"xPct": 10, "yPct": 37, "widthPct": 16, "heightPct": 22},
        }],
    }


@pytest.mark.parametrize("source", ["top", "config", "block", "targets", "legacy", "custom"])
def test_mapping_only_import_preserves_explicit_labels(source):
    mapping = _mapping_document(count=5 if source == "legacy" else 4)
    block = mapping["dataBlocks"][0]
    options = "1234"
    if source == "top":
        mapping["options"] = options
    elif source == "config":
        mapping["config"] = {"optionSet": options, "typography": FACE_TYPOGRAPHY}
    elif source == "block":
        block.update(headers=list(options), labelFont="mono", labelSizeMm=2.8, labelStyle="bold-italic")
    elif source == "targets":
        block["targets"] = [
            {"gridPosition": {"row": row, "col": col}, "value": col}
            for row in (2, 1) for col in (3, 4, 1, 2)
        ]
    elif source == "legacy":
        options = "ABCDE"
    else:
        options = "DCFA"
        block["optionLabels"] = list(options)

    payload = studio_payload_from_json(mapping)
    assert payload.options == payload.config["optionSet"] == payload.blocks[0]["options"] == options
    if source == "config":
        assert payload.config["typography"] == FACE_TYPOGRAPHY
    if source == "block":
        assert payload.blocks[0]["labelFont"] == "mono"
        assert payload.blocks[0]["labelSizeMm"] == 2.8
        assert payload.blocks[0]["labelStyle"] == "bold-italic"


@pytest.mark.parametrize("invalid", ["4321", "123", "1235", "A234", "ABBA"])
def test_invalid_option_labels_fail_validation(invalid):
    layout = _layout(invalid)
    assert any(p["code"] == "question_geometry" for p in studio_layout_problems(layout, 10))


@pytest.mark.parametrize("options", ["1234", "ABCDE", "DBFA"])
def test_snapshot_does_not_replace_top_level_labels_with_defaults(options):
    layout = _layout(options)
    del layout["studio_config"]["optionSet"]
    del layout["studio_blocks"][1]["options"]
    payload = studio_payload_from_json({"layout": layout})
    assert payload.options == payload.config["optionSet"] == options


def test_studio_numeric_answers_and_roll_read_back_from_styled_exam_sheet():
    layout = _styled_layout(faces=True)
    # Verify a config-only optionSet also supplies the rendered/scanned headers.
    del layout["studio_blocks"][1]["options"]
    layout = parse_layout(json.dumps(layout))
    answers = {i: "1234"[(i - 1) % 4] for i in range(1, 11)}
    for question in layout["questions"]:
        assert "".join(option["label"] for option in question["options"]) == "1234"
    image = generate_sheet(layout, "0427", answers)
    assert np.array_equal(image, studio_render.generate_studio_sheet(layout, "0427", answers))
    read = evaluate_image(image, layout)
    assert read["roll"] == "0427"
    assert read["answers"] == {str(question): answer for question, answer in answers.items()}
    key = parse_key_text("1234123412", "1234")
    payload = studio_payload_from_json(layout)
    assert validate_key(key, payload, complete=True) == read["answers"]


def test_import_persists_style_and_numeric_labels_for_blank_pdf():
    client = TestClient(app)
    layout = _styled_layout(faces=True)
    layout["studio_config"]["title"] = f"Typography {uuid4().hex[:8]}"
    snapshot = {
        "config": layout["studio_config"],
        "geometry": layout["studio_geometry"],
        "blocks": layout["studio_blocks"],
    }
    result = client.post(
        "/api/layouts/studio/import",
        files={"file": ("typography.json", json.dumps(snapshot), "application/json")},
    )
    assert result.status_code == 200, result.text
    row_id = result.json()["id"]
    try:
        saved = client.get(f"/api/layouts/{row_id}").json()
        assert saved["options"] == "1234"
        assert saved["studio_config"]["typography"] == FACE_TYPOGRAPHY
        assert saved["studio_blocks"] == layout["studio_blocks"]
        response = client.get(f"/api/layouts/{row_id}/blank-sheet.pdf")
        assert response.status_code == 200, response.text
        with closing(pypdfium2.PdfDocument(response.content)) as pdf:
            assert len(pdf) == 1
            with closing(pdf[0]) as page:
                assert page.get_size() == pytest.approx((210 * 72 / 25.4, 297 * 72 / 25.4), abs=0.01)
                with closing(page.render(scale=200 / 72)) as bitmap:
                    printed = np.array(bitmap.to_pil())
        expected = studio_render.generate_studio_sheet(layout)
        legacy = deepcopy(layout)
        del legacy["studio_config"]["typography"]
        title = np.s_[:105, 350:1300, 0]
        expected_ink = np.count_nonzero(expected[title] < 128)
        legacy_ink = np.count_nonzero(studio_render.generate_studio_sheet(legacy)[title] < 128)
        printed_ink = np.count_nonzero(printed[title] < 128)
        assert legacy_ink < printed_ink
        assert printed_ink == pytest.approx(expected_ink, rel=0.2)
    finally:
        client.delete(f"/api/layouts/{row_id}")
