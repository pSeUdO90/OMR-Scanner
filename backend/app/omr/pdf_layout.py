"""Measured, editable layouts reconstructed from PDFs (no grid reflow)."""
from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
from io import BytesIO
import math
import os
import re
from pathlib import Path
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .studio_typography import installed_switzerland_face, printed_question_number, valid_question_number_digits

DPI = 200
_STYLES = ("regular", "bold", "italic", "bold-italic")
_FONT_CHOICES = {
    "sans": "sans", "serif": "serif", "mono": "mono",
    "switzerland": "sans", "georgia": "serif", "verdana": "sans", "calibri": "sans",
}
# The generic families keep their existing local PDF.js faces first. Named
# desktop families try their installed face before using a generic substitute.
_BUNDLED_FILES = {
    "sans": tuple(f"LiberationSans-{face}.ttf" for face in ("Regular", "Bold", "Italic", "BoldItalic")),
    "serif": tuple(f"FoxitSerif{face}.pfb" for face in ("", "Bold", "Italic", "BoldItalic")),
    "mono": tuple(f"FoxitFixed{face}.pfb" for face in ("", "Bold", "Italic", "BoldItalic")),
}
def _named_faces(name):
    return tuple(f"{name}{suffix}.ttf" for suffix in ("", " Bold", " Italic", " Bold Italic"))


_ARIAL = (("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"), _named_faces("Arial"))
_LOCAL_FILES = {
    "switzerland": _ARIAL,
    "georgia": (("georgia.ttf", "georgiab.ttf", "georgiai.ttf", "georgiaz.ttf"),
                _named_faces("Georgia"),
                ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf"), _named_faces("Times New Roman")),
    "verdana": (("verdana.ttf", "verdanab.ttf", "verdanai.ttf", "verdanaz.ttf"), _named_faces("Verdana"), *_ARIAL),
    "calibri": (("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf"),
                _named_faces("Calibri"),
                tuple(f"Carlito-{face}.ttf" for face in ("Regular", "Bold", "Italic", "BoldItalic")), *_ARIAL),
}
_DEJAVU_FILES = {
    "sans": tuple(f"DejaVuSans{face}.ttf" for face in ("", "-Bold", "-Oblique", "-BoldOblique")),
    "serif": tuple(f"DejaVuSerif{face}.ttf" for face in ("", "-Bold", "-Italic", "-BoldItalic")),
    "mono": tuple(f"DejaVuSansMono{face}.ttf" for face in ("", "-Bold", "-Oblique", "-BoldOblique")),
}
_FRONTEND_DIR = Path(__file__).resolve().parents[3] / "frontend"
_FONT_DIRS = tuple(_FRONTEND_DIR / folder / "layout-lab/pdf-assets/standard_fonts" for folder in ("public", "dist"))


def _validate_font(value):
    if not isinstance(value, str) or value not in _FONT_CHOICES:
        raise ValueError("Invalid font family")


def _validate_style(value):
    if not isinstance(value, str) or value not in _STYLES:
        raise ValueError("Invalid font style")


@lru_cache(maxsize=1)
def _local_switzerland_faces():
    # Swiss faces may have shortened filenames. Match the font's own family
    # metadata in standard install locations; never open a path from a project.
    if sys.platform == "win32":
        roots = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"]
        if os.environ.get("LOCALAPPDATA"):
            roots.append(Path(os.environ["LOCALAPPDATA"]) / "Microsoft/Windows/Fonts")
    elif sys.platform == "darwin":
        roots = [Path("/Library/Fonts"), Path("/System/Library/Fonts"), Path.home() / "Library/Fonts"]
    else:
        roots = [Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))) / "fonts",
                 Path.home() / ".fonts", Path("/usr/local/share/fonts"), Path("/usr/share/fonts")]
    faces = {}
    for root in roots:
        try:
            for path in root.rglob("*"):
                if path.suffix.lower() not in {".ttf", ".otf"}:
                    continue
                try:
                    family, face = ImageFont.truetype(str(path), 12).getname()
                except OSError:
                    continue
                family = re.sub(r"[^a-z]+", " ", family.lower()).strip()
                family_match = re.fullmatch(
                    r"switzerland(?: family| condensed)?(?: (regular|roman|normal|book|plain|bold ?italic|bold ?oblique|bold|black|heavy|italic|oblique))?",
                    family,
                )
                if not family_match:
                    continue
                face = family_match[1] or face.lower()
                if re.search(r"bold|heavy|black", face):
                    style = "bold-italic" if re.search(r"italic|oblique", face) else "bold"
                elif re.search(r"italic|oblique", face):
                    style = "italic"
                elif face in {"regular", "roman", "normal", "book", "plain"}:
                    style = "regular"
                else:
                    continue
                faces.setdefault(style, path)
                if len(faces) == len(_STYLES):
                    return faces
        except OSError:
            continue
    return faces


@lru_cache(maxsize=256)
def _layout_font(family, pixels, style):
    index = _STYLES.index(style)
    if family == "switzerland":
        local = installed_switzerland_face(style) or _local_switzerland_faces().get(style)
        if local:
            try:
                return ImageFont.truetype(BytesIO(Path(local).read_bytes()), pixels)
            except OSError:
                pass
    for group in _LOCAL_FILES.get(family, ()):
        try:
            return ImageFont.truetype(group[index], pixels)
        except OSError:
            continue
    generic = _FONT_CHOICES[family]
    bundled = _BUNDLED_FILES[generic][index]
    for directory in _FONT_DIRS:
        try:
            # FreeType otherwise holds a handle to the file while cached, which
            # prevents Windows from replacing served assets during a rebuild.
            return ImageFont.truetype(BytesIO((directory / bundled).read_bytes()), pixels)
        except OSError:
            continue
    base = {"sans": "Sans", "serif": "Serif", "mono": "Mono"}[generic]
    variant = ("Regular", "Bold", "Italic", "BoldItalic")[index]
    names = [f"Liberation{base}-{variant}.ttf", _DEJAVU_FILES[generic][index], _DEJAVU_FILES["sans"][index]]
    for name in names:
        try:
            return ImageFont.truetype(name, pixels)
        except OSError:
            continue
    return ImageFont.load_default(size=pixels)


def _number(value, label, low, high, *, integer=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high or integer and int(value) != value:
        raise ValueError(f"Invalid {label}")
    return value


def _string(value, label, limit=200):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"Invalid {label}")
    return value


def _offsets(block, key, count, pitch):
    offsets = block.get(key, [])
    if not isinstance(offsets, list) or len(offsets) > count:
        raise ValueError("Invalid bubble offsets")
    values = [float(_number(n, "bubble offset", 0, 1500)) for n in offsets]
    while len(values) < count:
        values.append(values[-1] + pitch if values else 0)
    if values[0] != 0 or any(b <= a for a, b in zip(values, values[1:])):
        raise ValueError("Bubble offsets must start at zero and increase")
    return values


def validate_pdf_project(raw: dict) -> dict:
    if not isinstance(raw, dict) or raw.get("kind") != "omr-layout-lab" or raw.get("version") != 1:
        raise ValueError("Expected an OMR Layout Lab project, version 1")
    p = deepcopy(raw)
    _string(p.get("title"), "layout title", 200)
    if not p["title"].strip():
        raise ValueError("Layout name is required")
    page = p.get("page") or {}
    if not isinstance(page, dict):
        raise ValueError("Invalid page dimensions")
    w = _number(page.get("width"), "page width", 40, 600)
    h = _number(page.get("height"), "page height", 40, 600)
    if w * h * (DPI / 25.4) ** 2 > 8_000_000:
        raise ValueError("This page is too large for server rendering (maximum 8 megapixels at 200 DPI)")
    blocks = p.get("blocks")
    if not isinstance(blocks, list) or not 1 <= len(blocks) <= 100:
        raise ValueError("Include between 1 and 100 bubble blocks")
    ids, questions, option_sets, total_targets = set(), set(), set(), 0
    for b in blocks:
        if not isinstance(b, dict):
            raise ValueError("Invalid block")
        block_id = _string(b.get("id"), "block ID", 150)
        if not block_id or block_id in ids:
            raise ValueError("Block IDs must be unique")
        ids.add(block_id)
        _string(b.get("name"), "block name", 200)
        _string(b.get("binding"), "block binding", 150)
        kind = b.get("kind")
        if kind not in {"mcq", "digit", "date", "name", "choice"}:
            raise ValueError("Unknown bubble block type")
        if not isinstance(b.get("enabled"), bool):
            raise ValueError("Invalid block visibility")
        rows = int(_number(b.get("rows"), "row count", 1, 300, integer=True))
        cols = int(_number(b.get("cols"), "column count", 1, 40, integer=True))
        total_targets += rows * cols
        if total_targets > 15000:
            raise ValueError("Too many bubble targets")
        for key in ("x", "y"):
            _number(b.get(key), "bubble position", 0, max(w, h))
        for key in ("bubbleWidth", "bubbleHeight", "pitchX", "pitchY"):
            _number(b.get(key), "bubble geometry", .3, 50)
        b["rowOffsets"] = _offsets(b, "rowOffsets", rows, b["pitchY"])
        b["colOffsets"] = _offsets(b, "colOffsets", cols, b["pitchX"])
        labels = b.get("rowLabels")
        if not isinstance(labels, list) or len(labels) != rows or any(not isinstance(v, str) or len(v) > 40 for v in labels):
            raise ValueError("Every row must have a label")
        options = _string(b.get("options"), "answer options", 40)
        first = int(_number(b.get("firstQuestion"), "first question", 1, 10000, integer=True))
        if not b["enabled"]:
            continue
        if b["x"] - b["bubbleWidth"]/2 < 0 or b["x"] + b["colOffsets"][-1] + b["bubbleWidth"]/2 > w or b["y"] - b["bubbleHeight"]/2 < 0 or b["y"] + b["rowOffsets"][-1] + b["bubbleHeight"]/2 > h:
            raise ValueError(f"{b['name']}: bubbles extend beyond the page")
        if any(v < b["bubbleHeight"] + .1 - 1e-6 for v in np.diff(b["rowOffsets"])) or any(v < b["bubbleWidth"] + .1 - 1e-6 for v in np.diff(b["colOffsets"])):
            raise ValueError(f"{b['name']}: neighbouring bubbles overlap")
        if kind == "mcq":
            if len(options) != cols or (options != "1234" and (len(set(options)) != cols or any(ch not in "ABCDEF" for ch in options))):
                raise ValueError("Answer blocks must use 1234 or distinct A-F options, one per column")
            option_sets.add(options)
            for q in range(first, first + rows):
                if q in questions:
                    raise ValueError("Question ranges overlap")
                questions.add(q)
        if kind in {"digit", "date"} and (rows != 10 or set(labels) != set("0123456789")):
            raise ValueError("Digit/date grids need all digits 0-9 exactly once, in their printed order")
    if not questions or len(questions) > 300 or questions != set(range(1, len(questions)+1)) or len(option_sets) != 1:
        raise ValueError("Use one option set and cover questions 1 through the total exactly once (maximum 300)")
    marks = p.get("marks")
    if not isinstance(marks, list) or len(marks) > 200:
        raise ValueError("Invalid alignment marks")
    quadrants = {}
    for m in marks:
        if not isinstance(m, dict) or m.get("kind") not in {"fiducial", "timing"}:
            raise ValueError("Invalid alignment mark")
        _string(m.get("id"), "mark ID", 150)
        for key in ("x", "y"):
            _number(m.get(key), "marker position", 0, max(w, h))
        for key in ("width", "height"):
            _number(m.get(key), "marker size", .5, 20)
        if m["x"]+m["width"] > w or m["y"]+m["height"] > h:
            raise ValueError("Alignment marks must fit on the page")
        cx, cy = m["x"]+m["width"]/2, m["y"]+m["height"]/2
        if m["kind"] == "fiducial":
            if not .72 <= m["width"]/m["height"] <= 1.38:
                raise ValueError("Corner markers must be approximately square")
            if not (cx < .2*w or cx > .8*w) or not (cy < .2*h or cy > .8*h):
                raise ValueError("Place corner markers near the four page corners")
            key = (cx > w/2, cy > h/2)
            if key in quadrants:
                raise ValueError("Use exactly one alignment marker in each corner")
            quadrants[key] = m
    if len(quadrants) != 4:
        raise ValueError("Add four corner alignment markers before saving this layout for OMR evaluation")
    texts, rules = p.get("texts"), p.get("rules")
    if not isinstance(texts, list) or len(texts) > 1800 or not isinstance(rules, list) or len(rules) > 200:
        raise ValueError("Too many text or line elements")
    if "typography" in p:
        typography = p["typography"]
        if not isinstance(typography, dict):
            raise ValueError("Invalid typography settings")
        for key in ("questionFont", "labelFont"):
            if key in typography:
                _validate_font(typography[key])
        for key in ("questionSizeMm", "labelSizeMm"):
            if key in typography:
                _number(typography[key], "grid font size", .8, 8)
        for key in ("questionStyle", "labelStyle"):
            if key in typography:
                _validate_style(typography[key])
        if "questionNumberOffsetMm" in typography:
            _number(typography["questionNumberOffsetMm"], "question number offset", -2, 8)
        if "questionNumberDigits" in typography and not valid_question_number_digits(typography["questionNumberDigits"]):
            raise ValueError("Question numbers must use two or three digits.")
    for t in texts:
        if not isinstance(t, dict):
            raise ValueError("Invalid text element")
        _string(t.get("id"), "text ID", 150); _string(t.get("text"), "text", 2000)
        _number(t.get("size"), "font size", .5, 100)
        if "font" in t:
            _validate_font(t["font"])
        _number(t.get("width"), "text width", 0, 2000)
        for key in ("x", "y"):
            _number(t.get(key), "text position", -100, 1500)
        if "style" in t:
            _validate_style(t["style"])
        if ("style" not in t or "bold" in t) and not isinstance(t.get("bold"), bool):
            raise ValueError("Invalid font weight")
    for r in rules:
        if not isinstance(r, dict):
            raise ValueError("Invalid line element")
        _string(r.get("id"), "line ID", 150)
        for key in ("x1", "y1", "x2", "y2"):
            _number(r.get(key), "line position", -100, 1500)
        _number(r.get("stroke"), "line thickness", .05, 5)
    # References are passive PNG/JPEG data, never remote URLs or SVG markup.
    background = p.get("background", "")
    if not isinstance(background, str) or len(background) > 12000000 or background and not re.fullmatch(r"data:image/(png|jpeg);base64,[A-Za-z0-9+/=]+",background):
        raise ValueError("Invalid reference image")
    source = p.get("source") or {}
    if not isinstance(source, dict):
        raise ValueError("Invalid source metadata")
    _string(source.get("filename"), "source filename", 250)
    _number(source.get("page"), "source page", 1, 5000, integer=True)
    _number(source.get("pages"), "source page count", source["page"], 5000, integer=True)
    if not isinstance(p.get("notes"),list) or len(p["notes"])>100 or any(not isinstance(n,str) or len(n)>2000 for n in p["notes"]):
        raise ValueError("Invalid analysis notes")
    active = [b for b in blocks if b["enabled"]]
    for i, a in enumerate(active):
        ax0, ay0 = a["x"]-a["bubbleWidth"]/2, a["y"]-a["bubbleHeight"]/2
        ax1, ay1 = a["x"]+a["colOffsets"][-1]+a["bubbleWidth"]/2, a["y"]+a["rowOffsets"][-1]+a["bubbleHeight"]/2
        for b in active[i+1:]:
            if ax0 < b["x"]+b["colOffsets"][-1]+b["bubbleWidth"]/2 and ax1 > b["x"]-b["bubbleWidth"]/2 and ay0 < b["y"]+b["rowOffsets"][-1]+b["bubbleHeight"]/2 and ay1 > b["y"]-b["bubbleHeight"]/2:
                raise ValueError("Bubble blocks overlap")
        for x, y, _, _ in _targets(a):
            for m in marks:
                dx = x-max(m["x"], min(x, m["x"]+m["width"]))
                dy = y-max(m["y"], min(y, m["y"]+m["height"]))
                if (dx/(a["bubbleWidth"]/2))**2 + (dy/(a["bubbleHeight"]/2))**2 <= 1:
                    raise ValueError("A bubble touches an alignment/timing marker")
            for line in rules:
                # Scale the segment into the bubble's unit circle, including
                # half the printed stroke, then find its nearest point.
                rx = a["bubbleWidth"]/2 + line["stroke"]/2
                ry = a["bubbleHeight"]/2 + line["stroke"]/2
                sx, sy = (line["x1"]-x)/rx, (line["y1"]-y)/ry
                dx, dy = (line["x2"]-line["x1"])/rx, (line["y2"]-line["y1"])/ry
                length = dx*dx + dy*dy
                t = max(0, min(1, -(sx*dx+sy*dy)/length)) if length else 0
                if (sx+t*dx)**2 + (sy+t*dy)**2 <= 1:
                    raise ValueError(f"{a['name']}: a bubble touches a printed line or frame")
    return p


def _targets(block):
    for r in range(block["rows"]):
        for c in range(block["cols"]):
            yield block["x"]+block["colOffsets"][c], block["y"]+block["rowOffsets"][r], r, c


def config_from_pdf_project(raw, slug="imported-pdf"):
    p = validate_pdf_project(raw)
    w, h = p["page"]["width"], p["page"]["height"]
    blocks = [b for b in p["blocks"] if b["enabled"]]
    questions, digits = [], {}
    def target(x, y, b):
        return {"x": x/w, "y": y/h, "r": min(b["bubbleWidth"], b["bubbleHeight"])/2/min(w,h), "rx": b["bubbleWidth"]/2/w, "ry": b["bubbleHeight"]/2/h}
    for b in blocks:
        if b["kind"] == "mcq":
            for r in range(b["rows"]):
                options = [dict(label=letter, **target(b["x"]+b["colOffsets"][c],b["y"]+b["rowOffsets"][r],b)) for c, letter in enumerate(b["options"])]
                questions.append({"number": b["firstQuestion"]+r, "options": options})
        elif b["kind"] in {"digit", "date"}:
            binding = b["binding"].lower()
            role = "roll" if "roll" in binding else "test_id" if "test_id" in binding else "test_no" if "test_no" in binding else "date" if b["kind"] == "date" else None
            if role:
                if role in digits:
                    raise ValueError(f"Only one grid may be bound to {role}")
                bubbles = [dict(col=c, digit=b["rowLabels"][r], **target(x,y,b)) for x,y,r,c in _targets(b)]
                digits[role] = {"cols": b["cols"], "bubbles": bubbles}
    fiducials = [m for m in p["marks"] if m["kind"] == "fiducial"]
    centers = [[(m["x"]+m["width"]/2)/w,(m["y"]+m["height"]/2)/h] for m in fiducials]
    return {"name":p["title"], "slug":slug, "description":"Imported PDF layout with measured bubble geometry", "pdf_project":p, "pdf_import":True,
            "page_width_mm":w, "page_height_mm":h, "page_width":round(w*DPI/25.4), "page_height":round(h*DPI/25.4), "dpi":DPI,
            "studio_geometry":{"pageWidthMm":w,"pageHeightMm":h,"fiducialMm":float(np.median([m['width'] for m in fiducials]))},
            "pdf_fiducials":centers, "total_questions":len(questions), "options":next(b["options"] for b in blocks if b["kind"]=="mcq"),
            "questions":sorted(questions,key=lambda q:q["number"]), "blocks":[], "default_maps":[{"subject":"Paper","code":"PAP","start_q":1,"end_q":len(questions)}], **digits}


def generate_pdf_layout_sheet(layout, roll="", answers=None, *, test_id="", test_no="", exam_date=""):
    from .generator import date_digits
    from .studio_options import option_is_marked
    p = validate_pdf_project(layout["pdf_project"])
    scale = DPI/25.4
    image = Image.new("RGB", (round(p["page"]["width"]*scale),round(p["page"]["height"]*scale)), "white")
    draw = ImageDraw.Draw(image)
    typography = p.get("typography", {})
    label_font = typography.get("labelFont", "sans")
    question_font = typography.get("questionFont", "sans")

    def text(value,x,y,size,style="regular",anchor="ls",width=0,family="sans"):
        value=str(value)
        if "\n" in value:
            for row,line in enumerate(value.replace("\r\n","\n").split("\n")):
                text(line,x,y+row*size*1.2,size,style,anchor,width,family)
            return
        selected=_layout_font(family,max(1,round(size*scale)),style)
        if width > 0 and value.strip():
            advance=draw.textlength(value,font=selected)
            if advance <= 0:
                return
            bounds=draw.textbbox((0,0),value,font=selected,anchor="ls")
            left,top=min(0,bounds[0]),bounds[1]
            natural_width=max(1,math.ceil(max(advance,bounds[2])-left))
            natural_height=max(1,math.ceil(bounds[3]-top))
            if natural_width*natural_height > 10_000_000:
                raise ValueError("Text is too large to render; split it into smaller elements")
            layer=Image.new("RGBA",(natural_width,natural_height))
            ImageDraw.Draw(layer).text((-left,-top),value,fill="black",font=selected,anchor="ls")
            factor=width*scale/advance
            layer=layer.resize((max(1,round(natural_width*factor)),natural_height),Image.Resampling.LANCZOS)
            image.paste(layer,(round(x*scale+left*factor),round(y*scale+top)),layer)
        else:
            draw.text((x*scale,y*scale),value,fill="black",font=selected,anchor=anchor)
    for r in p["rules"]:
        draw.line(tuple(v*scale for v in (r["x1"],r["y1"],r["x2"],r["y2"])),fill="black",width=max(1,round(r["stroke"]*scale)))
    for m in p["marks"]:
        draw.rectangle((m["x"]*scale,m["y"]*scale,(m["x"]+m["width"])*scale,(m["y"]+m["height"])*scale),fill="black")
    for t in p["texts"]:
        style = t.get("style", "bold" if t.get("bold") else "regular")
        text(t["text"],t["x"],t["y"],t["size"],style,width=t["width"],family=t.get("font", label_font))
    for b in p["blocks"]:
        if not b["enabled"]:
            continue
        binding=b["binding"].lower()
        digits=(roll if "roll" in binding else test_id if "test_id" in binding else test_no if "test_no" in binding else date_digits(exam_date,b["cols"]) if b["kind"]=="date" and exam_date else "")
        default_size = max(1.5,min(2.7,b["bubbleHeight"]*.7))
        label_size = typography.get("labelSizeMm", default_size)
        is_answer_grid = b["kind"] == "mcq"
        row_size = typography.get("questionSizeMm", default_size) if is_answer_grid else label_size
        row_font = question_font if is_answer_grid else label_font
        row_style = typography.get("questionStyle" if is_answer_grid else "labelStyle", "regular")
        if b["kind"] in {"mcq","choice"}:
            for c, value in enumerate(b["options"][:b["cols"]]):
                text(value,b["x"]+b["colOffsets"][c],b["y"]-b["bubbleHeight"]/2-1.8,label_size,
                     typography.get("labelStyle", "bold"),"ms",family=label_font)
        offset = typography.get("questionNumberOffsetMm", 0) if is_answer_grid else 0
        gutter = max(.35, row_size * .1 if row_style in {"italic", "bold-italic"} else 0)
        row_x = b["x"]-b["bubbleWidth"]/2-(max(gutter, 2+offset) if offset < 0 else 2+offset)
        for r in range(b["rows"]):
            label = printed_question_number(b["firstQuestion"] + r, typography, default_digits=1) if is_answer_grid else b["rowLabels"][r]
            text(label,row_x,b["y"]+b["rowOffsets"][r]+row_size*.35,row_size,row_style,"rs",family=row_font)
        for x,y,r,c in _targets(b):
            filled = b["kind"]=="mcq" and option_is_marked(b["options"][c], (answers or {}).get(b["firstQuestion"]+r))
            filled |= b["kind"] in {"digit","date"} and c<len(digits) and digits[c]==b["rowLabels"][r]
            draw.ellipse(((x-b["bubbleWidth"]/2)*scale,(y-b["bubbleHeight"]/2)*scale,(x+b["bubbleWidth"]/2)*scale,(y+b["bubbleHeight"]/2)*scale),outline="black",fill="black" if filled else None,width=max(1,round(.15*scale)))
            if not filled:
                if b["kind"] in {"mcq", "choice"}:
                    value = b["options"][c] if c < len(b["options"]) else str(c + 1)
                else:
                    value = b["rowLabels"][r]
                if not re.fullmatch(r"[A-Za-z0-9]{1,2}", value):
                    continue
                size = min(b["bubbleWidth"], b["bubbleHeight"]) * scale / (2 if len(value) == 1 else 3)
                if size >= 4:
                    font = _layout_font("sans", round(size), "regular")
                    draw.text((x * scale, y * scale + size * .36), value,
                              fill="#b8b8b8", font=font, anchor="ms")
    return cv2.cvtColor(np.asarray(image),cv2.COLOR_RGB2BGR)
