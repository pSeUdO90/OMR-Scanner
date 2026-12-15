import cv2
import numpy as np

from app.omr.generator import generate_sheet
from app.omr.layouts import gyana_vikash_180
from app.omr.processor import evaluate_image


GREEN = (0, 200, 0)
ORANGE = (0, 100, 255)


def _option(layout, number, label):
    return next(opt for opt in layout["questions"][number - 1]["options"] if opt["label"] == label)


def _geometry(image, bubble):
    h, w = image.shape[:2]
    return int(bubble["x"] * w), int(bubble["y"] * h), max(3, int(bubble["r"] * min(w, h)))


def _mark(image, bubble, fill=1.0):
    x, y, radius = _geometry(image, bubble)
    if fill == 1.0:
        cv2.circle(image, (x, y), radius, (0, 0, 0), -1)
        return
    # Control partial marks in the interior the scanner samples.
    inner = max(2, int(radius * 0.55))
    mask = np.zeros((2 * inner + 1, 2 * inner + 1), dtype=np.uint8)
    cv2.circle(mask, (inner, inner), inner, 255, -1)
    rows, cols = np.nonzero(mask)
    image[y - inner + rows, x - inner + cols] = 255
    count = round(fill * len(rows))
    image[y - inner + rows[:count], x - inner + cols[:count]] = 0


def _outline(result, bubble):
    x, y, radius = _geometry(result["overlay"], bubble)
    return tuple(result["overlay"][y - radius - 3, x])


def test_synthetic_scan_highlights_all_choices_only_on_configured_questions():
    layout = gyana_vikash_180()
    layout["questions"][0]["options"].reverse()
    sheet = generate_sheet(layout, "24001001", {3: "C"})
    for number, labels in [(1, "DAB"), (2, "AC")]:
        for label in labels:
            _mark(sheet, _option(layout, number, label))

    standard = evaluate_image(sheet, layout)
    empty_config = evaluate_image(sheet, layout, multiple_questions=set())
    multiple = evaluate_image(sheet, layout, multiple_questions={1, 3, 4})

    assert standard["answers"] == empty_config["answers"]
    np.testing.assert_array_equal(standard["overlay"], empty_config["overlay"])
    assert standard["answers"]["1"] == "MULTI"
    assert multiple["answers"] == {**standard["answers"], "1": "ABD"}
    assert [multiple["answers"][q] for q in ["2", "3", "4"]] == ["MULTI", "C", ""]
    for result in (standard, multiple):
        assert result["alignment"]["reliable"] is True
        assert result["roll"] == "24001001"
        assert result["roll_complete"] is True
        assert result["roll_note"] == ""

    for label in "ABD":
        bubble = _option(layout, 1, label)
        assert _outline(standard, bubble) == ORANGE
        assert _outline(multiple, bubble) == GREEN
    unselected = _outline(multiple, _option(layout, 1, "C"))
    assert unselected[0] == unselected[1] == unselected[2]
    assert all(_outline(multiple, _option(layout, 2, label)) == ORANGE for label in "AC")


def test_synthetic_scan_keeps_borderline_answers_and_overmarked_roll_safe():
    layout = gyana_vikash_180()
    sheet = generate_sheet(layout, "24001001", {2: "B", 3: "B", 4: "B"})
    for q, label, fill in [(1, "D", 0.42), (2, "D", 0.42), (3, "D", 0.38), (4, "A", 1.0), (4, "D", 0.42)]:
        _mark(sheet, _option(layout, q, label), fill)
    extra_roll_mark = next(b for b in layout["roll"]["bubbles"] if b["col"] == 2 and b["digit"] == "7")
    _mark(sheet, extra_roll_mark)

    standard = evaluate_image(sheet, layout)
    multiple = evaluate_image(sheet, layout, multiple_questions={1, 2, 3, 4})

    assert [multiple["answers"][str(q)] for q in range(1, 5)] == ["", "MULTI", "B", "MULTI"]
    assert _outline(multiple, _option(layout, 2, "B")) == ORANGE
    assert _outline(multiple, _option(layout, 2, "D")) == ORANGE
    for result in (standard, multiple):
        assert result["roll"] == "24?01001"
        assert result["roll_complete"] is False
        assert result["roll_note"] == "more than one mark in column 3"
        assert _outline(result, extra_roll_mark) == ORANGE
