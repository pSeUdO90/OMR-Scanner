import base64
import json
import re
import shutil
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, Request
from fastapi.responses import FileResponse, StreamingResponse
from PIL import Image
from sqlalchemy import func
from sqlalchemy.orm import Session, object_session

from ..database import UPLOAD_DIR, get_db
from ..permissions import require_resource_permission
from ..models import Exam, OmrLayout
from ..omr.analyze import analyze_layout_config, analysis_from_blocks
from ..omr.a4_pdf import sheet_bgr_to_a4_pdf
from ..omr.generator import generate_designed_sheet, uses_regenerated_studio_sheet
from ..omr.studio_options import NUMERIC_OPTIONS, studio_block_options
from ..omr.studio_render import DPI, MM_PER_INCH, _geo, generate_studio_sheet
from ..omr.studio_validation import validate_studio_layout
from ..omr.layouts import (
    RETIRED_LAYOUT_SLUGS,
    a4_design_layout,
    apply_blocks_to_config,
    custom_grid_layout,
    layout_preview,
    normalize_layout_options,
    predefined_a4_blocks,
)
from ..omr.processor import load_image, parse_layout, save_image
from ..omr.sample_file import sample_to_image_bytes
from ..omr.studio_json import studio_payload_from_json
from ..omr.pdf_layout import config_from_pdf_project, generate_pdf_layout_sheet
from ..schemas import LayoutDesignIn, LayoutOut, StudioLayoutIn

router = APIRouter(prefix="/api/layouts", tags=["layouts"], dependencies=[Depends(require_resource_permission)])
LAYOUT_IN_USE = "Layout Associated with Exam. Cannot be Modified"


def _layout_in_use(db: Session, layout_id: int) -> bool:
    return db.query(Exam).filter(Exam.layout_id == layout_id).first() is not None


def _sample_rev(path: str) -> int:
    try:
        return int(Path(path).stat().st_mtime_ns)
    except OSError:
        return 0


def _in_use_layout_ids(db: Session) -> set[int]:
    return {row[0] for row in db.query(Exam.layout_id).distinct().all()}


def _layout_out(
    row: OmrLayout,
    *,
    with_image: bool = False,
    image=None,
    in_use_ids: set[int] | None = None,
) -> LayoutOut:
    config = json.loads(row.config_json)
    item = LayoutOut.model_validate(row)
    item.preview = layout_preview(
        config,
        slug=row.slug,
        total_questions=row.total_questions,
        options=row.options,
    )
    item.has_sample = bool((getattr(row, "sample_path", "") or "").strip() and Path(row.sample_path).exists())
    item.is_studio = bool(config.get("studio"))
    item.is_pdf_import = bool(config.get("pdf_import"))
    item.is_finalized = bool(getattr(row, "is_finalized", True) or row.is_builtin)
    if in_use_ids is not None:
        item.in_use = row.id in in_use_ids
    else:
        session = object_session(row)
        item.in_use = bool(session and _layout_in_use(session, row.id))
    item.sample_rev = _sample_rev(getattr(row, "sample_path", "") or "")
    item.studio_config = config.get("studio_config") or {}
    item.studio_geometry = config.get("studio_geometry") or {}
    item.studio_blocks = config.get("studio_blocks") or []
    item.field_map = json.loads(getattr(row, "field_map_json", None) or "{}")
    item.blocks = [] if item.is_studio else (config.get("blocks") or [])
    img = image
    if img is None and with_image and item.has_sample and Path(row.sample_path).exists():
        try:
            img = load_image(row.sample_path)
        except Exception:
            img = None
    if item.is_studio or item.is_pdf_import:
        item.analysis = []
    elif item.blocks:
        item.analysis = analysis_from_blocks(config, img)
    else:
        item.analysis = analyze_layout_config(config, None)
    return item


def _assert_unique_name(db: Session, name: str, exclude_id: int | None = None) -> str:
    cleaned = (name or "").strip()
    if not cleaned:
        raise HTTPException(400, "Layout name is required")
    query = db.query(OmrLayout).filter(func.lower(OmrLayout.name) == cleaned.lower())
    if exclude_id is not None:
        query = query.filter(OmrLayout.id != exclude_id)
    if query.first():
        raise HTTPException(409, "Layout name already exists")
    return cleaned


def _unique_slug(db: Session, name: str) -> str:
    slug_base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "custom-layout"
    slug = slug_base
    n = 2
    while db.query(OmrLayout).filter(OmrLayout.slug == slug).first():
        slug = f"{slug_base}-{n}"
        n += 1
    return slug


def _write_designed_sample(slug: str, config: dict) -> str:
    image = generate_studio_sheet(config) if config.get("studio") else generate_designed_sheet(config)
    dest_dir = UPLOAD_DIR / "layouts"
    dest_dir.mkdir(parents=True, exist_ok=True)
    stored = dest_dir / f"{slug}-a4-{uuid4().hex[:8]}.jpg"
    save_image(stored, image)
    return str(stored)


@router.get("", response_model=list[LayoutOut])
def list_layouts(db: Session = Depends(get_db)):
    in_use_ids = _in_use_layout_ids(db)
    rows = db.query(OmrLayout).filter(~OmrLayout.slug.in_(RETIRED_LAYOUT_SLUGS)).order_by(OmrLayout.id).all()
    return [_layout_out(row, in_use_ids=in_use_ids) for row in rows]


@router.get("/predefined-blocks")
def get_predefined_blocks(total_questions: int = 100, columns: int = 4, options: str = "ABCD", roll_cols: int = 8):
    return {
        "page_width": 1654,
        "page_height": 2339,
        "page_width_mm": 210,
        "page_height_mm": 297,
        "blocks": predefined_a4_blocks(
            total_questions=total_questions,
            columns=columns,
            options=_validated_options(options),
            roll_cols=roll_cols,
        ),
    }


def _write_thumbnail(slug: str, data_url: str) -> str | None:
    raw = data_url.strip()
    if not raw:
        return None
    if "," in raw:
        raw = raw.split(",", 1)[1]
    try:
        blob = base64.b64decode(raw)
        image = Image.open(BytesIO(blob)).convert("RGB")
    except Exception:
        return None
    dest_dir = UPLOAD_DIR / "layouts"
    dest_dir.mkdir(parents=True, exist_ok=True)
    stored = dest_dir / f"{slug}-studio-{uuid4().hex[:8]}.jpg"
    image.save(stored, "JPEG", quality=86)
    return str(stored)


def _validated_options(options: str) -> str:
    try:
        return normalize_layout_options(options)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _studio_config(payload: StudioLayoutIn, slug: str) -> dict:
    options = _validated_options(payload.options)
    option_context = {"options": options, "studio_config": payload.config}
    block_options = [
        studio_block_options(option_context, block)
        for block in payload.blocks if block.get("blockType") == "GRID_MCQ"
    ]
    if NUMERIC_OPTIONS in (options, payload.config.get("optionSet"), *block_options):
        if not block_options or any(choices != NUMERIC_OPTIONS for choices in block_options):
            raise HTTPException(400, "Use 1234 for every question block in a numbered layout.")
        options = NUMERIC_OPTIONS
    columns = max(1, min(6, int((payload.config or {}).get("questionColumns") or 4)))
    roll_cols = max(4, min(12, int((payload.config or {}).get("rollCols") or 8)))
    maps = [{"subject": "Paper", "code": "PAP", "start_q": 1, "end_q": payload.total_questions}]
    config = a4_design_layout(
        name=payload.name,
        slug=slug,
        total_questions=payload.total_questions,
        columns=columns,
        options=options,
        description=payload.description,
        default_maps=maps,
        roll_cols=roll_cols,
    )
    config["studio"] = True
    config["studio_config"] = (
        {**payload.config, "optionSet": options} if options == NUMERIC_OPTIONS else payload.config
    )
    config["studio_geometry"] = payload.geometry
    config["studio_blocks"] = payload.blocks
    config["studio_mapping"] = payload.mapping
    config["blocks"] = []
    try:
        validate_studio_layout(config, payload.total_questions)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return config


def _available_import_name(db: Session, name: str) -> str:
    cleaned = (name or "Imported OMR").strip() or "Imported OMR"
    taken = lambda candidate: db.query(OmrLayout).filter(func.lower(OmrLayout.name) == candidate.lower()).first()
    if not taken(cleaned):
        return cleaned
    base = f"{cleaned} import"
    if not taken(base):
        return base
    n = 2
    while taken(f"{base} {n}"):
        n += 1
    return f"{base} {n}"


async def _pdf_project_body(request: Request) -> dict:
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 16 * 1024 * 1024:
            raise HTTPException(413, "PDF layout project exceeds 16 MB")
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get("project"), dict):
            raise ValueError("Missing project")
        return data["project"]
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise HTTPException(400, "Send a valid editable PDF layout project")


def _save_pdf_project(db: Session, project: dict, row: OmrLayout | None = None) -> OmrLayout:
    if row is not None and (row.is_builtin or _layout_in_use(db, row.id)):
        raise HTTPException(409, "This layout is used by an exam. Save a copy to preserve its sheet geometry.")
    try:
        config = config_from_pdf_project(project)
        name = _assert_unique_name(db, config["name"], row.id if row else None) if row else _available_import_name(db, config["name"])
        slug = row.slug if row else _unique_slug(db, name)
        config.update(name=name, slug=slug)
        config["pdf_project"]["title"] = name
        image = generate_pdf_layout_sheet(config)
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        raise HTTPException(400, str(exc)) from exc
    dest = UPLOAD_DIR / "layouts" / f"{slug}-pdf-{uuid4().hex[:8]}.png"
    save_image(dest, image)
    if row is None:
        row = OmrLayout(slug=slug, name=name, description=config["description"], total_questions=config["total_questions"], options=config["options"],
                        config_json=json.dumps(config), is_builtin=False, is_finalized=True, sample_path=str(dest), field_map_json="{}")
        db.add(row)
    else:
        row.name, row.total_questions, row.options = name, config["total_questions"], config["options"]
        row.config_json, row.sample_path = json.dumps(config), str(dest)
        row.is_finalized = True
    db.commit()
    db.refresh(row)
    return row


@router.post("/pdf", response_model=LayoutOut)
async def save_pdf_layout(request: Request, db: Session = Depends(get_db)):
    return _layout_out(_save_pdf_project(db, await _pdf_project_body(request)))


@router.get("/{layout_id}/pdf-project")
def get_pdf_project(layout_id: int, db: Session = Depends(get_db)):
    row = db.get(OmrLayout, layout_id)
    if not row:
        raise HTTPException(404, "Layout not found")
    config = json.loads(row.config_json)
    if not config.get("pdf_import"):
        raise HTTPException(400, "This layout was not imported from a PDF")
    project = config["pdf_project"]
    project["title"] = row.name
    return {"id": row.id, "project": project, "in_use": _layout_in_use(db, row.id)}


@router.put("/{layout_id}/pdf", response_model=LayoutOut)
async def update_pdf_layout(layout_id: int, request: Request, db: Session = Depends(get_db)):
    row = db.get(OmrLayout, layout_id)
    if not row:
        raise HTTPException(404, "Layout not found")
    if not json.loads(row.config_json).get("pdf_import"):
        raise HTTPException(400, "Use the original editor for this layout")
    return _layout_out(_save_pdf_project(db, await _pdf_project_body(request), row))


@router.post("/studio/import", response_model=LayoutOut)
async def import_studio_json(file: UploadFile = File(...), db: Session = Depends(get_db)):
    raw = await file.read()
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except Exception:
        raise HTTPException(400, "File is not valid JSON")
    try:
        payload = studio_payload_from_json(data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    payload.name = _available_import_name(db, payload.name)
    return save_studio_layout(payload, db)


@router.post("/studio", response_model=LayoutOut)
def save_studio_layout(payload: StudioLayoutIn, db: Session = Depends(get_db)):
    name = _assert_unique_name(db, payload.name)
    slug = _unique_slug(db, name)
    payload.name = name
    config = _studio_config(payload, slug)
    sample_path = _write_thumbnail(slug, payload.thumbnail_base64) or _write_designed_sample(slug, config)
    row = OmrLayout(
        slug=slug,
        name=payload.name,
        description=payload.description or config["description"],
        total_questions=config["total_questions"],
        options=config["options"],
        config_json=json.dumps(config),
        is_builtin=False,
        is_finalized=True,
        sample_path=sample_path,
        field_map_json=json.dumps({"date": "exam_date", "test_id": "test_id", "test_no": "test_no"}),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _layout_out(row)


@router.post("/studio/blank-sheet.pdf")
def print_studio_draft(payload: StudioLayoutIn):
    """Render the editor snapshot without saving a layout or writing a sample."""
    name = payload.name.strip() or "OMR Layout"
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "omr-layout"
    config = _studio_config(payload.model_copy(update={"name": name}), slug)
    geometry = _geo(config)
    width, height = geometry["pageWidthMm"], geometry["pageHeightMm"]
    # Bound memory before allocating the raster (including for imported snapshots).
    if max(width, height) > 1200 or width * height * (DPI / MM_PER_INCH) ** 2 > 32_000_000:
        raise HTTPException(400, "The sheet is too large to render as a PDF.")
    return _sheet_pdf_response(generate_studio_sheet(config), slug, width, height)


@router.put("/{layout_id}/studio", response_model=LayoutOut)
def update_studio_layout(layout_id: int, payload: StudioLayoutIn, db: Session = Depends(get_db)):
    row = db.get(OmrLayout, layout_id)
    if not row:
        raise HTTPException(404, "Layout not found")
    if json.loads(row.config_json).get("pdf_import"):
        raise HTTPException(400, "Open this layout in the PDF layout editor")
    if row.is_builtin:
        raise HTTPException(400, "Built-in layouts cannot be edited")
    if _layout_in_use(db, layout_id):
        raise HTTPException(409, LAYOUT_IN_USE)
    name = _assert_unique_name(db, payload.name, exclude_id=row.id)
    payload.name = name
    config = _studio_config(payload, row.slug)
    thumb = _write_thumbnail(row.slug, payload.thumbnail_base64) or _write_designed_sample(row.slug, config)
    row.sample_path = thumb
    row.is_finalized = True
    row.name = payload.name
    row.description = payload.description or config["description"]
    row.total_questions = config["total_questions"]
    row.options = config["options"]
    row.config_json = json.dumps(config)
    db.commit()
    db.refresh(row)
    return _layout_out(row)


def _copy_name(db: Session, name: str) -> str:
    base = f"{name} copy"
    if not db.query(OmrLayout).filter(func.lower(OmrLayout.name) == base.lower()).first():
        return base
    n = 2
    while True:
        candidate = f"{name} copy {n}"
        if not db.query(OmrLayout).filter(func.lower(OmrLayout.name) == candidate.lower()).first():
            return candidate
        n += 1


@router.post("/{layout_id}/copy", response_model=LayoutOut)
def copy_layout(layout_id: int, db: Session = Depends(get_db)):
    row = db.get(OmrLayout, layout_id)
    if not row:
        raise HTTPException(404, "Layout not found")
    name = _copy_name(db, row.name)
    slug = _unique_slug(db, name)
    config = json.loads(row.config_json)
    config["slug"] = slug
    config["name"] = name
    sample_path = ""
    if row.sample_path and Path(row.sample_path).exists():
        dest_dir = UPLOAD_DIR / "layouts"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"{slug}-copy-{uuid4().hex[:8]}{Path(row.sample_path).suffix or '.jpg'}"
        shutil.copy2(row.sample_path, dest)
        sample_path = str(dest)
    clone = OmrLayout(
        slug=slug,
        name=name,
        description=row.description,
        total_questions=row.total_questions,
        options=row.options,
        config_json=json.dumps(config),
        is_builtin=False,
        is_finalized=bool(getattr(row, "is_finalized", True)),
        sample_path=sample_path,
        field_map_json=row.field_map_json or "{}",
    )
    db.add(clone)
    db.commit()
    db.refresh(clone)
    return _layout_out(clone)


@router.post("/design", response_model=LayoutOut)
def create_designed_layout(payload: LayoutDesignIn, db: Session = Depends(get_db)):
    payload.name = _assert_unique_name(db, payload.name)
    slug = _unique_slug(db, payload.name)
    options = _validated_options(payload.options)
    maps = _subject_maps_from_form(json.dumps(payload.subject_maps), payload.total_questions)
    config = a4_design_layout(
        name=payload.name,
        slug=slug,
        total_questions=payload.total_questions,
        columns=payload.columns,
        options=options,
        description=payload.description,
        default_maps=maps,
        roll_cols=payload.roll_cols,
        blocks=payload.blocks,
        school_name=payload.school_name,
    )
    sample_path = _write_designed_sample(slug, config)
    mapping = {
        block["kind"]: block.get("map_to") or ""
        for block in config.get("blocks") or []
        if block["kind"] in ("date", "test_id", "test_no")
    }
    row = OmrLayout(
        slug=slug,
        name=payload.name,
        description=payload.description or config["description"],
        total_questions=config["total_questions"],
        options=config["options"],
        config_json=json.dumps(config),
        is_builtin=False,
        sample_path=sample_path,
        field_map_json=json.dumps(mapping or {"date": "exam_date", "test_id": "test_id", "test_no": "test_no"}),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _layout_out(row, with_image=True)


@router.get("/{layout_id}", response_model=LayoutOut)
def get_layout(layout_id: int, db: Session = Depends(get_db)):
    row = db.get(OmrLayout, layout_id)
    if not row:
        raise HTTPException(404, "Layout not found")
    return _layout_out(row, with_image=True)


def _store_sample(slug: str, filename: str, raw: bytes) -> str:
    image_bytes, suffix = sample_to_image_bytes(filename, raw)
    dest_dir = UPLOAD_DIR / "layouts"
    dest_dir.mkdir(parents=True, exist_ok=True)
    stored = dest_dir / f"{slug}-{uuid4().hex[:8]}{suffix}"
    stored.write_bytes(image_bytes)
    return str(stored)


def _subject_maps_from_form(raw: str, total_questions: int) -> list[dict]:
    try:
        data = json.loads(raw or "[]")
    except json.JSONDecodeError:
        data = []
    maps = []
    for item in data if isinstance(data, list) else []:
        name = str(item.get("subject") or item.get("subject_name") or "").strip()
        if not name:
            continue
        start_q = int(item.get("start_q") or 1)
        end_q = int(item.get("end_q") or total_questions)
        maps.append(
            {
                "subject": name,
                "code": str(item.get("code") or name[:3].upper()),
                "start_q": start_q,
                "end_q": max(start_q, end_q),
            }
        )
    return maps or [{"subject": "Paper", "code": "PAP", "start_q": 1, "end_q": total_questions}]


@router.post("", response_model=LayoutOut)
async def create_layout(
    name: str = Form(...),
    description: str = Form(""),
    total_questions: int = Form(...),
    columns: int = Form(4),
    options: str = Form("ABCD"),
    subject_maps: str = Form("[]"),
    sample: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    options = _validated_options(options)
    raw = await sample.read()
    if not raw:
        raise HTTPException(400, "PDF/JPG of the sample OMR must be uploaded")
    name = _assert_unique_name(db, name)
    slug = _unique_slug(db, name)
    try:
        sample_path = _store_sample(slug, sample.filename or "sample.jpg", raw)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    config = custom_grid_layout(
        name=name,
        slug=slug,
        total_questions=total_questions,
        columns=columns,
        options=options,
        description=description,
        default_maps=_subject_maps_from_form(subject_maps, total_questions),
    )
    sample_image = None
    try:
        sample_image = load_image(sample_path)
    except Exception:
        sample_image = None
    row = OmrLayout(
        slug=slug,
        name=name,
        description=description or config["description"],
        total_questions=config["total_questions"],
        options=config["options"],
        config_json=json.dumps(config),
        is_builtin=False,
        sample_path=sample_path,
        field_map_json=json.dumps({"date": "exam_date", "test_id": "test_id", "test_no": "test_no"}),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _layout_out(row, with_image=True, image=sample_image)


@router.put("/{layout_id}", response_model=LayoutOut)
async def update_layout(
    layout_id: int,
    name: str = Form(...),
    description: str = Form(""),
    total_questions: int = Form(...),
    columns: int = Form(4),
    options: str = Form("ABCD"),
    subject_maps: str = Form("[]"),
    sample: UploadFile | None = File(None),
    db: Session = Depends(get_db),
):
    row = db.get(OmrLayout, layout_id)
    if not row:
        raise HTTPException(404, "Layout not found")
    previous = json.loads(row.config_json)
    if previous.get("pdf_import"):
        raise HTTPException(400, "Open this layout in the PDF layout editor")
    if _layout_in_use(db, layout_id):
        raise HTTPException(409, LAYOUT_IN_USE)
    options = _validated_options(options)
    name = _assert_unique_name(db, name, exclude_id=row.id)
    row.name = name
    row.description = description or row.description
    maps = _subject_maps_from_form(subject_maps, total_questions)
    labels_changed = not row.is_builtin and options != row.options
    if not row.is_builtin:
        config = custom_grid_layout(
            name=name,
            slug=row.slug,
            total_questions=total_questions,
            columns=columns,
            options=options,
            description=description,
            default_maps=maps,
        )
        for key in ("roll", "test_no", "test_id", "date", "name", "blocks", "designed", "school_name", "page_width_mm", "page_height_mm", "answer_columns"):
            if key in previous:
                config[key] = previous[key]
        old_questions = previous.get("questions") or []
        if old_questions and not labels_changed:
            config["questions"] = old_questions
        elif old_questions and all(len(question["options"]) == len(options) for question in old_questions):
            for question in old_questions:
                for choice, label in zip(question["options"], options):
                    choice["label"] = label
            config["questions"] = old_questions
        elif config.get("blocks"):
            config["questions"] = apply_blocks_to_config(config, config["blocks"])["questions"]
        for block in config.get("blocks", []):
            if block.get("kind") == "answers":
                block["options"] = options
        row.total_questions = config["total_questions"]
        row.options = config["options"]
        row.config_json = json.dumps(config)
    else:
        config = json.loads(row.config_json)
        config["name"] = name
        config["description"] = row.description
        config["default_maps"] = maps
        row.config_json = json.dumps(config)
    sample_image = None
    raw = await sample.read() if sample and sample.filename else b""
    if raw:
        try:
            row.sample_path = _store_sample(row.slug, sample.filename, raw)
            sample_image = load_image(row.sample_path)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except Exception:
            sample_image = None
    elif labels_changed and config.get("designed"):
        row.sample_path = _write_designed_sample(row.slug, config)
    db.commit()
    db.refresh(row)
    return _layout_out(row, with_image=True, image=sample_image)


@router.post("/{layout_id}/blocks", response_model=LayoutOut)
def save_layout_blocks(layout_id: int, payload: dict, db: Session = Depends(get_db)):
    row = db.get(OmrLayout, layout_id)
    if not row:
        raise HTTPException(404, "Layout not found")
    if _layout_in_use(db, layout_id):
        raise HTTPException(409, LAYOUT_IN_USE)
    config = json.loads(row.config_json)
    if config.get("pdf_import"):
        raise HTTPException(400, "Open this layout in the PDF layout editor")
    blocks = payload.get("blocks")
    if not isinstance(blocks, list):
        raise HTTPException(400, "blocks must be a list of mapped regions")
    config = apply_blocks_to_config(config, blocks)
    row.config_json = json.dumps(config)
    row.total_questions = int(config.get("total_questions") or row.total_questions)
    mapping = payload.get("field_map")
    if mapping is None:
        mapping = {
            block["kind"]: block.get("map_to") or ""
            for block in config.get("blocks") or []
            if block["kind"] in ("date", "test_id", "test_no")
        }
    row.field_map_json = json.dumps(mapping)
    if config.get("designed"):
        row.sample_path = _write_designed_sample(row.slug, config)
    db.commit()
    db.refresh(row)
    return _layout_out(row, with_image=True)


@router.post("/{layout_id}/field-map")
def save_field_map(layout_id: int, payload: dict, db: Session = Depends(get_db)):
    row = db.get(OmrLayout, layout_id)
    if not row:
        raise HTTPException(404, "Layout not found")
    mapping = payload.get("field_map") or payload
    row.field_map_json = json.dumps(mapping)
    db.commit()
    return {"ok": True, "field_map": mapping}


@router.delete("/{layout_id}")
def delete_layout(layout_id: int, db: Session = Depends(get_db)):
    row = db.get(OmrLayout, layout_id)
    if not row:
        raise HTTPException(404, "Layout not found")
    used = db.query(Exam).filter(Exam.layout_id == layout_id).first()
    if used:
        raise HTTPException(409, "Layout Associated with Exam. Cannot be Deleted")
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.get("/{layout_id}/sample")
def layout_sample(layout_id: int, db: Session = Depends(get_db)):
    row = db.get(OmrLayout, layout_id)
    if not row:
        raise HTTPException(404, "Layout not found")
    path = Path(row.sample_path) if getattr(row, "sample_path", "") else None
    if path is None or not path.exists():
        image = _blank_sheet_image(row)
        dest_dir = UPLOAD_DIR / "layouts"
        dest_dir.mkdir(parents=True, exist_ok=True)
        path = dest_dir / f"{row.slug}-preview-{uuid4().hex[:8]}.jpg"
        save_image(path, image)
        row.sample_path = str(path)
        db.commit()
    return FileResponse(path, headers={"Cache-Control": "no-store, max-age=0"})


def _blank_sheet_image(row: OmrLayout):
    config = json.loads(row.config_json)
    if config.get("studio"):
        try:
            validate_studio_layout(config, row.total_questions)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return generate_studio_sheet(config)
    return generate_designed_sheet(config)


@router.get("/{layout_id}/blank-sheet")
def layout_blank_sheet(layout_id: int, db: Session = Depends(get_db)):
    row = db.get(OmrLayout, layout_id)
    if not row:
        raise HTTPException(404, "Layout not found")
    image = _blank_sheet_image(row)
    dest = UPLOAD_DIR / "layouts" / f"{row.slug}-blank.jpg"
    save_image(dest, image)
    return FileResponse(dest, media_type="image/jpeg", filename=f"{row.slug}-a4-omr.jpg")


@router.get("/{layout_id}/blank-sheet.pdf")
def layout_blank_sheet_pdf(layout_id: int, db: Session = Depends(get_db)):
    row = db.get(OmrLayout, layout_id)
    if not row:
        raise HTTPException(404, "Layout not found")
    image = _blank_sheet_image(row)
    config = parse_layout(row.config_json)
    use_saved_size = config.get("pdf_import") or uses_regenerated_studio_sheet(config)
    return _sheet_pdf_response(
        image, row.slug,
        config.get("page_width_mm", 210) if use_saved_size else 210,
        config.get("page_height_mm", 297) if use_saved_size else 297,
    )


def _sheet_pdf_response(image, slug: str, width_mm: float, height_mm: float):
    pdf = sheet_bgr_to_a4_pdf(image, width_mm=width_mm, height_mm=height_mm)
    return StreamingResponse(
        iter([pdf]),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{slug}-a4-omr.pdf"'},
    )
