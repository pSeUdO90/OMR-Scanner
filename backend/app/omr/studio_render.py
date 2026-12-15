"""Rasterize an A4 OMR Studio layout from stored geometry and blocks."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re
from sys import float_info

import cv2
import numpy as np
from PIL import Image, ImageDraw

from .option_watermark import draw_option_watermark
from .studio_options import MarkedChoices, option_is_marked, studio_block_options
from .studio_typography import (
    LABEL_SIZE_MM,
    QUESTION_SIZE_MM,
    aligned_studio_text,
    printed_question_number,
    question_number_offset_mm,
    studio_pillow_font,
    studio_text_style,
    studio_typography,
    valid_studio_alignment,
    valid_studio_size,
)

DPI = 200
MM_PER_INCH = 25.4
DATE_DIGIT_COUNT = 6
DATE_GROUP_BOUNDARIES = (2, 4)
BAND_BGR = (240, 234, 245)  # #f5eaf0
DIGIT_BOX_BGR = (111, 83, 145)
DIGIT_BOX_GAP_MM = 0.25
DIGIT_BOX_STROKE_MM = 0.18
RESPONSE_RULE_BGR = (116, 55, 155)  # #9b3774
RESPONSE_FRAME_STROKE_MM = 0.3
RESPONSE_DIVIDER_MM = 0.4
RESPONSE_BUBBLE_CLEARANCE_MM = 1.5
DEFAULT_FRAME_BOTTOM_GAP_MM = 1.5
BUBBLE_OUTLINE_HALF_MM = 0.75 * 25.4 / 72 / 2  # Match the Studio preview outline allowance.
FRAME_SIDE_PADDING_MM = 1
FRAME_NEIGHBOR_CLEARANCE_MM = 0.35
# Keep the thin bottom rule out of the marker's inner quiet zone (~half
# the scanner's 31 px threshold window at this renderer's 200 dpi).
FRAME_MARKER_QUIET_MM = 2
DIGIT_BOX_MIN_MM = 0.1
HEADER_LABEL_LIMIT = 32
MAX_HEADING_SPACING_MM = 12
BLOCK_PRESENTATION_FLAGS = ("frame", "showHeading", "showColumnLabels", "showResponseHeaders", "showAnswerHeader", "showRowLabels", "showWatermarks")

DEFAULT_GEOMETRY = {
    "pageWidthMm": 210,
    "pageHeightMm": 297,
    "cellMm": 6.5,
    "gridCols": 32,
    "gridRows": 45,
    "bubbleDiameterMm": 4.5,
    "fiducialMm": 8,
    "fiducialInsetMm": 5,
    "fiducialKeepoutMm": 5,
    "timingWidthMm": 5,
    "timingHeightMm": 2.5,
    "syncTimingToBubbleRows": True,
    "extraTimingRows": 0,
    "marginTopMm": 8,
    "marginRightMm": 8,
    "marginBottomMm": 8,
    "marginLeftMm": 8,
}


def _num(value, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _geo(config: dict) -> dict:
    raw = config.get("studio_geometry") or {}
    geo = {**DEFAULT_GEOMETRY, **raw}
    for key, default in DEFAULT_GEOMETRY.items():
        geo[key] = _num(geo.get(key), default) if not isinstance(default, bool) else bool(geo.get(key, default))
    geo["syncTimingToBubbleRows"] = bool(raw.get("syncTimingToBubbleRows", True) if "syncTimingToBubbleRows" in raw else True)
    geo["cellWidthMm"] = _num(raw.get("cellWidthMm"), geo["cellMm"])
    geo["cellHeightMm"] = _num(raw.get("cellHeightMm"), geo["cellMm"])
    return geo


def _mm_to_px(mm: float) -> int:
    return int(round(mm * DPI / MM_PER_INCH))


def _px(mm: float) -> int:
    return max(1, _mm_to_px(mm))


def _centred_start(used_mm: float, page_mm: float, start_margin_mm: float, end_margin_mm: float) -> float:
    """Centre a run inside the margins, or on the page when it is too wide to fit.

    Must stay in step with gridOrigin in frontend/src/omrStudio/geometry.ts: the
    designer draws the sheet from one and the reader looks for bubbles with the
    other, so a difference between them misreads every sheet.
    """
    inner_mm = max(0.0, page_mm - start_margin_mm - end_margin_mm)
    if used_mm <= inner_mm:
        return start_margin_mm + (inner_mm - used_mm) / 2
    return (page_mm - used_mm) / 2


def _origin(g: dict) -> tuple[float, float]:
    return (
        g["gridOriginXMm"] if g.get("gridOriginXMm") is not None else _centred_start(g["gridCols"] * g.get("cellWidthMm", g["cellMm"]), g["pageWidthMm"], g["marginLeftMm"], g["marginRightMm"]),
        g["gridOriginYMm"] if g.get("gridOriginYMm") is not None else _centred_start(g["gridRows"] * g.get("cellHeightMm", g["cellMm"]), g["pageHeightMm"], g["marginTopMm"], g["marginBottomMm"]),
    )


def _cell_center(col: float, row: float, g: dict) -> tuple[float, float]:
    ox, oy = _origin(g)
    return ox + (col + 0.5) * g.get("cellWidthMm", g["cellMm"]), oy + (row + 0.5) * g.get("cellHeightMm", g["cellMm"])


def _cell_origin(col: float, row: float, g: dict) -> tuple[float, float]:
    ox, oy = _origin(g)
    return ox + col * g.get("cellWidthMm", g["cellMm"]), oy + row * g.get("cellHeightMm", g["cellMm"])


def _is_grouped_date(block: dict) -> bool:
    return block.get("blockType") == "GRID_DATE" and block.get("dateGrouped") is True


def _digit_column_offset(block: dict, col: int) -> int:
    return col + (sum(col >= boundary for boundary in DATE_GROUP_BOUNDARIES) if _is_grouped_date(block) else 0)


def valid_block_offset(value: object) -> bool:
    return type(value) in (int, float) and -float_info.max <= value <= float_info.max


def _block_geometry(g: dict, block: dict) -> dict:
    """Translate this block only; fiducials, timing tracks and other blocks stay fixed."""
    dx, dy = block.get("offsetXMm"), block.get("offsetYMm")
    dx = dx if valid_block_offset(dx) else 0
    dy = dy if valid_block_offset(dy) else 0
    if not (dx or dy):
        return g
    x, y = _origin(g)
    return {**g, "gridOriginXMm": x + dx, "gridOriginYMm": y + dy}


def valid_digit_box_size(value: object) -> bool:
    return valid_block_offset(value) and value >= DIGIT_BOX_MIN_MM


def _digit_box_size(g: dict, decorations: dict) -> tuple[float, float]:
    width = decorations.get("digitBoxWidthMm")
    height = decorations.get("digitBoxHeightMm")
    return (width if valid_digit_box_size(width) else g["cellWidthMm"],
            height if valid_digit_box_size(height) else min(3.2, g["cellHeightMm"] * 0.7))


def _studio_decorations(config: dict) -> dict:
    value = (config.get("studio_config") or {}).get("decorations")
    return value if isinstance(value, dict) else {}


def valid_shading_color(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value) is not None

def valid_shading_transparency(value: object) -> bool:
    return valid_block_offset(value) and 0 <= value <= 100



def valid_frame_bottom_gap(value: object) -> bool:
    return valid_block_offset(value) and value >= 0


def valid_heading_spacing(value: object) -> bool:
    return valid_block_offset(value) and 0 <= value <= MAX_HEADING_SPACING_MM


def _shading_bgr(decorations: dict) -> tuple[int, int, int]:
    value = decorations.get("shadingColor")
    channels = [int(value[i:i + 2], 16) for i in (5, 3, 1)] if valid_shading_color(value) else BAND_BGR
    amount = min(1, 27 / max(1, 255 - min(channels)))
    transparency = decorations.get("shadingTransparencyPct")
    opacity = 1 - transparency / 100 if valid_shading_transparency(transparency) else 1
    return tuple(255 - int(int((255 - channel) * amount + 0.5) * opacity + 0.5) for channel in channels)


@dataclass(frozen=True)
class _BlockDecoration:
    frame: bool
    show_heading: bool
    show_columns: bool
    show_rows: bool
    show_watermarks: bool
    boxes: bool
    has_captions: bool
    number_label: str
    response_label: str
    caption_y: float
    split_y: float
    heading_y: float
    top: float
    left: float
    right: float
    bottom: float
    primary_rule: float | None
    response_divider: bool
    question_number_shift: float
    answer_frame_top: float
    answer_header_rule: float | None
    answer_divider_top: float
    divider_x: float
    header_size: float


def _block_decoration_layout(block: dict, g: dict, typography: dict, decorations: dict) -> _BlockDecoration:
    """Offsets from the block origin, matching the Studio preview."""
    presentation = block.get("presentation")
    style = presentation if isinstance(presentation, dict) else {}
    kind = block.get("blockType") or "GRID_DIGIT"
    show_answer_header = kind != "GRID_MCQ" or style.get("showAnswerHeader") is not False
    show_heading = style.get("showHeading") is not False and bool(str(block.get("label") or "").strip())
    show_columns = show_answer_header and style.get("showColumnLabels") is not False
    show_rows = style.get("showRowLabels") is not False
    frame = style.get("frame") is True
    combined_heading = None
    if kind == "GRID_MCQ" and frame and show_heading:
        combined_heading = re.fullmatch(r"(q(?:uestion)?[.\s]*nos?\.?)[.\s/|:·–—-]+(responses?|answers?)",
                                        str(block["label"]).strip(), re.IGNORECASE)
        if combined_heading:
            show_heading = False
    boxes = decorations.get("digitBoxes") is True and kind in ("GRID_DIGIT", "GRID_DATE")
    label_size = typography.get("labelSizeMm")
    label_size = label_size if valid_studio_size(label_size) else LABEL_SIZE_MM
    heading_size = block.get("labelSizeMm")
    heading_size = heading_size if valid_studio_size(heading_size) else label_size
    caption_size = 1.8 * label_size / LABEL_SIZE_MM
    header_size = max(LABEL_SIZE_MM, caption_size)
    box_top = -DIGIT_BOX_GAP_MM - _digit_box_size(g, decorations)[1] if boxes else 0
    has_captions = show_columns and (not boxes or kind == "GRID_DATE")
    caption_y = box_top - 0.6 if boxes else -1
    spacing = style.get("headingSpacingMm")
    spacing = spacing if valid_heading_spacing(spacing) else 0

    def header(key, default):
        value = decorations.get(key)
        custom = value.strip()[:HEADER_LABEL_LIMIT] if isinstance(value, str) else ""
        return custom or default

    show_headers = kind == "GRID_MCQ" and show_answer_header and style.get("showResponseHeaders") is not False
    number_label, response_label = combined_heading.groups() if combined_heading else ("", "")
    if show_headers:
        number_label = header("questionNumberLabel", number_label or ("Q.No." if frame and show_rows else ""))
        response_label = header("responseLabel", response_label or ("Response" if frame else ""))
    has_split = bool(number_label or response_label)
    split_rule_y = (caption_y - caption_size - 0.45 if has_captions else -0.35) - spacing
    split_y = split_rule_y - (0.25 + 0.32 * header_size)
    split_top = split_y - header_size * 1.15 - 0.45
    answer_header_rule = split_rule_y if frame and has_split else None
    content_top = caption_y - caption_size if has_captions else box_top
    heading_padding = 0.25 + 0.32 * heading_size if kind == "GRID_MCQ" and frame else 0.4
    heading_y = split_top - heading_padding - 0.2 if has_split else min(-3.2, content_top - 0.6) - spacing
    primary_rule = heading_y + heading_padding if show_heading else None
    heading_top = heading_y - heading_size * 1.15 - 0.45 if kind == "GRID_MCQ" and frame else heading_y - heading_size - 0.65
    answer_frame_top = 0
    if kind == "GRID_MCQ" and frame:
        answer_frame_top = min(0 if answer_header_rule is None else split_top, 0 if primary_rule is None else heading_top)
    answer_divider_top = primary_rule if kind == "GRID_MCQ" and frame and primary_rule is not None else answer_frame_top
    top = min(content_top - 0.65, split_top if has_split else 0, heading_top if show_heading else 0)
    left = 0
    cell_width = g["cellWidthMm"]
    divider_x = cell_width
    if kind == "GRID_MCQ" and frame:
        divider_x = max(RESPONSE_DIVIDER_MM, min(cell_width, (cell_width * 3 - g["bubbleDiameterMm"]) / 2
                                                - RESPONSE_BUBBLE_CLEARANCE_MM - BUBBLE_OUTLINE_HALF_MM))
    question_number_shift = 0
    if show_rows:
        if frame and kind == "GRID_NAME":
            left = -g["cellWidthMm"] * 0.5
        elif kind == "GRID_MCQ":
            start = int(block.get("startQ") or 1)
            last = int(block.get("endQ") or start + int(block["rows"]) - 1)
            digits = len(printed_question_number(last, typography))
            size = typography.get("questionSizeMm")
            size = size if valid_studio_size(size) else QUESTION_SIZE_MM
            center = g["cellWidthMm"] / 2 - question_number_offset_mm(typography)
            # Match the Studio preview's tabular digit width allowance and stroke clearance.
            clearance = 0.35 * digits * size + 0.5
            question_number_shift = max(0, center + clearance - (divider_x - RESPONSE_DIVIDER_MM))
            if frame:
                left = min(0, center - question_number_shift - clearance)
    cols = int(block["cols"]) + (len(DATE_GROUP_BOUNDARIES) if _is_grouped_date(block) else 0)
    return _BlockDecoration(
        frame, show_heading, show_columns, show_rows, style.get("showWatermarks") is not False,
        boxes, has_captions, number_label, response_label, caption_y, split_y, heading_y, top, left,
        cols * g["cellWidthMm"], int(block["rows"]) * g["cellHeightMm"],
        primary_rule, kind == "GRID_MCQ" and (show_rows or bool(number_label)),
        question_number_shift, answer_frame_top, answer_header_rule, answer_divider_top, divider_x, header_size,
    )


def _shade(canvas: np.ndarray, x: float, y: float, width: float, height: float, tint: tuple[int, int, int]) -> None:
    left, top = max(0, _mm_to_px(x)), max(0, _mm_to_px(y))
    right, bottom = max(0, _mm_to_px(x + width)), max(0, _mm_to_px(y + height))
    area = canvas[top:bottom, left:right]
    np.minimum(area, np.array(tint, dtype=np.uint8), out=area)


def _question_shade_runs(start: int, rows: int):
    row = 0
    while row < rows:
        index = start + row - 1
        count = min(rows - row, 5 - index % 5)
        if index // 5 % 2:
            yield row, count
        row += count


def _put(canvas: np.ndarray, text: str, position: tuple[int, int], scale: float, anchor: str) -> None:
    font = cv2.FONT_HERSHEY_SIMPLEX
    thickness = 1
    size = cv2.getTextSize(text, font, scale, thickness)[0]
    x, y = position
    if anchor != "left":
        x -= size[0] if anchor == "right" else size[0] // 2
    cv2.putText(canvas, text, (x, y), font, scale, (0, 0, 0), thickness, cv2.LINE_AA)


class _StudioText:
    def __init__(self, canvas: np.ndarray, typography: dict):
        self.canvas = canvas
        self.typography = typography
        self.question_offset_mm = question_number_offset_mm(typography)
        self.layer = None
        self.draw = None

    def label_scale(self) -> float:
        size = self.typography.get("labelSizeMm")
        return size / LABEL_SIZE_MM if valid_studio_size(size) else 1

    def put(
        self, text: str, x_mm: float, y_mm: float, scale: float, baseline_mm: float,
        anchor: str = "left", *, question: bool = False, block: dict | None = None, use_font: bool = False,
        max_width_mm: float | None = None,
    ) -> None:
        if not text:
            return
        offset_mm = self.question_offset_mm if question else 0
        # Shift only the number's text anchor. Off-page text clips normally.
        position = (_mm_to_px(x_mm - offset_mm) if offset_mm else _px(x_mm), _px(y_mm))
        style = studio_text_style(self.typography, baseline_mm, question=question, block=block)
        if style is None:
            if not use_font:
                _put(self.canvas, text, position, scale, anchor)
                return
            style = ("sans", baseline_mm, "regular")
        if self.draw is None:
            self.layer = Image.new("L", (self.canvas.shape[1], self.canvas.shape[0]), 255)
            self.draw = ImageDraw.Draw(self.layer)
        family, size_mm, face = style
        pixels = _px(size_mm)
        font = studio_pillow_font(family, pixels) if face == "regular" else studio_pillow_font(family, pixels, face)
        if max_width_mm is not None:
            limit = _px(max_width_mm)
            left, top, right, bottom = font.getbbox(text, anchor="ls")
            if right - left > limit and bottom > top:
                # Fit the glyphs to the cell without reducing their height.
                mask = Image.new("L", (right - left, bottom - top))
                ImageDraw.Draw(mask).text((-left, -top), text, fill=255, font=font, anchor="ls")
                mask = mask.resize((limit, bottom - top), Image.Resampling.LANCZOS)
                x, y = position
                x -= limit if anchor == "right" else limit // 2 if anchor == "middle" else 0
                self.layer.paste(0, (x, y + top, x + limit, y + bottom), mask)
                return
        self.draw.text(
            position, text, fill=0, font=font,
            anchor={"middle": "ms", "right": "rs"}.get(anchor, "ls"),
        )

    def composite(self) -> None:
        if self.layer is not None:
            # Only darken the existing raster: the text pass cannot erase a
            # bubble outline, timing bar, or fiducial.
            np.minimum(self.canvas, np.asarray(self.layer)[..., None], out=self.canvas)


def _circle(canvas: np.ndarray, x_mm: float, y_mm: float, r_mm: float, *, filled: bool = False, label: str = "") -> None:
    x, y, radius = _px(x_mm), _px(y_mm), max(2, _px(r_mm))
    cv2.circle(canvas, (x, y), radius, (0, 0, 0), -1 if filled else 1, cv2.LINE_AA)
    if not filled and label:
        draw_option_watermark(canvas, label, x, y, radius * 2)


def _fiducials(canvas: np.ndarray, g: dict) -> None:
    size = g["fiducialMm"]
    inset = g["fiducialInsetMm"]
    w, h = g["pageWidthMm"], g["pageHeightMm"]
    boxes = [
        (inset, inset),
        (w - inset - size, inset),
        (inset, h - inset - size),
        (w - inset - size, h - inset - size),
    ]
    for x, y in boxes:
        cv2.rectangle(canvas, (_px(x), _px(y)), (_px(x + size), _px(y + size)), (0, 0, 0), -1)


def _timing_rows(g: dict, blocks: list[dict]) -> list[int]:
    if g["syncTimingToBubbleRows"] and blocks:
        rows = sorted({int(block["row0"]) + r for block in blocks for r in range(int(block.get("rows") or 0))})
        extra = int(round(g["extraTimingRows"]))
        if extra and rows:
            last = rows[-1]
            rows.extend([last + i + 1 for i in range(extra) if last + i + 1 < int(g["gridRows"])])
        return [r for r in rows if 0 <= r < int(g["gridRows"])]
    # Match the browser's unsynchronized timing tracks: keep corner safety
    # areas clear rather than drawing bars through fiducial markers.
    rows = []
    pad = g["fiducialKeepoutMm"]
    top = g["fiducialInsetMm"] + g["fiducialMm"] + pad
    bottom = g["pageHeightMm"] - g["fiducialInsetMm"] - g["fiducialMm"] - pad
    for row in range(int(g["gridRows"])):
        cy = _cell_center(0, row, g)[1]
        if cy - g["timingHeightMm"] / 2 > top and cy + g["timingHeightMm"] / 2 < bottom:
            rows.append(row)
    return rows


def _timing(canvas: np.ndarray, g: dict, blocks: list[dict]) -> None:
    for row in _timing_rows(g, blocks):
        cy = _cell_center(0, row, g)[1]
        y = cy - g["timingHeightMm"] / 2
        left_x = g["fiducialInsetMm"]
        right_x = g["pageWidthMm"] - g["fiducialInsetMm"] - g["timingWidthMm"]
        for x in (left_x, right_x):
            cv2.rectangle(
                canvas,
                (_px(x), _px(y)),
                (_px(x + g["timingWidthMm"]), _px(y + g["timingHeightMm"])),
                (0, 0, 0),
                -1,
            )


def _natural_frame_gap(cell_size_mm: float, bubble_diameter_mm: float, stroke_mm: float) -> float:
    return (cell_size_mm - bubble_diameter_mm) / 2 - BUBBLE_OUTLINE_HALF_MM - stroke_mm / 2


def _studio_frame_padding(
    g: dict, blocks: list[dict], prepared: list[tuple[dict, dict, _BlockDecoration]],
    *, bottom_gap_mm: float = DEFAULT_FRAME_BOTTOM_GAP_MM,
) -> list[tuple[float, float, float]]:
    """Fit the extra border space into unused paper without changing the block grid."""
    if not any(design.frame for _, _, design in prepared):
        return [(0, 0, 0)] * len(prepared)
    bounds = []
    for block, block_g, design in prepared:
        x, y = _cell_origin(block["col0"], block["row0"], block_g)
        top = design.top
        if design.frame and block.get("blockType") == "GRID_MCQ":
            top = design.answer_frame_top
        elif not design.frame and not any((design.has_captions, design.boxes, design.show_heading,
                                          design.number_label, design.response_label)):
            top = 0
        bounds.append((x + design.left, y + top, x + design.right, y + design.bottom, design.frame))
    marks = []
    for row in _timing_rows(g, blocks):
        y = _cell_center(0, row, g)[1] - g["timingHeightMm"] / 2
        for x in (g["fiducialInsetMm"], g["pageWidthMm"] - g["fiducialInsetMm"] - g["timingWidthMm"]):
            marks.append((x, y, x + g["timingWidthMm"], y + g["timingHeightMm"], False))
    inset, size, pad = g["fiducialInsetMm"], g["fiducialMm"], g["fiducialKeepoutMm"]
    def marker_zones(clearance):
        return [(x - clearance, y - clearance, x + size + clearance, y + size + clearance, False)
                for x in (inset, g["pageWidthMm"] - inset - size)
                for y in (inset, g["pageHeightMm"] - inset - size)]

    neighbors = bounds + marks + marker_zones(pad)
    bottom_neighbors = bounds + marks + marker_zones(min(pad, FRAME_MARKER_QUIET_MM))
    result = []
    for (block, _, _), rect in zip(prepared, bounds):
        x0, y0, x1, y1, framed = rect
        if not framed:
            result.append((0, 0, 0))
            continue
        left = min(FRAME_SIDE_PADDING_MM, x0 - FRAME_NEIGHBOR_CLEARANCE_MM)
        right_target = FRAME_SIDE_PADDING_MM
        if block.get("blockType") == "GRID_MCQ":
            right_target = max(0, RESPONSE_BUBBLE_CLEARANCE_MM
                               - _natural_frame_gap(g["cellWidthMm"], g["bubbleDiameterMm"], RESPONSE_FRAME_STROKE_MM))
        right = min(right_target, g["pageWidthMm"] - x1 - FRAME_NEIGHBOR_CLEARANCE_MM)
        for other in neighbors:
            ox0, oy0, ox1, oy1, other_framed = other
            if other is rect or y0 >= oy1 or y1 <= oy0:
                continue
            share = 0.5 if other_framed else 1
            if ox0 < x0:
                left = min(left, (x0 - ox1 - FRAME_NEIGHBOR_CLEARANCE_MM) * share)
            if ox1 > x1:
                right = min(right, (ox0 - x1 - FRAME_NEIGHBOR_CLEARANCE_MM) * share)
        result.append((max(0, left), max(0, right), 0))
    for index, ((block, _, _), rect) in enumerate(zip(prepared, bounds)):
        if not rect[4]:
            continue
        x0, _, x1, y1, _ = rect
        pad_left, pad_right, _ = result[index]
        left, right = x0 - pad_left, x1 + pad_right
        stroke = RESPONSE_FRAME_STROKE_MM if block.get("blockType") == "GRID_MCQ" else DIGIT_BOX_STROKE_MM
        natural_gap = _natural_frame_gap(g["cellHeightMm"], g["bubbleDiameterMm"], stroke)
        available = g["pageHeightMm"] - y1 - FRAME_NEIGHBOR_CLEARANCE_MM
        # Check the final horizontal span, including neighboring frames' side padding.
        for other_index, other in enumerate(bottom_neighbors):
            ox0, oy0, ox1, oy1, _ = other
            if other is rect or oy1 <= y1:
                continue
            other_left, other_right, _ = result[other_index] if other_index < len(bounds) else (0, 0, 0)
            if right <= ox0 - other_left or left >= ox1 + other_right:
                continue
            available = min(available, oy0 - y1 - FRAME_NEIGHBOR_CLEARANCE_MM)
        bottom = min(bottom_gap_mm - natural_gap, max(0, available))
        result[index] = (pad_left, pad_right, bottom)
    return result


def _draw_block_heading_and_frame(
    canvas: np.ndarray, block: dict, g: dict, text: _StudioText, design: _BlockDecoration, tint: tuple[int, int, int],
    padding: tuple[float, float, float],
) -> None:
    ox, oy = _cell_origin(block["col0"], block["row0"], g)
    if design.show_heading:
        align = block.get("labelAlign") or text.typography.get("labelAlign") or ("center" if design.frame else None)
        start, anchor = aligned_studio_text(ox + design.left, design.right - design.left, align)
        text.put(str(block["label"]), start, oy + design.heading_y, 0.28, LABEL_SIZE_MM, anchor, block=block)
    def point(dx, dy):
        return _mm_to_px(ox + dx), _mm_to_px(oy + dy)

    left, right, bottom = design.left - padding[0], design.right + padding[1], design.bottom + padding[2]
    if block.get("blockType") == "GRID_MCQ":
        top = design.answer_frame_top
        if design.frame:
            width = _px(RESPONSE_FRAME_STROKE_MM)
            shade_bottom = design.answer_header_rule if design.answer_header_rule is not None else design.primary_rule
            if shade_bottom is not None:
                _shade(canvas, ox + left, oy + top, right - left, shade_bottom - top, tint)
            for rule in (design.primary_rule, design.answer_header_rule):
                if rule is not None:
                    cv2.line(canvas, point(left, rule), point(right, rule), RESPONSE_RULE_BGR, width, cv2.LINE_AA)
            cv2.rectangle(canvas, point(left, top), point(right, bottom),
                          RESPONSE_RULE_BGR, width, cv2.LINE_AA)
        if design.response_divider:
            x = design.divider_x
            # Keep the divider on the question-number side of the response boundary.
            cv2.rectangle(canvas, point(x - RESPONSE_DIVIDER_MM, design.answer_divider_top), point(x, bottom),
                          RESPONSE_RULE_BGR, -1)
        return
    if not design.frame:
        return
    if design.primary_rule is not None:
        _shade(canvas, ox + left, oy + design.top, right - left, design.primary_rule - design.top, tint)
    width = _px(DIGIT_BOX_STROKE_MM)
    cv2.rectangle(canvas, point(left, design.top), point(right, bottom),
                  DIGIT_BOX_BGR, width, cv2.LINE_AA)
    if design.primary_rule is not None:
        y = design.primary_rule
        cv2.line(canvas, point(left, y), point(right, y), DIGIT_BOX_BGR, width, cv2.LINE_AA)


def _draw_digit_block(
    canvas: np.ndarray, block: dict, g: dict, text: _StudioText, decorations: dict, design: _BlockDecoration,
    tint: tuple[int, int, int], *, date: bool, value: str = "", frame_pad_bottom: float = 0,
) -> None:
    radius = g["bubbleDiameterMm"] / 2
    headers = ["D", "D", "M", "M", "Y", "Y", "Y", "Y"] if date else None
    cols, rows = int(block["cols"]), int(block["rows"])
    _, oy = _cell_origin(block["col0"], block["row0"], g)
    boxes = design.boxes
    box_width, box_height = _digit_box_size(g, decorations)
    cell_width = g["cellWidthMm"]
    box_inset = (cell_width - box_width) / 2
    box_top = oy - DIGIT_BOX_GAP_MM - box_height
    caption_y = oy + design.caption_y
    if date and cols == DATE_DIGIT_COUNT and design.show_columns:
        for boundary in DATE_GROUP_BOUNDARIES:
            left = _digit_column_offset(block, boundary - 1)
            right = _digit_column_offset(block, boundary)
            x, _ = _cell_center(block["col0"] + (left + right) / 2, block["row0"], g)
            text.put("/", x, caption_y, 0.22, 1.8, "middle")
    for col in range(cols):
        printed_col = block["col0"] + _digit_column_offset(block, col)
        x0, _ = _cell_origin(printed_col, block["row0"], g)
        box_x = x0 + box_inset
        if decorations.get("digitBands") is True and col % 2:
            _shade(canvas, x0, oy, cell_width, design.bottom + frame_pad_bottom, tint)
            if boxes:
                _shade(canvas, box_x, box_top, box_width, box_height, tint)
        if boxes:
            cv2.rectangle(canvas, (_mm_to_px(box_x), _mm_to_px(box_top)),
                          (_mm_to_px(box_x + box_width), _mm_to_px(oy - DIGIT_BOX_GAP_MM)),
                          DIGIT_BOX_BGR, _px(DIGIT_BOX_STROKE_MM), cv2.LINE_AA)
        cx, _ = _cell_center(printed_col, block["row0"], g)
        caption = headers[col] if headers and col < len(headers) else str(col + 1)
        if design.has_captions:
            text.put(caption, cx, caption_y, 0.22, 1.8, "middle")
        for row in range(rows):
            x, y = _cell_center(printed_col, block["row0"] + row, g)
            _circle(canvas, x, y, radius, filled=col < len(value) and value[col] == str(row),
                    label=str(row % 10) if design.show_watermarks else "")


def _draw_name_block(canvas: np.ndarray, block: dict, g: dict, text: _StudioText, design: _BlockDecoration, value: str = "") -> None:
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    radius = g["bubbleDiameterMm"] / 2
    cols, rows = int(block["cols"]), int(block["rows"])
    _, oy = _cell_origin(block["col0"], block["row0"], g)
    for col in range(cols):
        cx, _ = _cell_center(block["col0"] + col, block["row0"], g)
        if design.show_columns:
            text.put(str(col + 1), cx, oy + design.caption_y, 0.22, 1.8, "middle")
        for row in range(rows):
            x, y = _cell_center(block["col0"] + col, block["row0"] + row, g)
            if col == 0 and design.show_rows:
                text.put(letters[row % 26], x - g.get("cellWidthMm", g["cellMm"]) * 0.72, y + 0.8, 0.22, 1.7)
            _circle(canvas, x, y, radius, filled=col < len(value) and row < 26 and value[col] == letters[row],
                    label=letters[row % 26] if design.show_watermarks else "")


def _draw_mcq_block(
    canvas: np.ndarray, block: dict, g: dict, text: _StudioText, options: str, answers: dict[int, MarkedChoices], decorations: dict,
    design: _BlockDecoration, tint: tuple[int, int, int], padding: tuple[float, float, float],
) -> None:
    start_q = int(block.get("startQ") or 1)
    end_q = int(block.get("endQ") or start_q + int(block.get("rows") or 1) - 1)
    row_count = min(int(block.get("rows") or 1), max(1, end_q - start_q + 1))
    radius = g["bubbleDiameterMm"] / 2
    ox, oy = _cell_origin(block["col0"], block["row0"], g)
    cell_width, cell_height = g["cellWidthMm"], g["cellHeightMm"]
    response_left = design.divider_x
    response_right = design.right + padding[1] if design.frame else (len(options) + 1) * cell_width
    frame_left = design.left - padding[0]
    if decorations.get("questionBands") is True:
        for row, count in _question_shade_runs(start_q, row_count):
            extra = padding[2] if row + count == block["rows"] else 0
            _shade(canvas, ox + response_left, oy + row * cell_height, response_right - response_left, count * cell_height + extra, tint)

    header_inset = min(0.35, cell_width * 0.1) if design.answer_header_rule is not None else 0
    divider_inset = RESPONSE_DIVIDER_MM if header_inset and design.response_divider else 0
    for label, x, width in (
        (design.number_label, ox + frame_left + header_inset, response_left - frame_left - 2 * header_inset - divider_inset),
        (design.response_label, ox + response_left + header_inset, response_right - response_left - 2 * header_inset),
    ):
        if label and width > 0:
            align = text.typography.get("labelAlign") or "center"
            anchor_x, anchor = aligned_studio_text(x, width, align)
            text.put(label, anchor_x, oy + design.split_y, 0.22, design.header_size / text.label_scale(), anchor,
                     use_font=True, max_width_mm=width)
    if design.show_columns:
        for c, letter in enumerate(options):
            cx, _ = _cell_center(block["col0"] + 1 + c, block["row0"], g)
            text.put(letter, cx, oy + design.caption_y, 0.22, 1.8, "middle")
    for r in range(row_count):
        lx, ly = _cell_center(block["col0"], block["row0"] + r, g)
        if design.show_rows:
            text.put(printed_question_number(start_q + r, text.typography), lx - design.question_number_shift, ly + 0.8,
                     0.22, QUESTION_SIZE_MM, "middle", question=True)
        marked = answers.get(start_q + r)
        for c, option in enumerate(options):
            x, y = _cell_center(block["col0"] + 1 + c, block["row0"] + r, g)
            _circle(canvas, x, y, radius, filled=option_is_marked(option, marked), label=option if design.show_watermarks else "")


def generate_studio_sheet(
    config: dict, roll: str = "", answers: dict[int, MarkedChoices] | None = None, *,
    student_name: str = "", test_id: str = "", test_no: str = "", exam_date: str = "",
    print_prefill_fields: bool = False,
) -> np.ndarray:
    """Render a blank or filled Studio sheet from the same saved geometry."""
    g = _geo(config)
    w, h = _px(g["pageWidthMm"]), _px(g["pageHeightMm"])
    canvas = np.full((h, w, 3), 255, dtype=np.uint8)
    _fiducials(canvas, g)
    blocks = list(config.get("studio_blocks") or [])
    _timing(canvas, g, blocks)
    studio = config.get("studio_config") or {}
    decorations = _studio_decorations(config)
    tint = _shading_bgr(decorations)
    # In a designed layout "name" can be the legacy name-bubble map, not a title.
    fallback = config.get("name")
    title = str(studio.get("title") or (fallback if isinstance(fallback, str) else None) or "OMR")
    text = _StudioText(canvas, studio_typography(config))
    title_x, title_anchor = g["pageWidthMm"] / 2, "middle"
    title_align = text.typography.get("labelAlign")
    if valid_studio_alignment(title_align):
        clearance = g["fiducialInsetMm"] + g["fiducialMm"] + g["fiducialKeepoutMm"]
        left = max(g["marginLeftMm"], clearance)
        right = g["pageWidthMm"] - max(g["marginRightMm"], clearance)
        if right > left:
            title_x, title_anchor = aligned_studio_text(left, right - left, title_align)
    text.put(title, title_x, 12, 0.45, 4.2, title_anchor)
    if print_prefill_fields:
        printed_date = exam_date
        if exam_date and any(b.get("blockType") == "GRID_DATE" and b.get("cols") == DATE_DIGIT_COUNT for b in blocks):
            try:
                printed_date = date.fromisoformat(str(exam_date)).strftime("%d/%m/%y")
            except ValueError:
                pass
        for field, value, (x, y) in (
            ("name_text", student_name, (0.10, 0.078)),
            ("date_text", printed_date, (0.72, 0.078)),
        ):
            pos = config.get(field) or {}
            text.put(str(value or "")[:42], float(pos.get("x", x)) * g["pageWidthMm"],
                     float(pos.get("y", y)) * g["pageHeightMm"], 0.4, LABEL_SIZE_MM)
    answers = answers or {}
    name = "".join(ch for ch in str(student_name or "").upper() if ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    digit_values = {"roll": roll, "test_id": test_id, "test_no": test_no, "date": exam_date}
    seen_roll = False
    prepared = []
    for raw in blocks:
        block = {
            **raw,
            "col0": int(raw["col0"]) if raw.get("col0") is not None else 3,
            "row0": int(raw["row0"]) if raw.get("row0") is not None else 3,
            "cols": int(raw.get("cols") or 5),
            "rows": int(raw.get("rows") or 10),
        }
        block_g = _block_geometry(g, block)
        design = _block_decoration_layout(block, block_g, text.typography, decorations)
        prepared.append((block, block_g, design))
    gap = decorations.get("frameBottomGapMm")
    frame_padding = _studio_frame_padding(
        g, blocks, prepared, bottom_gap_mm=gap if valid_frame_bottom_gap(gap) else DEFAULT_FRAME_BOTTOM_GAP_MM,
    )
    for (block, block_g, design), padding in zip(prepared, frame_padding):
        kind = block.get("blockType") or "GRID_DIGIT"
        if kind == "GRID_MCQ":
            _draw_mcq_block(canvas, block, block_g, text, studio_block_options(config, block), answers, decorations, design, tint, padding)
        elif kind == "GRID_NAME":
            _draw_name_block(canvas, block, block_g, text, design, name)
        else:
            role = _digit_role(block)
            if not role and not seen_roll:
                role = "roll"
            seen_roll = seen_roll or role == "roll"
            raw_value = digit_values.get(role) or ""
            digits = "".join(ch for ch in str(raw_value) if ch in "0123456789")
            if role == "date" and len(digits) >= 8:
                digits = digits[6:8] + digits[4:6] + (digits[:4] if block["cols"] >= 8 else digits[2:4])
            value = digits.zfill(block["cols"])[-block["cols"]:] if digits else ""
            _draw_digit_block(canvas, block, block_g, text, decorations, design, tint,
                              date=kind == "GRID_DATE", value=value, frame_pad_bottom=padding[2])
        _draw_block_heading_and_frame(canvas, block, block_g, text, design, tint, padding)
    text.composite()
    return canvas


def _digit_role(block: dict) -> str | None:
    if block.get("blockType") == "GRID_DATE":
        return "date"
    text = " ".join(
        str(block.get(key) or "")
        for key in ("blockId", "dbColumnBinding", "label")
    ).lower()
    if "roll" in text:
        return "roll"
    if "test_id" in text or "testid" in text or "test id" in text:
        return "test_id"
    if "test_no" in text or "testno" in text or "test no" in text:
        return "test_no"
    if "date" in text:
        return "date"
    return None


def _norm_pt(x_mm: float, y_mm: float, g: dict) -> tuple[float, float, float]:
    r = (g["bubbleDiameterMm"] / 2) / min(g["pageWidthMm"], g["pageHeightMm"])
    return x_mm / g["pageWidthMm"], y_mm / g["pageHeightMm"], r


def _digit_grid_from_block(block: dict, g: dict) -> dict:
    bubbles = []
    rows = min(10, int(block["rows"]))
    cols = int(block["cols"])
    for col in range(cols):
        printed_col = block["col0"] + _digit_column_offset(block, col)
        for digit in range(rows):
            x_mm, y_mm = _cell_center(printed_col, block["row0"] + digit, g)
            x, y, r = _norm_pt(x_mm, y_mm, g)
            bubbles.append({"col": col, "digit": str(digit % 10), "x": x, "y": y, "r": r})
    return {"cols": cols, "bubbles": bubbles}


def apply_studio_eval_layout(layout: dict) -> dict:
    """Replace designed bubble maps with OMR Studio block positions."""
    blocks = list(layout.get("studio_blocks") or [])
    if not layout.get("studio") or not blocks:
        return layout
    g = _geo(layout)
    questions = []
    digit_maps: dict[str, dict] = {}
    for raw in blocks:
        block = {
            **raw,
            "col0": int(raw.get("col0") or 0),
            "row0": int(raw.get("row0") or 0),
            "cols": int(raw.get("cols") or 1),
            "rows": int(raw.get("rows") or 1),
        }
        kind = block.get("blockType") or "GRID_DIGIT"
        block_g = _block_geometry(g, block)
        if kind == "GRID_MCQ":
            options = studio_block_options(layout, block)
            start_q = int(block.get("startQ") or 1)
            end_q = int(block.get("endQ") or start_q + int(block["rows"]) - 1)
            row_count = min(int(block["rows"]), max(1, end_q - start_q + 1))
            for row in range(row_count):
                opts = []
                for c, letter in enumerate(options):
                    x_mm, y_mm = _cell_center(block["col0"] + 1 + c, block["row0"] + row, block_g)
                    x, y, r = _norm_pt(x_mm, y_mm, g)
                    opts.append({"label": letter, "x": x, "y": y, "r": r})
                questions.append({"number": start_q + row, "options": opts})
            continue
        if kind in ("GRID_DIGIT", "GRID_DATE"):
            role = _digit_role(block)
            if not role and "roll" not in digit_maps:
                role = "roll"
            if role:
                digit_maps[role] = _digit_grid_from_block(block, block_g)
    if questions:
        questions.sort(key=lambda item: item["number"])
        layout["questions"] = questions
        layout["total_questions"] = max(q["number"] for q in questions)
    for key, grid in digit_maps.items():
        layout[key] = grid
    layout["page_width_mm"] = g["pageWidthMm"]
    layout["page_height_mm"] = g["pageHeightMm"]
    layout["page_width"] = max(1, int(round(g["pageWidthMm"] * DPI / MM_PER_INCH)))
    layout["page_height"] = max(1, int(round(g["pageHeightMm"] * DPI / MM_PER_INCH)))
    layout["studio_eval"] = True
    return layout

