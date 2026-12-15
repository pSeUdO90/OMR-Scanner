import json

import cv2
import numpy as np
import pytest

from app.omr import studio_render as render
from app.omr.processor import evaluate_image, parse_layout, read_digit_grid_columns
from app.omr.studio_json import studio_payload_from_json
from app.omr.studio_validation import studio_layout_problems


DECORATIONS = {
    "questionBands": True, "digitBands": True, "digitBoxes": True,
    "questionNumberLabel": "Q No.", "responseLabel": "Response",
}


def layout():
    return {
        "studio": True, "designed": True, "total_questions": 12, "options": "1234",
        "studio_config": {"title": "Decorated OMR", "optionSet": "1234", "questionCount": 12},
        "studio_geometry": {"cellWidthMm": 6, "cellHeightMm": 6.5},
        "studio_blocks": [
            {"blockId": "roll", "blockType": "GRID_DIGIT", "label": "Roll", "rows": 10, "cols": 4,
             "col0": 3, "row0": 4},
            {"blockId": "date", "blockType": "GRID_DATE", "label": "Date", "rows": 10, "cols": 6,
             "col0": 10, "row0": 4, "dateGrouped": True},
            {"blockId": "answers", "blockType": "GRID_MCQ", "label": "Questions", "rows": 12,
             "cols": 5, "col0": 3, "row0": 16, "options": "1234", "startQ": 1, "endQ": 12},
        ],
    }


def test_studio_decorations_print_and_do_not_change_scan_targets(monkeypatch):
    source = layout()
    before = parse_layout(json.dumps(source))
    calls = []
    put = render._StudioText.put

    def record(self, value, *args, **kwargs):
        if kwargs.get("use_font"):
            calls.append(value)
        return put(self, value, *args, **kwargs)

    monkeypatch.setattr(render._StudioText, "put", record)
    source["studio_config"]["decorations"] = DECORATIONS.copy()
    config = parse_layout(json.dumps(source))
    for key in ("roll", "date", "questions"):
        assert before[key] == config[key]
    assert studio_layout_problems(config, 12) == []
    blank = render.generate_studio_sheet(config)
    assert calls == ["Q No.", "Response"]
    g = render._geo(config)

    def at(x, y):
        return blank[render._px(y), render._px(x)].tolist()

    ox, oy = render._cell_origin(4, 16, g)
    for row in range(12):
        shaded = 5 <= row < 10
        assert at(ox + .4, oy + row * g["cellHeightMm"] + 1) == list(render.BAND_BGR if shaded else (255,) * 3)
    ox, oy = render._cell_origin(3, 4, g)
    for col in range(4):
        assert at(ox + col * g["cellWidthMm"] + .4, oy + 2) == list(render.BAND_BGR if col % 2 else (255,) * 3)
        # A visible outline centered above every digit column.
        center = ox + (col + .5) * g["cellWidthMm"]
        assert min(at(center, oy - render.DIGIT_BOX_GAP_MM - render._digit_box_size(g, DECORATIONS)[1])) < 170
    for gap in (2, 5):
        x, y = render._cell_center(10 + gap, 4, g)
        assert at(x, y) == [255] * 3

    blank_read = evaluate_image(blank, config)
    assert set(blank_read["answers"].values()) == {""}
    for key in ("roll", "date"):
        assert {c["status"] for c in read_digit_grid_columns(blank_read["aligned"], config[key])} == {"blank"}

    filled = render.generate_studio_sheet(config, "0123", {1: "2", 7: "4", 12: "3"}, exam_date="2026-03-26")
    # Handwriting inside the boxes does not participate in mark reading.
    cv2.putText(filled, "0123", (render._px(ox + .5), render._px(oy - .6)),
                cv2.FONT_HERSHEY_SIMPLEX, .55, (0, 0, 0), 2)
    detected = evaluate_image(filled, config)
    assert detected["roll"] == "0123"
    assert "".join(c["digit"] for c in read_digit_grid_columns(detected["aligned"], config["date"])) == "260326"
    assert {q: a for q, a in detected["answers"].items() if a} == {"1": "2", "7": "4", "12": "3"}
    assert not np.array_equal(blank, render.generate_studio_sheet(before))


def test_writing_boxes_need_space_above_blocks_and_settings_are_validated():
    config = layout()
    roll, date, answers = config["studio_blocks"]
    date.update(col0=roll["col0"], row0=roll["row0"] + roll["rows"])
    answers["col0"] = 16
    assert studio_layout_problems(config) == []
    config["studio_config"]["decorations"] = {"digitBoxes": True}
    assert "writing_boxes" in {p["code"] for p in studio_layout_problems(config)}
    config["studio_config"]["decorations"] = {"questionBands": "yes", "responseLabel": "Not\nsingle line"}
    assert {p["code"] for p in studio_layout_problems(config)} == {"decorations"}


def test_custom_writing_boxes_are_centered_and_leave_scan_coordinates_unchanged():
    source = layout()
    before = parse_layout(json.dumps(source))
    settings = {**DECORATIONS, "digitBoxWidthMm": 4, "digitBoxHeightMm": 5.2}
    source["studio_config"]["decorations"] = settings
    config = parse_layout(json.dumps(source))
    assert studio_layout_problems(config, 12) == []
    assert all(config[key] == before[key] for key in ("roll", "date", "questions"))
    g = render._geo(config)
    x, y = render._cell_origin(3, 4, g)
    box_top = y - render.DIGIT_BOX_GAP_MM - settings["digitBoxHeightMm"]
    inset = (g["cellWidthMm"] - settings["digitBoxWidthMm"]) / 2
    image = render.generate_studio_sheet(config)

    def at(x_mm, y_mm):
        return image[render._px(y_mm), render._px(x_mm), 1]

    assert at(x + g["cellWidthMm"] / 2, box_top) < 170
    assert at(x + inset, box_top + 2.6) < 170
    assert at(x + g["cellWidthMm"] - inset, box_top + 2.6) < 170
    assert at(x, box_top + 2.6) == 255
    assert at(x + g["cellWidthMm"], box_top + 2.6) == 255
    for bad in (7, "4", True, 0):
        settings["digitBoxWidthMm"] = bad
        assert "writing_box_size" in {p["code"] for p in studio_layout_problems(source, 12)}
    settings["digitBoxWidthMm"] = 4
    settings["digitBoxHeightMm"] = y
    assert "writing_boxes" in {p["code"] for p in studio_layout_problems(source, 12)}


def test_studio_alignment_and_offsets_follow_printed_blocks_without_moving_page_markers(monkeypatch):
    source = layout()
    before = parse_layout(json.dumps(source))
    old_image = render.generate_studio_sheet(before)
    roll, date, answers = source["studio_blocks"]
    roll.update(offsetXMm=1.6, offsetYMm=-2.3, labelAlign="right")
    date.update(offsetXMm=-1.1, offsetYMm=1.75)
    answers.update(offsetXMm=2.7, offsetYMm=-1.4)
    source["studio_config"]["typography"] = {"labelAlign": "center", "questionNumberOffsetMm": 1.5}
    config = parse_layout(json.dumps(source))
    assert studio_layout_problems(config, 12) == []
    g = render._geo(config)
    for key, block in (("roll", roll), ("date", date), ("questions", answers)):
        old = before[key]["bubbles"][0] if key != "questions" else before[key][0]["options"][0]
        moved = config[key]["bubbles"][0] if key != "questions" else config[key][0]["options"][0]
        assert (moved["x"] - old["x"]) * g["pageWidthMm"] == pytest.approx(block["offsetXMm"])
        assert (moved["y"] - old["y"]) * g["pageHeightMm"] == pytest.approx(block["offsetYMm"])
        assert moved["r"] == old["r"]

    calls = {}
    put = render._StudioText.put

    def record(self, value, x, y, scale, size, anchor="left", **kwargs):
        if kwargs.get("block"):
            calls[value] = (x, y, anchor)
        return put(self, value, x, y, scale, size, anchor, **kwargs)

    monkeypatch.setattr(render._StudioText, "put", record)
    plain = render.generate_studio_sheet(config)
    assert np.array_equal(old_image[:, :90], plain[:, :90])
    for block, width, fac, anchor in ((roll, 4, 1, "right"), (date, 8, .5, "middle"), (answers, 5, .5, "middle")):
        x, y = render._cell_origin(block["col0"], block["row0"], g)
        label_x, label_y, label_anchor = calls[block["label"]]
        assert label_x == pytest.approx(x + block["offsetXMm"] + fac * width * g["cellWidthMm"])
        assert label_y == pytest.approx(y + block["offsetYMm"] - 3.4)
        assert label_anchor == anchor
    printed = render.generate_studio_sheet(config, "0123", {3: "1", 12: "4"}, exam_date="2026-03-26")
    detected = evaluate_image(printed, config)
    assert detected["roll"] == "0123" and detected["answers"]["3"] == "1" and detected["answers"]["12"] == "4"
    assert "".join(c["digit"] for c in read_digit_grid_columns(detected["aligned"], config["date"])) == "260326"


def test_offset_geometry_validation_and_mapping_import():
    source = layout()
    roll, date, _ = source["studio_blocks"]
    date.update(col0=roll["col0"] + roll["cols"], offsetXMm=-0.25)
    assert "block_overlap" in {p["code"] for p in studio_layout_problems(source)}
    for value in (True, "1.25", -1e200, float("inf")):
        roll["offsetXMm"] = value
        assert "block_offset" in {p["code"] for p in studio_layout_problems(source)}
    roll["labelAlign"] = "stray"
    assert "typography" in {p["code"] for p in studio_layout_problems(source)}
    mapping = {
        "documentMetadata": {"pageSize": {"widthMm": 210, "heightMm": 297},
                             "grid": {"cellWidthMm": 6, "cellHeightMm": 6, "originXMm": 0, "originYMm": 0}},
        "dataBlocks": [{"blockType": "GRID_DIGIT", "blockId": "roll", "labelAlign": "right",
                        "offsetXMm": 4.2, "offsetYMm": -4.5,
                        "boundsRelative": {"xPct": 28.2 / 210 * 100, "yPct": 19.5 / 297 * 100,
                                           "widthPct": 24 / 210 * 100, "heightPct": 60 / 297 * 100},
                        "dimensions": {"cols": 4, "rows": 10}}],
    }
    block, = studio_payload_from_json(mapping).blocks
    assert (block["col0"], block["row0"], block["offsetXMm"], block["offsetYMm"], block["labelAlign"]) == (4, 4, 4.2, -4.5, "right")


def test_framed_sheet_keeps_bubbles_scannable_with_custom_shading_and_hidden_labels(monkeypatch):
    source = layout()
    before = parse_layout(json.dumps(source))
    roll, date, answers = source["studio_blocks"]
    source["studio_config"]["decorations"] = {**DECORATIONS, "shadingColor": "#0044aa"}
    roll["presentation"] = {"frame": True, "headingSpacingMm": 2}
    date["presentation"] = {"frame": True, "showHeading": False, "showColumnLabels": False}
    answers["presentation"] = {"frame": True, "showHeading": False, "headingSpacingMm": 1.5}
    source["studio_blocks"].append({
        "blockId": "name", "blockType": "GRID_NAME", "label": "Name",
        "col0": 24, "row0": 4, "cols": 2, "rows": 26,
        "presentation": {"frame": True, "showRowLabels": False, "showWatermarks": False},
    })
    config = parse_layout(json.dumps(source))
    assert studio_layout_problems(config, 12) == []
    assert all(config[key] == before[key] for key in ("roll", "date", "questions"))
    calls = []
    put = render._StudioText.put

    def record(self, value, x, y, *args, **kwargs):
        calls.append((value, x, y))
        return put(self, value, x, y, *args, **kwargs)

    monkeypatch.setattr(render._StudioText, "put", record)
    blank = render.generate_studio_sheet(config)
    g = render._geo(config)
    ax, ay = render._cell_origin(answers["col0"], answers["row0"], g)
    rx, ry = render._cell_origin(roll["col0"], roll["row0"], g)

    def at(x, y):
        return blank[render._px(y), render._px(x)].tolist()

    assert at(ax + g["cellWidthMm"] + 0.6, ay + 5 * g["cellHeightMm"] + 1) == [246, 235, 228]
    assert at(rx + g["cellWidthMm"] + 0.6, ry + 2) == [246, 235, 228]
    answer_design = render._block_decoration_layout(answers, g, {}, source["studio_config"]["decorations"])
    boundary = ax + answer_design.divider_x - render.RESPONSE_DIVIDER_MM / 2
    column = blank[render._px(ay + answer_design.answer_frame_top):render._px(ay + answer_design.bottom) + 1, render._px(boundary)]
    assert np.all(column == render.RESPONSE_RULE_BGR)  # Continuous through the header and bubble rows.
    for label in ("Q No.", "Response"):
        _, _, baseline = next(call for call in calls if call[0] == label)
        assert ay + answer_design.answer_frame_top < baseline < ay + answer_design.answer_header_rule
    assert min(at(ax + 1, ay + answer_design.answer_frame_top)) < 170
    assert min(at(ax + 1, ay + answer_design.answer_header_rule)) < 170
    assert min(at(rx - render.FRAME_SIDE_PADDING_MM, ry + 2)) < 170  # Padded number block frame
    labels = [value for value, _, _ in calls]
    assert "Roll" in labels and "Name" in labels and "Response" in labels and "Q No." in labels
    assert "Date" not in labels and "/" not in labels and "Questions" not in labels
    assert all((str(option), render._cell_center(answers["col0"] + option, answers["row0"], g)[0], ay - 1) in calls
               for option in range(1, 5))
    assert all(x >= rx or not (ry <= y <= ry + 10 * g["cellHeightMm"]) for _, x, y in calls)
    blank_read = evaluate_image(blank, config)
    assert set(blank_read["answers"].values()) == {""}
    assert all(c["status"] == "blank" for c in read_digit_grid_columns(blank_read["aligned"], config["roll"]))

    filled = render.generate_studio_sheet(config, "0123", {1: "2", 7: "4", 12: "3"}, exam_date="2026-03-26")
    detected = evaluate_image(filled, config)
    assert detected["roll"] == "0123"
    assert "".join(c["digit"] for c in read_digit_grid_columns(detected["aligned"], config["date"])) == "260326"
    assert {q: a for q, a in detected["answers"].items() if a} == {"1": "2", "7": "4", "12": "3"}


def test_block_presentation_persists_in_import_and_invalid_settings_are_rejected():
    source = layout()
    style = {"frame": True, "showHeading": False, "showWatermarks": False, "headingSpacingMm": 3}
    source["studio_config"]["decorations"] = {"shadingColor": "#adeeff"}
    source["studio_blocks"][0]["presentation"] = style
    full = studio_payload_from_json(source)
    assert full.blocks[0]["presentation"] == style
    assert full.config["decorations"]["shadingColor"] == "#adeeff"
    mapping = {
        "documentMetadata": {"pageSize": {"widthMm": 210, "heightMm": 297}},
        "dataBlocks": [{"blockType": "GRID_DIGIT", "blockId": "roll", "presentation": style,
                        "boundsRelative": {"xPct": 15, "yPct": 18, "widthPct": 12, "heightPct": 23},
                        "dimensions": {"cols": 4, "rows": 10}}],
    }
    assert studio_payload_from_json(mapping).blocks[0]["presentation"] == style
    roll = source["studio_blocks"][0]
    roll.update(row0=0, presentation={"frame": True, "showHeading": "off", "headingSpacingMm": 100})
    source["studio_config"]["decorations"]["shadingColor"] = "red"
    codes = {p["code"] for p in studio_layout_problems(source)}
    assert {"decorations", "block_presentation", "heading_spacing", "block_frame"} <= codes


def test_answer_frame_encloses_offset_question_numbers_without_printing_header_area():
    source = layout()
    before = parse_layout(json.dumps(source))
    answers = source["studio_blocks"][-1]
    answers["presentation"] = {"frame": True, "showAnswerHeader": False}
    typography = {"questionSizeMm": 4.4, "questionNumberDigits": 3, "questionNumberOffsetMm": 3.25}
    source["studio_config"].update(typography=typography, decorations=DECORATIONS)
    config = parse_layout(json.dumps(source))
    assert studio_layout_problems(config, 12) == []
    assert config["questions"] == before["questions"]
    assert studio_payload_from_json(source).blocks[-1]["presentation"]["showAnswerHeader"] is False
    g = render._geo(config)
    design = render._block_decoration_layout(answers, g, typography, DECORATIONS)
    ox, oy = render._cell_origin(answers["col0"], answers["row0"], g)
    number_x = ox + g["cellWidthMm"] / 2 - typography["questionNumberOffsetMm"]
    assert ox + design.left < number_x - 4.4
    assert not design.show_columns and not design.number_label and not design.response_label
    assert design.show_heading and design.show_rows and design.show_watermarks
    blank = render.generate_studio_sheet(config)
    _, right_pad, _ = render._studio_frame_padding(g, [answers], [(answers, g, design)])[0]
    ink_radius = g["bubbleDiameterMm"] / 2 + render.BUBBLE_OUTLINE_HALF_MM
    assert 1.5 * g["cellWidthMm"] - ink_radius - design.divider_x == pytest.approx(1.5)
    assert g["cellWidthMm"] / 2 - ink_radius + right_pad - render.RESPONSE_FRAME_STROKE_MM / 2 == pytest.approx(1.5)
    for x in (ox + design.left - render.FRAME_SIDE_PADDING_MM, ox + design.right + right_pad):
        assert min(blank[render._px(oy + 2), render._px(x)]) < 170
    assert set(evaluate_image(blank, config)["answers"].values()) == {""}


@pytest.mark.parametrize("show_answer_header", [False, True])
def test_combined_answer_title_is_rendered_once_inside_the_shaded_frame(show_answer_header):
    source = layout()
    before = parse_layout(json.dumps(source))
    answers = source["studio_blocks"][-1]
    answers.update(label="Q. No. . Responses", presentation={
        "frame": True, "showAnswerHeader": show_answer_header, "showColumnLabels": False,
    })
    g = render._geo(source)
    design = render._block_decoration_layout(answers, g, {}, {})
    assert (design.number_label, design.response_label) == ("Q. No.", "Responses")
    assert not design.show_heading and not design.show_columns
    assert design.answer_frame_top < design.split_y < design.answer_header_rule
    assert design.answer_divider_top == design.answer_frame_top
    rendered = render.generate_studio_sheet(source)
    x, y = render._cell_origin(answers["col0"], answers["row0"], g)
    assert tuple(rendered[render._px(y + design.answer_frame_top), render._px(x + 1)]) == render.RESPONSE_RULE_BGR
    assert tuple(rendered[render._px(y + design.answer_frame_top + 0.6), render._px(x + 1)]) == render.BAND_BGR
    assert parse_layout(json.dumps(source))["questions"] == before["questions"]


def test_frame_padding_yields_to_touching_and_nearby_blocks():
    g = render._geo(layout())
    roll = {**layout()["studio_blocks"][0], "presentation": {"frame": True}}
    adjacent = {**roll, "blockId": "adjacent", "col0": roll["col0"] + roll["cols"]}

    def padding(gap):
        blocks = [roll, {**adjacent, "offsetXMm": gap}]
        prepared = []
        for block in blocks:
            block_g = render._block_geometry(g, block)
            prepared.append((block, block_g, render._block_decoration_layout(block, block_g, {}, {})))
        return render._studio_frame_padding(g, blocks, prepared)

    for gap, expected in ((0, 0), (1, 0.325), (3, 1)):
        first, second = padding(gap)
        assert first[:2] == pytest.approx((1, expected))
        assert second[:2] == pytest.approx((expected, 1))


@pytest.mark.parametrize("kind", ["GRID_DIGIT", "GRID_DATE", "GRID_NAME"])
def test_framed_identity_blocks_clear_the_last_bubble_in_print(kind):
    source = layout()
    block = source["studio_blocks"][1 if kind == "GRID_DATE" else 0]
    if kind == "GRID_NAME":
        block.update(blockType=kind, blockId="name", label="Name", rows=26)
    source["studio_blocks"] = [block]
    settings = source["studio_config"]["decorations"] = {"digitBands": True}
    g = render._geo(source)
    plain = render.generate_studio_sheet(source)
    block["presentation"] = {"frame": True, "showHeading": False, "showColumnLabels": False}
    design = render._block_decoration_layout(block, g, {}, settings)
    _, _, pad_bottom = render._studio_frame_padding(g, [block], [(block, g, design)])[0]
    ink_radius = g["bubbleDiameterMm"] / 2 + render.BUBBLE_OUTLINE_HALF_MM
    assert g["cellHeightMm"] / 2 + pad_bottom - ink_radius - render.DIGIT_BOX_STROKE_MM / 2 == pytest.approx(1.5)

    image = render.generate_studio_sheet(source)
    ox, oy = render._cell_origin(block["col0"], block["row0"], g)
    cx, cy = render._cell_center(block["col0"], block["row0"] + block["rows"] - 1, g)
    x, y = render._px(cx), render._px(cy)
    assert np.array_equal(image[y-8:y+9, x-8:x+9], plain[y-8:y+9, x-8:x+9])
    base_y = render._px(oy + design.bottom)
    edge_y = render._px(oy + design.bottom + pad_bottom)
    band_x = render._px(ox + g["cellWidthMm"] * 1.5)
    assert min(image[edge_y, band_x]) < 150
    assert tuple(image[base_y, band_x]) == ((255, 255, 255) if kind == "GRID_NAME" else render.BAND_BGR)


def test_framed_answers_clear_final_bubble_without_moving_targets():
    source = layout()
    answer = source["studio_blocks"][-1]
    answer.update(rows=10, endQ=10)
    source.update(studio_blocks=[answer], total_questions=10)
    before = parse_layout(json.dumps(source))
    answer["presentation"] = {"frame": True, "showHeading": False, "showAnswerHeader": False}
    settings = source["studio_config"]["decorations"] = {"questionBands": True}
    g = render._geo(source)
    design = render._block_decoration_layout(answer, g, {}, settings)
    prepared = [(answer, g, design)]
    _, _, pad_bottom = render._studio_frame_padding(g, [answer], prepared)[0]
    ink_radius = g["bubbleDiameterMm"] / 2 + render.BUBBLE_OUTLINE_HALF_MM
    assert g["cellHeightMm"] / 2 + pad_bottom - ink_radius - render.RESPONSE_FRAME_STROKE_MM / 2 == pytest.approx(1.5)
    ox, oy = render._cell_origin(answer["col0"], answer["row0"], g)
    config = parse_layout(json.dumps(source))
    image = render.generate_studio_sheet(config)
    base_y = render._px(oy + design.bottom)
    edge_y = render._px(oy + design.bottom + pad_bottom)
    response_x = render._px(ox + g["cellWidthMm"] * 2.5)
    divider_x = render._px(ox + design.divider_x - render.RESPONSE_DIVIDER_MM / 2)
    assert tuple(image[base_y, response_x]) == render.BAND_BGR
    assert tuple(image[base_y, divider_x]) == render.RESPONSE_RULE_BGR
    assert tuple(image[edge_y, response_x]) == render.RESPONSE_RULE_BGR
    assert config["questions"] == before["questions"]

    for offset, expected in ((0, 0), (0.75, 0.4)):
        below = {**answer, "row0": answer["row0"] + answer["rows"], "offsetYMm": offset}
        below_g = render._block_geometry(g, below)
        actual = render._studio_frame_padding(g, [answer, below], [*prepared, (below, below_g, design)])[0]
        assert actual[2] == pytest.approx(expected)


@pytest.mark.parametrize("gap", [0, 0.5, 1.5, 2.75])
def test_custom_bottom_gap_moves_only_the_frame(gap):
    source = layout()
    roll, _, answer = source["studio_blocks"]
    before = parse_layout(json.dumps(source))
    for block in (roll, answer):
        block["presentation"] = {"frame": True, "showHeading": False, "showAnswerHeader": False}
    settings = source["studio_config"]["decorations"] = {"frameBottomGapMm": gap}
    config = parse_layout(json.dumps(source))
    assert config["questions"] == before["questions"] and config["roll"] == before["roll"]
    assert studio_payload_from_json(source).config["decorations"]["frameBottomGapMm"] == gap
    image = render.generate_studio_sheet(config)
    g = render._geo(config)
    for block, stroke in ((roll, render.DIGIT_BOX_STROKE_MM), (answer, render.RESPONSE_FRAME_STROKE_MM)):
        design = render._block_decoration_layout(block, g, {}, settings)
        (_, _, adjustment), = render._studio_frame_padding(g, [block], [(block, g, design)], bottom_gap_mm=gap)
        actual_gap = render._natural_frame_gap(g["cellHeightMm"], g["bubbleDiameterMm"], stroke) + adjustment
        assert actual_gap == pytest.approx(gap)
        ox, oy = render._cell_origin(block["col0"], block["row0"], g)
        y = render._px(oy + design.bottom + adjustment)
        # A horizontal frame stroke appears at this x, outside the bubble's ink.
        x = render._px(ox + g["cellWidthMm"] * 2)
        assert min(image[y, x]) < 150


@pytest.mark.parametrize("rotation", [None, cv2.ROTATE_180])
def test_bottom_rules_near_corner_guides_keep_full_gap_and_scan_cleanly(rotation):
    source = layout()
    roll, _, answer = source["studio_blocks"]
    source.update(studio_blocks=[roll, answer], total_questions=10)
    source["studio_geometry"].update(
        cellWidthMm=5, cellHeightMm=5, gridCols=36, gridRows=50, gridOriginXMm=15.36, gridOriginYMm=32,
        bubbleDiameterMm=4, fiducialMm=6, fiducialKeepoutMm=4, timingWidthMm=4, timingHeightMm=1.5,
    )
    roll.update(col0=0, row0=40, presentation={"frame": True})
    answer.update(col0=31, row0=40, rows=10, endQ=10, presentation={"frame": True})
    assert studio_layout_problems(source, 10) == []
    g = render._geo(source)
    blocks = [roll, answer]
    prepared = [(block, g, render._block_decoration_layout(block, g, {}, {})) for block in blocks]
    for padding, stroke in zip(render._studio_frame_padding(g, blocks, prepared),
                               (render.DIGIT_BOX_STROKE_MM, render.RESPONSE_FRAME_STROKE_MM)):
        assert render._natural_frame_gap(5, 4, stroke) + padding[2] == pytest.approx(1.5)
    config = parse_layout(json.dumps(source))
    filled = render.generate_studio_sheet(config, "0123", {10: "4"})
    if rotation is not None:
        filled = cv2.rotate(filled, rotation)
    detected = evaluate_image(filled, config)
    assert detected["roll"] == "0123"
    assert detected["answers"]["10"] == "4"
    assert all(not detected["answers"][str(question)] for question in range(1, 10))


def test_header_height_matches_and_transparency_preserves_scan_targets(monkeypatch):
    source = layout()
    before = parse_layout(json.dumps(source))
    answer = source["studio_blocks"][-1]
    answer.update(label="Q. No. . Responses", presentation={"frame": True, "showAnswerHeader": False})
    settings = {"questionBands": True, "shadingColor": "#0044aa", "shadingTransparencyPct": 50}
    source["studio_config"]["decorations"] = settings
    printed_sizes = []
    put = render._StudioText.put

    def record(self, value, x, y, scale, baseline_mm, *args, **kwargs):
        if kwargs.get("max_width_mm") is not None:
            printed_sizes.append((value, baseline_mm))
        return put(self, value, x, y, scale, baseline_mm, *args, **kwargs)

    monkeypatch.setattr(render._StudioText, "put", record)
    config = parse_layout(json.dumps(source))
    blank = render.generate_studio_sheet(config)
    g = render._geo(config)
    x, y = render._cell_origin(answer["col0"] + 1, answer["row0"] + 5, g)
    assert blank[render._px(y + 1), render._px(x + 0.6)].tolist() == [250, 245, 241]
    assert printed_sizes == [("Q. No.", 2.2), ("Responses", 2.2)]
    assert config["questions"] == before["questions"]
    assert studio_payload_from_json(source).config["decorations"]["shadingTransparencyPct"] == 50
    assert render._shading_bgr({**settings, "shadingTransparencyPct": 0}) == (246, 235, 228)
    assert render._shading_bgr({**settings, "shadingTransparencyPct": 100}) == (255, 255, 255)
    assert set(evaluate_image(blank, config)["answers"].values()) == {""}
    for invalid in (-1, 101, True, "50"):
        settings["shadingTransparencyPct"] = invalid
        assert "decorations" in {p["code"] for p in studio_layout_problems(source)}
