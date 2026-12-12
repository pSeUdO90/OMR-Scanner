"""Parse exported OMR Studio JSON (full snapshot or mapping-only)."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from ..schemas import StudioLayoutIn
from .studio_options import DEFAULT_OPTIONS, LETTER_OPTIONS, NUMERIC_OPTIONS, valid_studio_options
from .studio_render import DATE_DIGIT_COUNT, _geo, _is_grouped_date, _origin, valid_block_offset

VALID_BLOCK_TYPES = {"GRID_MCQ", "GRID_DIGIT", "GRID_DATE", "GRID_NAME"}

_DEFAULT_GEOMETRY = {
    "pageWidthMm": 210,
    "pageHeightMm": 297,
    "cellMm": 6.5,
    "gridCols": 32,
    "gridRows": 45,
    "bubbleDiameterMm": 4.5,
    "bubbleGapMm": 1,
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
    "contentCol0": 3,
    "contentCol1": 28,
    "contentRow0": 3,
    "contentRow1": 41,
}

_DEFAULT_CONFIG = {
    "title": "Imported OMR",
    "questionCount": 100,
    "questionColumns": 4,
    "optionSet": DEFAULT_OPTIONS,
    "rollCols": 8,
    "subjectCols": 3,
    "seriesCols": 3,
}


def _num(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _int(value: Any, default: int) -> int:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return int(default)


def _as_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _read_options(value: Any) -> str | None:
    if isinstance(value, list) and all(type(ch) in (str, int) for ch in value):
        value = "".join(map(str, value))
    if isinstance(value, str):
        options = value.strip().upper()
        if valid_studio_options(options):
            return options
        if any(ch.isdigit() for ch in options):
            raise ValueError("Numeric answer options must be exactly 1234.")
    return None


def _declared_options(*values: Any) -> str | None:
    return next((options for value in values if (options := _read_options(value))), None)


def _options_from_targets(item: dict, option_count: int | None) -> str | None:
    targets = item.get("targets")
    if not isinstance(targets, list):
        return None
    columns: dict[int, str] = {}
    for raw in targets:
        target = _as_dict(raw)
        col = _as_dict(target.get("gridPosition")).get("col")
        value = str(target.get("value", "")).strip().upper()
        if type(col) is not int or len(value) != 1 or value not in LETTER_OPTIONS + NUMERIC_OPTIONS:
            continue
        if col in columns and columns[col] != value:
            return None
        columns[col] = value
    ordered = sorted(columns)
    if (not ordered or option_count is not None and len(ordered) != option_count
            or ordered != list(range(ordered[0], ordered[0] + len(ordered)))):
        return None
    return _read_options("".join(columns[col] for col in ordered))


def _geometry_from_mapping(mapping: dict) -> dict:
    meta = _as_dict(mapping.get("documentMetadata"))
    page = _as_dict(meta.get("pageSize"))
    grid = _as_dict(meta.get("grid"))
    geo = deepcopy(_DEFAULT_GEOMETRY)
    geo["pageWidthMm"] = _num(page.get("widthMm"), geo["pageWidthMm"])
    geo["pageHeightMm"] = _num(page.get("heightMm"), geo["pageHeightMm"])
    if grid:
        geo["cellMm"] = _num(grid.get("cellMm"), geo["cellMm"])
        geo["cellWidthMm"] = _num(grid.get("cellWidthMm"), geo["cellMm"])
        geo["cellHeightMm"] = _num(grid.get("cellHeightMm"), geo["cellMm"])
        for axis in ("X", "Y"):
            if grid.get(f"origin{axis}Mm") is not None:
                geo[f"gridOrigin{axis}Mm"] = grid[f"origin{axis}Mm"]
        geo["gridCols"] = max(8, _int(grid.get("columns"), geo["gridCols"]))
        geo["gridRows"] = max(8, _int(grid.get("rows"), geo["gridRows"]))
        geo["bubbleDiameterMm"] = _num(grid.get("bubbleDiameterMm"), geo["bubbleDiameterMm"])
    return geo


def _grid_origin(geo: dict) -> tuple[float, float]:
    return _origin(_geo({"studio_geometry": geo}))


def _blocks_from_mapping(mapping: dict, geo: dict, default_options: str | None) -> list[dict]:
    data_blocks = mapping.get("dataBlocks")
    if not isinstance(data_blocks, list) or not data_blocks:
        raise ValueError("OMR JSON has no dataBlocks")
    page_w = _num(geo.get("pageWidthMm"), 210)
    page_h = _num(geo.get("pageHeightMm"), 297)
    cell_x = max(0.1, _num(geo.get("cellWidthMm", geo.get("cellMm")), 6.5))
    cell_y = max(0.1, _num(geo.get("cellHeightMm", geo.get("cellMm")), 6.5))
    ox, oy = _grid_origin(geo)
    blocks: list[dict] = []
    next_q = 1
    for index, raw in enumerate(data_blocks, start=1):
        item = _as_dict(raw)
        bounds = _as_dict(item.get("boundsRelative"))
        dx, dy = item.get("offsetXMm", 0), item.get("offsetYMm", 0)
        if (not valid_block_offset(dx) or not valid_block_offset(dy)
                or abs(dx) > page_w or abs(dy) > page_h):
            raise ValueError("Block offsets must be finite and within the page dimensions.")
        x_mm = _num(bounds.get("xPct"), 0) / 100.0 * page_w - dx
        y_mm = _num(bounds.get("yPct"), 0) / 100.0 * page_h - dy
        w_mm = _num(bounds.get("widthPct"), 0) / 100.0 * page_w
        h_mm = _num(bounds.get("heightPct"), 0) / 100.0 * page_h
        col0 = max(0, int(round((x_mm - ox) / cell_x)))
        row0 = max(0, int(round((y_mm - oy) / cell_y)))
        cols = max(1, int(round(w_mm / cell_x)) if w_mm else 1)
        rows = max(1, int(round(h_mm / cell_y)) if h_mm else 1)
        dims = _as_dict(item.get("dimensions"))
        block_type = str(item.get("blockType") or "GRID_DIGIT")
        if block_type not in VALID_BLOCK_TYPES:
            block_type = "GRID_DIGIT"
        block_id = str(item.get("blockId") or f"block_{index}")
        binding = str(item.get("dbColumnBinding") or "")
        rows = max(1, _int(dims.get("rows"), rows))
        dim_cols = _int(dims.get("cols"), cols)
        options = DEFAULT_OPTIONS
        start_q = None
        end_q = None
        if block_type == "GRID_MCQ":
            option_count = _int(dims.get("cols"), 0)
            option_count = option_count if option_count > 0 else None
            explicit = _declared_options(
                item.get("options"), item.get("optionSet"), item.get("optionLabels"),
                item.get("optionHeaders"), item.get("headers"),
            )
            matching_default = default_options and (option_count is None or len(default_options) == option_count)
            options = (
                explicit
                or _options_from_targets(item, option_count)
                or (default_options if matching_default else None)
                or LETTER_OPTIONS[:min(6, option_count or (cols - 1 if cols > 1 else 4))]
            )
            cols = 1 + len(options)
            start_q = next_q
            end_q = next_q + rows - 1
            next_q = end_q + 1
            if not binding:
                binding = f"student_responses.q_{start_q:02d}_to_{end_q:02d}"
        else:
            cols = _int(dims.get("cols"), DATE_DIGIT_COUNT) if _is_grouped_date(item) else max(1, dim_cols or cols)
        blocks.append(
            {
                "id": block_id,
                "blockId": block_id,
                "dbColumnBinding": binding,
                "blockType": block_type,
                "label": str(item.get("label") or block_id.replace("_", " ").title()),
                "col0": col0,
                "row0": row0,
                "cols": cols,
                "rows": rows,
                **({"dateGrouped": True} if _is_grouped_date(item) else {}),
                **({"options": options, "startQ": start_q, "endQ": end_q} if block_type == "GRID_MCQ" else {}),
                **{key: item[key] for key in ("labelFont", "labelSizeMm", "labelStyle", "labelAlign", "offsetXMm", "offsetYMm", "presentation")
                   if key in item},
            }
        )
    return blocks


def _config_from_blocks(blocks: list[dict], title: str) -> dict:
    config = deepcopy(_DEFAULT_CONFIG)
    config["title"] = title or config["title"]
    mcq = [b for b in blocks if b.get("blockType") == "GRID_MCQ"]
    if mcq:
        ends = [_int(b.get("endQ"), 0) for b in mcq]
        config["questionCount"] = max(10, max(ends) if ends else 10)
        config["questionColumns"] = max(1, min(6, len(mcq)))
    roll = next((b for b in blocks if "roll" in str(b.get("blockId") or "").lower()), None)
    if roll:
        config["rollCols"] = max(4, min(12, _int(roll.get("cols"), 8)))
    subject = next((b for b in blocks if "subject" in str(b.get("blockId") or "").lower()), None)
    if subject:
        config["subjectCols"] = max(2, min(6, _int(subject.get("cols"), 3)))
    series = next((b for b in blocks if "series" in str(b.get("blockId") or "").lower()), None)
    if series:
        config["seriesCols"] = max(2, min(6, _int(series.get("cols"), 3)))
    return config


def studio_payload_from_json(data: Any) -> StudioLayoutIn:
    if not isinstance(data, dict):
        raise ValueError("OMR JSON must be an object")
    nested = data.get("layout") if isinstance(data.get("layout"), dict) else None
    if nested:
        data = nested

    mapping = _as_dict(data.get("mapping"))
    if not mapping and "documentMetadata" in data and "dataBlocks" in data:
        mapping = data

    mapping_config = _as_dict(mapping.get("config") or mapping.get("studio_config"))
    config = {**mapping_config, **_as_dict(data.get("config") or data.get("studio_config"))}
    meta = _as_dict(mapping.get("documentMetadata"))
    default_options = _declared_options(
        config.get("optionSet"), data.get("options"), config.get("options"), data.get("optionSet"),
        mapping.get("optionSet"), mapping.get("options"), meta.get("optionSet"), meta.get("options"),
    )
    geometry = _as_dict(data.get("geometry") or data.get("studio_geometry"))
    blocks = data.get("blocks") if isinstance(data.get("blocks"), list) else None
    if blocks is None:
        blocks = data.get("studio_blocks") if isinstance(data.get("studio_blocks"), list) else []

    if not blocks:
        if not mapping.get("dataBlocks"):
            raise ValueError("Unrecognized OMR JSON. Export from OMR Studio or include config, geometry, and blocks.")
        if not geometry:
            geometry = _geometry_from_mapping(mapping)
        else:
            merged = deepcopy(_DEFAULT_GEOMETRY)
            merged.update(geometry)
            geometry = merged
        blocks = _blocks_from_mapping(mapping, geometry, default_options)
        title = str(config.get("title") or data.get("name") or "Imported OMR")
        config = {**_config_from_blocks(blocks, title), **config, "title": title}
    else:
        merged_geo = deepcopy(_DEFAULT_GEOMETRY)
        merged_geo.update(geometry)
        geometry = merged_geo
        merged_cfg = deepcopy(_DEFAULT_CONFIG)
        merged_cfg.update(config)
        config = merged_cfg

    title = str(config.get("title") or data.get("name") or "Imported OMR").strip() or "Imported OMR"
    config["title"] = title
    question_count = max(10, min(200, _int(config.get("questionCount"), 100)))
    config["questionCount"] = question_count
    options = default_options or _declared_options(*(
        _as_dict(block).get("options") for block in blocks if _as_dict(block).get("blockType") == "GRID_MCQ"
    )) or DEFAULT_OPTIONS
    config["optionSet"] = options

    return StudioLayoutIn(
        name=title,
        description=str(data.get("description") or "Imported OMR JSON"),
        total_questions=question_count,
        options=options,
        config=config,
        geometry=geometry,
        blocks=blocks,
        mapping=mapping,
        thumbnail_base64=str(data.get("thumbnail_base64") or ""),
    )
