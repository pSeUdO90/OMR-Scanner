"""Check physical OMR targets before saving, printing, or evaluating."""
from __future__ import annotations

import math
from collections import defaultdict

from .studio_options import NUMERIC_OPTIONS, studio_block_options, valid_studio_options
from .studio_render import (
    BLOCK_PRESENTATION_FLAGS, DATE_DIGIT_COUNT, DATE_GROUP_BOUNDARIES, DIGIT_BOX_GAP_MM, DIGIT_BOX_MIN_MM,
    DIGIT_BOX_STROKE_MM, HEADER_LABEL_LIMIT, MAX_HEADING_SPACING_MM,
    _block_decoration_layout, _block_geometry, _cell_center, _cell_origin, _digit_box_size, _digit_column_offset,
    _geo, _is_grouped_date, _origin, _studio_decorations, _timing_rows,
    valid_block_offset, valid_digit_box_size, valid_frame_bottom_gap, valid_heading_spacing,
    valid_shading_color, valid_shading_transparency,
)
from .studio_typography import (
    MAX_QUESTION_NUMBER_OFFSET_MM,
    MAX_TEXT_SIZE_MM,
    MIN_QUESTION_NUMBER_OFFSET_MM,
    MIN_TEXT_SIZE_MM,
    STUDIO_FONT_FAMILIES,
    STUDIO_FONT_STYLES,
    STUDIO_TEXT_ALIGNMENTS,
    studio_typography,
    valid_question_number_digits,
    valid_question_number_offset,
    valid_studio_alignment,
    valid_studio_font,
    valid_studio_size,
    valid_studio_style,
)


def studio_layout_problems(config: dict, expected_questions: int | None = None) -> list[dict]:
    raw = config.get("studio_geometry") or {}
    g = _geo(config)
    blocks = config.get("studio_blocks") or []
    problems, seen = [], set()

    def add(code, key, message):
        if (code, key) not in seen:
            problems.append({"code": code, "message": message})
        seen.add((code, key))

    def integer(n):
        return isinstance(n, int) and not isinstance(n, bool) or isinstance(n, float) and math.isfinite(n) and int(n) == n

    def check_typography(styles, roles, key, name):
        for role in roles:
            font_field, size_field, style_field = f"{role}Font", f"{role}SizeMm", f"{role}Style"
            if font_field in styles and not valid_studio_font(styles[font_field]):
                add("typography", (key, font_field), f"{name}: {font_field} must be one of {', '.join(STUDIO_FONT_FAMILIES)}.")
            if size_field in styles and not valid_studio_size(styles[size_field]):
                add("typography", (key, size_field), f"{name}: {size_field} must be between {MIN_TEXT_SIZE_MM} and {MAX_TEXT_SIZE_MM} mm.")
            if style_field in styles and not valid_studio_style(styles[style_field]):
                add("typography", (key, style_field), f"{name}: {style_field} must be one of {', '.join(STUDIO_FONT_STYLES)}.")
        if "labelAlign" in styles and not valid_studio_alignment(styles["labelAlign"]):
            add("typography", (key, "labelAlign"), f"{name}: label alignment must be {', '.join(STUDIO_TEXT_ALIGNMENTS)}.")

    studio = config.get("studio_config") or {}
    decorations = _studio_decorations(config)
    if "decorations" in studio and not isinstance(studio["decorations"], dict):
        add("decorations", "", "Sheet decorations must be an object.")
    for key in ("questionBands", "digitBands", "digitBoxes"):
        if key in decorations and not isinstance(decorations[key], bool):
            add("decorations", key, f"{key} must be on or off.")
    if "shadingColor" in decorations and not valid_shading_color(decorations["shadingColor"]):
        add("decorations", "shadingColor", "Shading colour must be a six-digit hex colour.")
    if "shadingTransparencyPct" in decorations and not valid_shading_transparency(decorations["shadingTransparencyPct"]):
        add("decorations", "shadingTransparencyPct", "Shading transparency must be between 0 and 100 percent.")
    if "frameBottomGapMm" in decorations and not valid_frame_bottom_gap(decorations["frameBottomGapMm"]):
        add("decorations", "frameBottomGapMm", "Bottom frame gap must be a nonnegative number in millimetres.")
    for key in ("digitBoxWidthMm", "digitBoxHeightMm"):
        if key in decorations and not valid_digit_box_size(decorations[key]):
            add("writing_box_size", key, f"Writing box dimensions must be finite and at least {DIGIT_BOX_MIN_MM} mm.")
    for key in ("questionNumberLabel", "responseLabel"):
        if key in decorations:
            label = decorations[key]
            if (not isinstance(label, str) or len(label) > HEADER_LABEL_LIMIT
                    or any(ord(char) < 32 or ord(char) == 127 for char in label)):
                add("decorations", key, f"Question headers must be a single line of up to {HEADER_LABEL_LIMIT} characters.")
    if "typography" in studio:
        typography = studio["typography"]
        if not isinstance(typography, dict):
            add("typography", "", "Studio typography must be an object.")
        else:
            check_typography(typography, ("question", "label"), "studio", "Studio typography")
            digit_field = "questionNumberDigits"
            if digit_field in typography and not valid_question_number_digits(typography[digit_field]):
                add("typography", ("studio", digit_field), "Question numbers must use two or three digits.")
            offset_field = "questionNumberOffsetMm"
            if offset_field in typography and not valid_question_number_offset(typography[offset_field]):
                add(
                    "typography", ("studio", offset_field),
                    f"Studio typography: {offset_field} must be between {MIN_QUESTION_NUMBER_OFFSET_MM} "
                    f"and {MAX_QUESTION_NUMBER_OFFSET_MM} mm.",
                )
    if "optionSet" in studio and not valid_studio_options(studio["optionSet"]):
        add("question_geometry", "optionSet", "Studio optionSet must be 1234 or unique letters from A–F.")
    if config.get("options") and not valid_studio_options(config["options"]):
        add("question_geometry", "options", "Layout options must be 1234 or unique letters from A–F.")

    positive = ("pageWidthMm", "pageHeightMm", "cellMm", "cellWidthMm", "cellHeightMm", "bubbleDiameterMm", "fiducialMm", "timingWidthMm", "timingHeightMm")
    nonnegative = ("marginLeftMm", "marginRightMm", "marginTopMm", "marginBottomMm", "fiducialInsetMm", "fiducialKeepoutMm", "extraTimingRows")
    if (any(k in raw and (isinstance(raw[k], bool) or not isinstance(raw[k], (float, int))) for k in (*positive, *nonnegative, "gridCols", "gridRows"))
            or any(k in raw and (isinstance(raw[k], bool) or not isinstance(raw[k], (float, int)) or not math.isfinite(raw[k]) or raw[k] < 0) for k in ("gridOriginXMm", "gridOriginYMm"))
            or any(not math.isfinite(g[k]) or g[k] <= 0 for k in positive)
            or any(not math.isfinite(g[k]) or g[k] < 0 for k in nonnegative)
            or not integer(g["extraTimingRows"])
            or any(not integer(g[k]) or not 0 < g[k] <= 1000 for k in ("gridCols", "gridRows"))):
        return [{"code": "geometry", "message": "Use finite, positive page, grid, bubble, and marker sizes with nonnegative margins."}]
    if len(blocks) > 500:
        return [{"code": "layout_size", "message": "Layout contains too many blocks (maximum 500)."}]
    ox, oy = _origin(g)
    if (("gridOriginXMm" in raw or "gridOriginYMm" in raw)
            and (ox + g["gridCols"]*g["cellWidthMm"] > g["pageWidthMm"]+1e-6
                 or oy + g["gridRows"]*g["cellHeightMm"] > g["pageHeightMm"]+1e-6)):
        add("grid_bounds", "", "The positioned grid must fit on the page. Move its start or reduce its end, rows, or columns.")
    if (g["fiducialInsetMm"] + g["fiducialMm"] > min(g["pageWidthMm"], g["pageHeightMm"]) / 2
            or g["fiducialInsetMm"] + g["timingWidthMm"] > g["pageWidthMm"] / 2):
        add("marker_geometry", "", "Corner markers and timing tracks must fit inside the page without crossing each other.")
    if g["bubbleDiameterMm"] >= min(g["cellWidthMm"], g["cellHeightMm"]):
        add("bubble_size", "", "Bubbles must be smaller than their grid cells.")
    radius = g["bubbleDiameterMm"] / 2 + .75 * 25.4 / 72 / 2
    bubbles, rects, writing_boxes, frame_areas, valid = [], [], [], [], []
    block_typography = studio_typography(config)
    ids, bindings, questions = set(), set(), set()
    answer_options = set()
    target_count = 0
    for index, block in enumerate(blocks):
        name = block.get("label") or block.get("blockId") or f"Block {index + 1}"
        check_typography(block, ("label",), index, name)
        if "presentation" in block:
            style = block["presentation"]
            if not isinstance(style, dict) or any(key in style and not isinstance(style[key], bool) for key in BLOCK_PRESENTATION_FLAGS):
                add("block_presentation", index, f"{name}: frame and label visibility must be on or off.")
            if isinstance(style, dict) and "headingSpacingMm" in style and not valid_heading_spacing(style["headingSpacingMm"]):
                add("heading_spacing", index, f"{name}: heading spacing must be between 0 and {MAX_HEADING_SPACING_MM} mm.")
        block_id = block.get("blockId") or ""
        binding = block.get("dbColumnBinding") or ""
        if not block_id.strip() or block_id in ids:
            add("block_id", index, f"{name}: block IDs must be nonempty and unique.")
        ids.add(block_id)
        if binding and binding in bindings:
            add("binding", index, f"{name}: column binding is already used.")
        if binding:
            bindings.add(binding)
        values = [block.get(k) for k in ("col0", "row0", "cols", "rows")]
        kind = block.get("blockType")
        if (not all(integer(n) for n in values) or kind not in ("GRID_MCQ", "GRID_DIGIT", "GRID_DATE", "GRID_NAME")):
            add("block_geometry", index, f"{name}: use whole cell positions and positive dimensions within the grid.")
            continue
        col0, row0, cols, rows = map(int, values)
        grouped = _is_grouped_date(block)
        if grouped and (cols != DATE_DIGIT_COUNT or rows != 10):
            add("block_geometry", index, f"{name}: a grouped date needs six digit columns and ten rows.")
            continue
        width = cols + (len(DATE_GROUP_BOUNDARIES) if grouped else 0)
        if col0 < 0 or row0 < 0 or cols < 1 or rows < 1 or col0 + width > g["gridCols"] or row0 + rows > g["gridRows"]:
            add("block_geometry", index, f"{name}: block is outside the grid.")
            continue
        if any(key in block and not valid_block_offset(block[key]) for key in ("offsetXMm", "offsetYMm")):
            add("block_offset", index, f"{name}: use finite X and Y offsets in millimetres.")
            continue
        first_col, target_cols = 0, cols
        if kind == "GRID_MCQ":
            options = studio_block_options(config, block)
            start = block.get("startQ", 1)
            end = block.get("endQ", start + rows - 1) if integer(start) else None
            if (not valid_studio_options(options) or cols != len(options) + 1
                    or not integer(start) or not integer(end) or start < 1 or end - start + 1 != rows):
                add("question_geometry", index, f"{name}: question range, rows, and option columns must agree.")
                continue
            answer_options.add(options)
            first_col, target_cols = 1, len(options)
            for q in range(int(start), int(end) + 1):
                if q in questions:
                    add("question_overlap", q, f"Question {q} appears in more than one block.")
                questions.add(q)
        target_count += target_cols * rows
        if target_count > 20000:
            add("layout_size", "", "Layout contains too many bubbles (maximum 20,000).")
            continue
        block_g = _block_geometry(g, block)
        ox, oy = _cell_origin(col0, row0, block_g)
        right = ox + width * g["cellWidthMm"]
        bottom = oy + rows * g["cellHeightMm"]
        if block_g is not g and (ox < -1e-6 or oy < -1e-6
                                 or right > g["pageWidthMm"] + 1e-6 or bottom > g["pageHeightMm"] + 1e-6):
            add("block_offset", index, f"{name}: the offset moves this block off the page.")
            continue
        valid.append(block)
        rects.append((index, ox, oy, right, bottom))
        design = _block_decoration_layout(block, g, block_typography, decorations)
        if design.frame:
            frame_areas.append((index, ox + design.left, oy + design.top, right, bottom, ox, oy))
        if decorations.get("digitBoxes") is True and kind in ("GRID_DIGIT", "GRID_DATE"):
            box_width, box_height = _digit_box_size(g, decorations)
            if box_width > g["cellWidthMm"] or box_height > g["pageHeightMm"]:
                add("writing_box_size", "", "Writing box width cannot exceed the digit-column width, and height must fit on the page.")
            else:
                top = oy - DIGIT_BOX_GAP_MM - box_height - DIGIT_BOX_STROKE_MM / 2
                inset = (g["cellWidthMm"] - box_width) / 2
                writing_boxes.append((index, (ox + inset, top, right - inset, oy - DIGIT_BOX_GAP_MM)))
        for col in range(target_cols):
            for row in range(rows):
                x, y = _cell_center(col0 + first_col + _digit_column_offset(block, col), row0 + row, block_g)
                bubbles.append((x, y, index))
    numeric = NUMERIC_OPTIONS in (config.get("options"), studio.get("optionSet"), *answer_options)
    if numeric and answer_options != {NUMERIC_OPTIONS}:
        add("question_geometry", "numeric_options", "Use 1234 for every question block in a numbered layout.")
    if expected_questions is not None and (not integer(expected_questions) or expected_questions < 1
            or len(questions) != expected_questions or any(q > expected_questions for q in questions)):
        add("question_coverage", "", f"Question blocks must cover questions 1–{expected_questions} exactly once.")
    for i, (index, x0, y0, x1, y1) in enumerate(rects):
        for other, a0, b0, a1, b1 in rects[i + 1:]:
            if x0 < a1 - 1e-6 and x1 > a0 + 1e-6 and y0 < b1 - 1e-6 and y1 > b0 + 1e-6:
                add("block_overlap", (index, other), f"{blocks[index].get('label', index)} overlaps {blocks[other].get('label', other)}. Move one block.")
    marks = []
    for row in _timing_rows(g, valid):
        cy = _cell_center(0, row, g)[1]
        for x in (g["fiducialInsetMm"], g["pageWidthMm"] - g["fiducialInsetMm"] - g["timingWidthMm"]):
            marks.append((x, cy - g["timingHeightMm"] / 2, x + g["timingWidthMm"], cy + g["timingHeightMm"] / 2))
    keepouts = []
    inset, size, pad = g["fiducialInsetMm"], g["fiducialMm"], g["fiducialKeepoutMm"]
    for x in (inset, g["pageWidthMm"] - inset - size):
        for y in (inset, g["pageHeightMm"] - inset - size):
            keepouts.append((x - pad, y - pad, x + size + pad, y + size + pad))
    def overlaps(a, b):
        return a[0] < b[2] - 1e-6 and a[2] > b[0] + 1e-6 and a[1] < b[3] - 1e-6 and a[3] > b[1] + 1e-6

    for index, box in writing_boxes:
        if (box[1] < 0 or any(other != index and overlaps(box, body) for other, *body in rects)
                or any(overlaps(box, mark) for mark in marks) or any(overlaps(box, zone) for zone in keepouts)):
            name = blocks[index].get("label") or blocks[index].get("blockId")
            add("writing_boxes", index, f"{name}: leave clear space above the number block for its writing boxes.")
    for index, left, top, right, bottom, x, y in frame_areas:
        outer = (left, top, right, bottom)
        wings = [(left, top, right, y)]
        if left < x:
            wings.append((left, y, x, bottom))
        if (min(left, top) < 0 or right > g["pageWidthMm"] + 1e-6 or bottom > g["pageHeightMm"] + 1e-6
                or any(overlaps(outer, mark) for mark in (*marks, *keepouts))
                or any(overlaps(wing, body) for wing in wings for other, *body in rects if other != index)
                or any(overlaps(outer, box) for other, box in writing_boxes if other != index)
                or any(other != index and overlaps(outer, (a, b, c, d)) for other, a, b, c, d, _, _ in frame_areas)):
            name = blocks[index].get("label") or blocks[index].get("blockId")
            add("block_frame", index, f"{name}: leave clear space for the frame. Move the block or reduce heading spacing.")
    if any(a0 <= x1 and a1 >= x0 and b0 <= y1 and b1 >= y0
           for a0, b0, a1, b1 in marks for x0, y0, x1, y1 in keepouts):
        add("timing_fiducial_overlap", "", "Timing tracks enter a corner marker's safety area. Move blocks away from the top and bottom edges or disable timing synchronization.")

    def intersects(x, y, rect):
        x0, y0, x1, y1 = rect
        return (x - max(x0, min(x, x1))) ** 2 + (y - max(y0, min(y, y1))) ** 2 <= radius ** 2

    buckets = defaultdict(list)
    diameter = radius * 2
    for x, y, index in bubbles:
        name = blocks[index].get("label") or blocks[index].get("blockId")
        if x - radius < 0 or x + radius > g["pageWidthMm"] or y - radius < 0 or y + radius > g["pageHeightMm"]:
            add("page_overflow", index, f"{name}: bubbles extend beyond the printed page.")
        if any(intersects(x, y, r) for r in marks):
            add("timing_overlap", index, f"{name}: bubbles touch a timing track. Move the block inward.")
        if any(intersects(x, y, r) for r in keepouts):
            add("fiducial_overlap", index, f"{name}: bubbles enter a corner marker's safety area.")
        bx, by = math.floor(x / diameter), math.floor(y / diameter)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for a, b, other in buckets[(bx + dx, by + dy)]:
                    if (x - a) ** 2 + (y - b) ** 2 <= diameter ** 2:
                        add("bubble_overlap", tuple(sorted((index, other))), f"{name}: bubbles touch or overlap another bubble.")
        buckets[(bx, by)].append((x, y, index))
    return problems


def validate_studio_layout(config: dict, expected_questions: int | None = None) -> None:
    problems = studio_layout_problems(config, expected_questions)
    if problems:
        raise ValueError("Layout quality check failed: " + "; ".join(item["message"] for item in problems[:10]))
