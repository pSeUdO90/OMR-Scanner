from __future__ import annotations

import csv
import json
import re
import shutil
import tempfile
from contextlib import ExitStack
from io import BytesIO, StringIO
from pathlib import Path
from threading import Lock
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from openpyxl import Workbook
from openpyxl.styles import Font
from PIL import Image
from sqlalchemy import case, func
from sqlalchemy.orm import Session, joinedload, selectinload
from starlette.concurrency import run_in_threadpool

from ..exam_teachers import set_teachers, tagging_status, tagging_status_many
from ..database import UPLOAD_DIR, get_db
from ..permissions import require_resource_permission
from ..exam_audit import ExamAuditEvent, record_exam_change
from ..exam_diagnostics import build_topic_diagnostics
from ..exam_result_sheets import add_formatted_result_sheets
from ..exam_roster import ExamRoster, capture_roster, require_reconciled_roster, roster_view, set_absence
from ..exam_validation import parse_key_text, validate_key, validate_marking, validate_subject_maps
from ..marking import JEE_ADV, MarkingSection, numeric_value, required_numeric, rules_for, section_rules
from ..models import Exam, ExamSheet, ExamSubjectMap, OmrLayout, SheetQuestionResult, Student, Subject
from ..omr.analyze import analyze_layout_config
from ..omr.generator import generate_sheet, prefill_on_layout_sample, uses_regenerated_studio_sheet
from ..omr.de_skew_engine import OMRAlignmentError, align_omr_sheet
from ..omr.processor import evaluate_image, load_image, parse_layout, save_image
from ..settings_store import exam_processed_dir
from ..windows_scanner import ScannerError, capture_feeder, list_scanners
from ..omr.sample_file import sample_to_image_bytes, pdf_page_images
from ..omr.a4_pdf import sheets_bgr_to_pdf
from ..omr.studio_render import _digit_role, generate_studio_sheet
from ..omr.studio_options import MarkedChoices
from ..omr.studio_validation import validate_studio_layout
from ..schemas import AnswerKeyIn, AssignSheetIn, ExamIn, ExamCreateIn, ExamOut, GraceIn, NumericResponsesIn, SheetIdsIn, SheetOut, SubjectMapOut
from ..scoring import assigned_students, bind_sheet_student, build_analytics, grace_questions, parse_question_numbers, rescore_stored_sheets, score_sheet
from ..syllabus_models import Curriculum, QuestionMapping, ExamSyllabus, MappingAudit, StudyAction, PerformanceAttempt
from ..online_tag_models import OnlineTagReview, OnlineTagSnapshot
from ..academic import exam_classes, lock_for_change, validate_exam_assignment
from ..security import get_current_user
from ..models import AppUser
from pydantic import BaseModel, ConfigDict, Field, StrictBool

router = APIRouter(prefix="/api/exams", tags=["exams"], dependencies=[Depends(require_resource_permission)])


def _unpublish(exam: Exam) -> None:
    if exam.status == "published":
        exam.status = "evaluated"


def _validated_key(exam: Exam, key: dict, *, complete: bool = False) -> dict:
    try:
        validate_marking(exam.correct_marks, exam.wrong_marks, exam.unattempted_marks)
        return validate_key(key, exam.layout, grace_questions(exam), complete=complete, rules=rules_for(exam))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _save_key(db: Session, exam: Exam, key: dict, user: AppUser) -> None:
    previous = json.loads(exam.answer_key_json or "{}")
    has_scores = any(s.answers_json and s.answers_json != "{}" for s in exam.sheets)
    key = _validated_key(exam, key, complete=has_scores)
    exam.answer_key_json = json.dumps(key)
    if key != previous:
        changed = sum(previous.get(q) != key.get(q) for q in previous.keys() | key.keys())
        record_exam_change(db, exam.id, user, "answer_key", f"{changed} answer-key position(s) changed.")
    rescore_stored_sheets(db, exam)
    if exam.status == "published":
        exam.status = "evaluated"


def _parse_key(text: str, exam: Exam) -> dict:
    try:
        return parse_key_text(text, exam.layout.options, structured_only=exam.marking_scheme == JEE_ADV)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def allocate_test_id(db: Session) -> str:
    values = [row[0] for row in db.query(Exam.test_id).all() if row[0]]
    highest = 0
    for value in values:
        digits = "".join(ch for ch in str(value) if ch.isdigit())
        if digits:
            highest = max(highest, int(digits))
    return f"{highest + 1:04d}"


def validate_custom_test_id(db: Session, value: str, layout: OmrLayout, *, exam: Exam | None = None) -> str:
    value = value.strip()
    if not re.fullmatch(r"[0-9]{1,40}", value):
        raise HTTPException(400, "Enter a Test ID containing 1 to 40 digits.")
    if exam is not None and value == exam.test_id and layout.id == exam.layout_id:
        return value
    config = json.loads(layout.config_json)
    if uses_regenerated_studio_sheet(config):
        sizes = [
            int(block["cols"]) for block in config.get("studio_blocks", [])
            if block.get("blockType") == "GRID_DIGIT" and _digit_role(block) == "test_id"
        ]
    else:
        grid = config.get("test_id") or {}
        sizes = [int(grid["cols"])] if grid.get("cols") else []
    if sizes and len(value) > min(sizes):
        raise HTTPException(400, f"The selected layout’s Test ID block has only {min(sizes)} columns.")
    # Treat equivalent zero-padded IDs as duplicates, but keep the entered text.
    existing = db.query(Exam.test_id)
    if exam is not None:
        existing = existing.filter(Exam.id != exam.id)
    digits = value.lstrip("0")
    if any(saved and saved.isascii() and saved.isdecimal() and saved.lstrip("0") == digits for (saved,) in existing):
        raise HTTPException(409, "That Test ID is already in use.")
    return value


def _exam_out(exam: Exam, *, with_analysis: bool = False, sheet_counts=None, tags=None) -> ExamOut:
    maps = []
    for mapping in exam.subject_maps:
        maps.append(
            SubjectMapOut(
                id=mapping.id,
                subject_id=mapping.subject_id,
                start_q=mapping.start_q,
                end_q=mapping.end_q,
                subject_name=mapping.subject.name if mapping.subject else "",
            )
        )
    if sheet_counts is None:
        sheets = exam.sheets or []
        sheet_counts = (len(sheets), sum(s.status in ("evaluated", "unmatched") for s in sheets))
    return ExamOut(
        id=exam.id,teacher_ids=exam.teacher_ids or [],tagging_status=tagging_status(exam) if tags is None else tags,
        syllabus_id=exam.syllabus_assignment.curriculum_id if exam.syllabus_assignment else None,
        name=exam.name,
        exam_date=exam.exam_date,
        exam_type=exam.exam_type,
        duration_minutes=exam.duration_minutes,
        correct_marks=exam.correct_marks,
        wrong_marks=exam.wrong_marks,
        unattempted_marks=exam.unattempted_marks,
        marking_scheme=exam.marking_scheme,
        marking_sections=exam.marking_sections,
        layout_id=exam.layout_id,
        layout_name=exam.layout.name if exam.layout else "",
        total_questions=exam.layout.total_questions if exam.layout else 0,
        options=exam.layout.options if exam.layout else "ABCD",
        status=exam.status,
        created_at=exam.created_at,
        subject_maps=maps,
        answer_key=json.loads(exam.answer_key_json or "{}"),
        sheet_count=sheet_counts[0],
        evaluated_count=sheet_counts[1],
        has_sample=bool(getattr(exam, "sample_path", "")),
        test_id=getattr(exam, "test_id", "") or "",
        test_no=getattr(exam, "test_no", "") or "",
        class_name=getattr(exam, "class_name", "") or "",
        class_names=exam_classes(exam),
        section=getattr(exam, "section", "") or "",
        batch=getattr(exam, "batch", "") or "",
        grace_questions=sorted(grace_questions(exam)),
        field_map=json.loads(getattr(exam, "field_map_json", None) or "{}")
        or json.loads(getattr(exam.layout, "field_map_json", None) or "{}"),
        analysis=_exam_analysis(exam) if with_analysis else [],
    )


def _exam_analysis(exam: Exam) -> list[dict]:
    if not exam.layout:
        return []
    layout = parse_layout(exam.layout.config_json)
    img = None
    if getattr(exam, "sample_path", "") and Path(exam.sample_path).exists():
        try:
            img = load_image(exam.sample_path)
        except Exception:
            img = None
    return analyze_layout_config(layout, img)


def _load_exam(db: Session, exam_id: int, *, with_results: bool = False) -> Exam:
    """Load an exam with related rows.

    Collections use selectinload because joining sheets and question_results in
    a single statement returns sheets x questions rows, which dominates request
    time on large exams. Question results are fetched only when a caller needs
    them; other relationships still lazy-load on demand.
    """
    options = [
        joinedload(Exam.layout),
        selectinload(Exam.subject_maps).joinedload(ExamSubjectMap.subject),
        selectinload(Exam.sheets).joinedload(ExamSheet.student),
    ]
    if with_results:
        options.append(selectinload(Exam.sheets).selectinload(ExamSheet.question_results))
    exam = db.query(Exam).options(*options).filter(Exam.id == exam_id).one_or_none()
    if not exam:
        raise HTTPException(404, "Exam not found")
    return exam


@router.get("", response_model=list[ExamOut])
def list_exams(db: Session = Depends(get_db)):
    exams = (
        db.query(Exam)
        .options(
            joinedload(Exam.layout),
            selectinload(Exam.subject_maps).joinedload(ExamSubjectMap.subject),
        )
        .order_by(Exam.id.desc())
        .all()
    )
    counts = {exam_id: (total, evaluated) for exam_id, total, evaluated in db.query(
        ExamSheet.exam_id, func.count(ExamSheet.id),
        func.sum(case((ExamSheet.status.in_(("evaluated", "unmatched")), 1), else_=0)),
    ).group_by(ExamSheet.exam_id)} if exams else {}
    tags = tagging_status_many(db, exams)
    return [_exam_out(exam, sheet_counts=counts.get(exam.id, (0, 0)), tags=tags[exam.id]) for exam in exams]


@router.get("/next-test-id")
def get_next_test_id(db: Session = Depends(get_db)):
    return {"test_id": allocate_test_id(db)}


def _validate_exam_syllabus(db: Session, syllabus_id: int):
    selected = db.get(Curriculum, syllabus_id)
    if not selected or selected.archived:
        raise HTTPException(400, "Choose an active syllabus from the Syllabus Library")
    return selected


def _set_exam_syllabus(db: Session, exam: Exam, syllabus_id: int):
    assignment = db.get(ExamSyllabus, exam.id)
    if assignment and assignment.curriculum_id == syllabus_id:
        return
    _validate_exam_syllabus(db, syllabus_id)
    if db.query(QuestionMapping).filter(QuestionMapping.exam_id == exam.id).filter(
        (QuestionMapping.primary_concept_id.is_not(None)) | QuestionMapping.concepts.any()
    ).first():
        raise HTTPException(409, "Clear existing concept tags before changing the syllabus. Scores are unaffected.")
    if assignment:
        assignment.curriculum_id = syllabus_id
        assignment.revision += 1
    else:
        db.add(ExamSyllabus(exam_id=exam.id, curriculum_id=syllabus_id, revision=0))
    db.flush()
    db.expire(exam, ['syllabus_assignment'])


@router.post("", response_model=ExamOut)
def create_exam(payload: ExamCreateIn, db: Session = Depends(get_db)):
    lock_for_change(db)
    _validate_exam_syllabus(db, payload.syllabus_id)
    classes, section = validate_exam_assignment(db, payload.class_name, payload.class_names, payload.section)
    layout = db.get(OmrLayout, payload.layout_id)
    if not layout:
        raise HTTPException(400, "Layout not found")
    if not (layout.is_builtin or getattr(layout, "is_finalized", False)):
        raise HTTPException(400, "Only finalized OMR layouts can be used in an exam")
    try:
        validate_marking(payload.correct_marks, payload.wrong_marks, payload.unattempted_marks)
        rules = section_rules(payload.marking_scheme, payload.marking_sections, layout)
        key = validate_key(payload.answer_key, layout, rules=rules)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    test_id = (
        allocate_test_id(db) if payload.test_id_override is None
        else validate_custom_test_id(db, payload.test_id_override, layout)
    )
    exam = Exam(
        name=payload.name,
        exam_date=payload.exam_date,
        exam_type=payload.exam_type,
        duration_minutes=payload.duration_minutes,
        correct_marks=payload.correct_marks,
        wrong_marks=payload.wrong_marks,
        unattempted_marks=payload.unattempted_marks,
        marking_scheme=payload.marking_scheme,
        marking_sections=[row.model_dump() for row in payload.marking_sections],
        layout_id=payload.layout_id,
        answer_key_json=json.dumps(key),
        test_id=test_id,
        test_no=payload.test_no,
        class_name=classes[0] if classes else "",
        class_names=classes,
        section=section,
        batch=payload.batch,
        status="draft",
    )
    db.add(exam)
    db.flush()
    _set_exam_syllabus(db, exam, payload.syllabus_id)
    _replace_subject_maps(db, exam, payload.subject_maps, layout)
    set_teachers(db, exam, payload.teacher_ids)
    db.commit()
    return _exam_out(_load_exam(db, exam.id))


def _replace_subject_maps(db: Session, exam: Exam, payload_maps: list, layout: OmrLayout) -> None:
    maps = [
        {"subject_id": m.subject_id, "start_q": m.start_q, "end_q": m.end_q}
        for m in payload_maps
    ]
    if not maps:
        preview = json.loads(layout.config_json).get("default_maps", [])
        by_name = {s.name: s for s in db.query(Subject).all()}
        for item in preview:
            subject = by_name.get(item["subject"])
            if subject:
                maps.append(
                    {
                        "subject_id": subject.id,
                        "start_q": item["start_q"],
                        "end_q": item["end_q"],
                    }
                )
    try:
        validate_subject_maps(maps, layout.total_questions, {s.id for s in db.query(Subject).all()})
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    db.query(ExamSubjectMap).filter(ExamSubjectMap.exam_id == exam.id).delete()
    db.flush()
    for mapping in maps:
        db.add(
            ExamSubjectMap(
                exam_id=exam.id,
                subject_id=mapping["subject_id"],
                start_q=mapping["start_q"],
                end_q=mapping["end_q"],
            )
        )


@router.get("/{exam_id}", response_model=ExamOut)
def get_exam(exam_id: int, db: Session = Depends(get_db)):
    return _exam_out(_load_exam(db, exam_id), with_analysis=True)


class AttendanceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    absent: StrictBool


@router.get("/{exam_id}/roster")
def get_exam_roster(exam_id: int, db: Session = Depends(get_db)):
    return roster_view(db, _load_exam(db, exam_id))


@router.post("/{exam_id}/roster/capture")
def capture_exam_roster(exam_id: int, db: Session = Depends(get_db)):
    lock_for_change(db)
    exam = _load_exam(db, exam_id)
    capture_roster(db, exam)
    db.commit()
    return roster_view(db, exam)


@router.put("/{exam_id}/roster/{student_id}/attendance")
def record_exam_attendance(
    exam_id: int, student_id: int, payload: AttendanceIn,
    db: Session = Depends(get_db), user: AppUser = Depends(get_current_user),
):
    lock_for_change(db)
    exam = _load_exam(db, exam_id)
    set_absence(db, exam, student_id, payload.absent, user.id)
    db.commit()
    return roster_view(db, exam)


@router.put("/{exam_id}", response_model=ExamOut)
def update_exam(exam_id: int, payload: ExamIn, db: Session = Depends(get_db)):
    lock_for_change(db)
    exam = _load_exam(db, exam_id)
    if exam.status in ("evaluated", "published"):
        raise HTTPException(409, "Exam already evaluated. Only the answer key can be changed.")
    if 'syllabus_id' in payload.model_fields_set:
        if payload.syllabus_id is None:
            raise HTTPException(400, "Choose a syllabus; an existing selection cannot be removed")
        _set_exam_syllabus(db, exam, payload.syllabus_id)
    classes, section = validate_exam_assignment(
        db, payload.class_name, payload.class_names, payload.section, previous=exam_classes(exam)
    )
    if not any((classes, section, payload.batch.strip())) and db.get(ExamRoster, exam_id):
        raise HTTPException(409, "Keep at least one class, section, or batch on an exam with a saved roster.")
    layout = db.get(OmrLayout, payload.layout_id)
    if not layout:
        raise HTTPException(400, "Layout not found")
    for mapping in db.query(QuestionMapping).filter(QuestionMapping.exam_id==exam_id,QuestionMapping.question_no>layout.total_questions).all():
        if mapping.concepts or mapping.note or mapping.difficulty!='unspecified' or mapping.skill!='unspecified':
            raise HTTPException(409,"Clear syllabus mappings beyond the new question count before changing layouts")
        db.delete(mapping)
    if not (layout.is_builtin or getattr(layout, "is_finalized", False)):
        raise HTTPException(400, "Only finalized OMR layouts can be used in an exam")
    try:
        validate_marking(payload.correct_marks, payload.wrong_marks, payload.unattempted_marks)
        # Older clients omit the new fields when editing other exam settings.
        scheme = payload.marking_scheme if "marking_scheme" in payload.model_fields_set else exam.marking_scheme
        if "marking_sections" in payload.model_fields_set:
            sections = payload.marking_sections
        elif scheme == JEE_ADV:
            sections = [MarkingSection.model_validate(row) for row in exam.marking_sections]
        else:
            sections = []
        rules = section_rules(scheme, sections, layout)
        key = validate_key(json.loads(exam.answer_key_json or "{}"), layout, grace_questions(exam), rules=rules)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    test_id = exam.test_id
    if payload.test_id_override is not None:
        test_id = validate_custom_test_id(db, payload.test_id_override, layout, exam=exam)
    exam.name = payload.name
    exam.exam_date = payload.exam_date
    exam.exam_type = payload.exam_type
    exam.duration_minutes = payload.duration_minutes
    exam.correct_marks = payload.correct_marks
    exam.wrong_marks = payload.wrong_marks
    exam.unattempted_marks = payload.unattempted_marks
    exam.marking_scheme = scheme
    exam.marking_sections = [row.model_dump() for row in sections]
    exam.answer_key_json = json.dumps(key)
    if scheme == JEE_ADV or any(sheet.numeric_responses for sheet in exam.sheets):
        numerical_questions = required_numeric(rules)
        for sheet in exam.sheets:
            sheet.numeric_responses = {q: value for q, value in (sheet.numeric_responses or {}).items() if q in numerical_questions}
    exam.test_id = test_id
    exam.layout_id = payload.layout_id
    exam.test_no = payload.test_no
    exam.class_name = classes[0] if classes else ""
    exam.class_names = classes
    exam.section = section
    exam.batch = payload.batch
    _replace_subject_maps(db, exam, payload.subject_maps, layout)
    set_teachers(db, exam, payload.teacher_ids)
    db.commit()
    return _exam_out(_load_exam(db, exam.id))


@router.put("/{exam_id}/grace", response_model=ExamOut)
def set_grace_marks(
    exam_id: int, payload: GraceIn, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user),
):
    lock_for_change(db)
    exam = _load_exam(db, exam_id)
    before = grace_questions(exam)
    try:
        questions = parse_question_numbers(payload.questions, max_question=exam.layout.total_questions)
        validate_key(json.loads(exam.answer_key_json or "{}"), exam.layout, questions,
                     complete=any(s.answers_json and s.answers_json != "{}" for s in exam.sheets), rules=rules_for(exam))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    key=json.loads(exam.answer_key_json or '{}')
    exam.grace_questions_json = json.dumps([q for q in questions if str(key.get(str(q),'')).upper()!='GG'])
    if before != grace_questions(exam):
        record_exam_change(db, exam_id, user, "grace", "Changed the set of questions receiving grace marks.")
    rescore_stored_sheets(db, exam)
    if exam.status == "published":
        exam.status = "evaluated"
    db.commit()
    return _exam_out(_load_exam(db, exam.id))


@router.delete("/{exam_id}")
def delete_exam(exam_id: int, db: Session = Depends(get_db)):
    exam = db.get(Exam, exam_id)
    if not exam:
        raise HTTPException(404, "Exam not found")
    dest = UPLOAD_DIR / f"exam-{exam.id}"
    for mapping in db.query(QuestionMapping).filter_by(exam_id=exam_id).all():db.delete(mapping)
    db.query(MappingAudit).filter_by(exam_id=exam_id).delete()
    db.query(OnlineTagReview).filter_by(exam_id=exam_id).delete()
    db.query(OnlineTagSnapshot).filter_by(exam_id=exam_id).delete()
    db.query(ExamSyllabus).filter_by(exam_id=exam_id).delete()
    db.query(ExamAuditEvent).filter_by(exam_id=exam_id).delete()
    db.query(StudyAction).filter_by(retest_exam_id=exam_id).update({"retest_exam_id":None})
    db.query(PerformanceAttempt).filter_by(exam_id=exam_id).delete()
    roster = db.get(ExamRoster, exam_id)
    if roster is not None:
        db.delete(roster)
    # Mapping has no ORM relationship to Exam; flush its concept children and
    # mapping rows before deleting the referenced exam under FK enforcement.
    db.flush()
    db.delete(exam)
    db.commit()
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    return {"ok": True}


@router.post("/{exam_id}/sample")
async def upload_omr_sample(exam_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    exam = _load_exam(db, exam_id)
    dest_dir = UPLOAD_DIR / f"exam-{exam.id}"
    dest_dir.mkdir(parents=True, exist_ok=True)
    raw = await file.read()
    try:
        image_bytes, suffix = sample_to_image_bytes(file.filename or "sample.jpg", raw)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    stored = dest_dir / f"omr-sample{suffix}"
    stored.write_bytes(image_bytes)
    exam.sample_path = str(stored)
    db.commit()
    layout = parse_layout(exam.layout.config_json)
    analysis = analyze_layout_config(layout, load_image(stored))
    return {
        "ok": True,
        "filename": file.filename,
        "analysis": analysis,
        "field_map": json.loads(
            getattr(exam, "field_map_json", None)
            or getattr(exam.layout, "field_map_json", None)
            or "{}"
        ),
        "targets": [
            {"value": "", "label": "Ignore"},
            {"value": "exam_date", "label": "Exam Date"},
            {"value": "test_id", "label": "Test ID"},
            {"value": "test_no", "label": "Test No"},
        ],
    }


@router.post("/{exam_id}/field-map")
def save_exam_field_map(exam_id: int, payload: dict, db: Session = Depends(get_db)):
    exam = _load_exam(db, exam_id)
    mapping = payload.get("field_map") or payload
    exam.field_map_json = json.dumps(mapping)
    db.commit()
    return {"ok": True, "field_map": mapping}


@router.get("/{exam_id}/sample")
def get_omr_sample(exam_id: int, db: Session = Depends(get_db)):
    exam = _load_exam(db, exam_id)
    if not exam.sample_path or not Path(exam.sample_path).exists():
        raise HTTPException(404, "No OMR sample uploaded")
    return FileResponse(exam.sample_path)


@router.post("/{exam_id}/answer-key/upload", response_model=ExamOut)
async def upload_answer_key(
    exam_id: int, file: UploadFile = File(...), db: Session = Depends(get_db), user: AppUser = Depends(get_current_user),
):
    raw = await file.read()
    lock_for_change(db)
    exam = _load_exam(db, exam_id)
    name = (file.filename or "").lower()
    key: dict[str, str] = {}
    if name.endswith((".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp")):
        dest = UPLOAD_DIR / f"exam-{exam.id}" / f"key-{uuid4().hex}{Path(name).suffix or '.png'}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        layout = parse_layout(exam.layout.config_json)
        rules = rules_for(exam)
        multiple = {q for q, rule in rules.items() if rule.kind == "multiple"}
        numeric = required_numeric(rules)
        preserve = json.loads(exam.answer_key_json or "{}")
        try:
            image = load_image(dest)
            result = evaluate_image(image, layout, multiple_questions=multiple) if multiple else evaluate_image(image, layout)
        except (OMRAlignmentError, ValueError) as exc:
            raise HTTPException(400, f"Could not read answer-key sheet: {exc}") from exc
        key = {q: ans for q, ans in result["answers"].items() if q not in numeric and ans and ans != "MULTI"}
        key.update({q: ans for q, ans in preserve.items() if q in numeric})
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(400, "Answer key text must use UTF-8") from exc
        key = _parse_key(text, exam)
    if not key:
        raise HTTPException(400, "Could not read an answer key from that file")
    _save_key(db, exam, key, user)
    db.commit()
    return _exam_out(_load_exam(db, exam.id))


@router.put("/{exam_id}/answer-key", response_model=ExamOut)
def set_answer_key(
    exam_id: int, payload: AnswerKeyIn, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user),
):
    lock_for_change(db)
    exam = _load_exam(db, exam_id)
    key = payload.answer_key or {}
    if payload.key_string is not None:
        key = _parse_key(payload.key_string, exam)
    _save_key(db, exam, key, user)
    db.commit()
    return _exam_out(_load_exam(db, exam_id))


@router.post("/{exam_id}/sheets", response_model=list[SheetOut])
async def upload_sheets(exam_id: int, files: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    exam = _load_exam(db, exam_id)
    _unpublish(exam)
    saved = []
    dest_dir = UPLOAD_DIR / f"exam-{exam.id}"
    dest_dir.mkdir(parents=True, exist_ok=True)
    for upload in files:
        filename=upload.filename or "sheet.png"
        suffix=Path(filename).suffix or ".png"
        raw=await upload.read()
        entries=[(filename,raw,suffix)]
        if suffix.lower()==".pdf":
            original=dest_dir/f"original-{uuid4().hex}.pdf"
            original.write_bytes(raw)
            try:
                pages=list(pdf_page_images(raw))
                entries=[(f"{Path(filename).stem} (page {i+1}).png",page,".png") for i,page in enumerate(pages)]
            except Exception:
                # Retain invalid input as a visible error record, without
                # dropping other files from the same upload batch.
                entries=[(filename,raw,suffix)]
        for filename,data,suffix in entries:
            stored=dest_dir/f"{uuid4().hex}{suffix}"
            stored.write_bytes(data)
            sheet = ExamSheet(
                exam_id=exam.id,
                filename=filename,
                stored_path=str(stored),
                status="uploaded",
            )
            db.add(sheet)
            db.commit()
            db.refresh(sheet)
            _inspect_ingested_sheet(db, exam, sheet)
            db.commit()
            db.refresh(sheet)
            saved.append(_sheet_out(sheet))
    return saved


def _inspect_ingested_sheet(db: Session, exam: Exam, sheet: ExamSheet) -> None:
    try:
        layout = parse_layout(exam.layout.config_json)
        result = evaluate_image(load_image(Path(sheet.stored_path)), layout)
        sheet.alignment_json = json.dumps(result.get("alignment") or {})
        bind_sheet_student(db, exam, sheet, result["roll"])
    except Exception as exc:
        sheet.status = "error"
        sheet.error_message = str(exc)


def _require_local_scanner_request(request: Request) -> None:
    # The scanner is on the app's computer, not on a remote browser.
    loopback = {"localhost", "127.0.0.1", "::1"}
    origin = f"{request.url.scheme}://{request.url.netloc}"
    if (
        not request.client
        or request.client.host not in loopback
        or request.url.hostname not in loopback
        or request.headers.getlist("origin") != [origin]
        or any(name == "forwarded" or name.startswith("x-forwarded-") for name in request.headers)
    ):
        raise HTTPException(403, "Open OMR on this Windows computer to use its scanner. For remote use, choose Upload Sheets.")
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(401, "Sign in to OMR on this computer to scan a sheet.")


def _check_scanner_exam(db: Session, exam_id: int, request: Request) -> None:
    _require_local_scanner_request(request)
    if db.get(Exam, exam_id) is None:
        raise HTTPException(404, "Exam not found")
    db.rollback()  # Don't hold a database transaction while Windows is scanning.


@router.post("/{exam_id}/sheets/scanners", response_model=list[dict[str, str]])
async def available_scanners(exam_id: int, request: Request, db: Session = Depends(get_db)):
    _check_scanner_exam(db, exam_id, request)
    try:
        return await run_in_threadpool(list_scanners)
    except ScannerError as error:
        raise HTTPException(error.status, str(error)) from error


class FeederScanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scanner_id: str = Field(min_length=1, max_length=2048, pattern=r"^[^\x00-\x1f]+$")
    black_and_white: StrictBool = False


def _store_feeder_batch(db: Session, exam_id: int, pages: list[Path]) -> list[SheetOut]:
    exam = _load_exam(db, exam_id)
    dest_dir = UPLOAD_DIR / f"exam-{exam.id}"
    dest_dir.mkdir(parents=True, exist_ok=True)
    batch = uuid4().hex[:8]
    saved = []
    with ExitStack() as cleanup:
        try:
            _unpublish(exam)
            for index, page in enumerate(pages, 1):
                stored = dest_dir / f"{uuid4().hex}.png"
                cleanup.callback(stored.unlink, missing_ok=True)
                shutil.copyfile(page, stored)
                sheet = ExamSheet(exam_id=exam.id, filename=f"Scanner-{batch}-{index:03d}.png",
                                  stored_path=str(stored), status="uploaded")
                db.add(sheet)
                _inspect_ingested_sheet(db, exam, sheet)
                db.flush()
                saved.append(_sheet_out(sheet))
            db.commit()
        except Exception:
            db.rollback()
            raise
        cleanup.pop_all()  # The committed rows now own these images.
    return saved


@router.post("/{exam_id}/sheets/scan", response_model=list[SheetOut])
async def scan_sheets(exam_id: int, payload: FeederScanIn, request: Request, db: Session = Depends(get_db)):
    _check_scanner_exam(db, exam_id, request)
    try:
        with tempfile.TemporaryDirectory(prefix="omr-feeder-") as directory:
            pages = await run_in_threadpool(capture_feeder, payload.scanner_id, Path(directory), payload.black_and_white)
            return await run_in_threadpool(_store_feeder_batch, db, exam_id, pages)
    except ScannerError as error:
        raise HTTPException(error.status, str(error)) from error
    except OSError as error:
        raise HTTPException(507, "Could not save the scanned batch. No sheets were added.") from error


def _sheet_out(sheet: ExamSheet, required: set[str] | None = None) -> SheetOut:
    if required is None:
        required = required_numeric(rules_for(sheet.exam), grace_questions(sheet.exam))
    numeric = sheet.numeric_responses or {}
    return SheetOut(
        id=sheet.id,
        exam_id=sheet.exam_id,
        student_id=sheet.student_id,
        student_name=sheet.student.name if sheet.student else "",
        filename=sheet.filename,
        status=sheet.status,
        detected_roll=sheet.detected_roll,
        error_message=sheet.error_message,
        raw_score=sheet.raw_score,
        max_score=sheet.max_score,
        right_count=sheet.right_count,
        wrong_count=sheet.wrong_count,
        left_count=sheet.left_count,
        invalid_count=sheet.invalid_count,
        partial_count=sheet.partial_count or 0,
        numeric_responses=numeric,
        needs_numeric=bool(required - numeric.keys()),
        has_overlay=bool(sheet.overlay_path and Path(sheet.overlay_path).exists()),
        assigned_manually=bool(getattr(sheet, "assigned_manually", False)),
    )


def _copy_to_exam_folder(db: Session, exam: Exam, sheet: ExamSheet, aligned_path: Path) -> str:
    dest_dir = exam_processed_dir(db, exam)
    stem = Path(sheet.filename or aligned_path.name).stem or f"sheet-{sheet.id}"
    dest = dest_dir / f"{stem}{aligned_path.suffix or '.png'}"
    if dest.exists():
        dest = dest_dir / f"{stem}-{sheet.id}{aligned_path.suffix or '.png'}"
    shutil.copy2(aligned_path, dest)
    return str(dest)


def _process_one_sheet(db: Session, exam: Exam, sheet: ExamSheet, layout: dict, *, debug: bool = True) -> dict:
    debug_path = Path(sheet.stored_path).with_name(f"deskew-debug-{sheet.id}.png")
    aligned, meta = align_omr_sheet(sheet.stored_path, layout, debug=debug, debug_path=debug_path)
    if not meta.get('orientation_confident',True):
        raise OMRAlignmentError(meta.get('orientation_note') or 'Page orientation needs review')
    aligned_path = Path(sheet.stored_path).with_name(f"aligned-{sheet.id}.png")
    save_image(aligned_path, aligned)
    # Keep the original immutable upload as the source of every later run.
    prior=json.loads(sheet.alignment_json or '{}')
    metadata={key:value for key,value in meta.items() if key!='debug_image'}
    if prior.get('manual_roll_confirmation'):metadata['manual_roll_confirmation']=prior['manual_roll_confirmation']
    sheet.alignment_json=json.dumps(metadata)
    exported = _copy_to_exam_folder(db, exam, sheet, aligned_path)
    sheet.status = "uploaded"
    sheet.answers_json = "{}"
    sheet.overlay_path = ""
    sheet.raw_score = sheet.max_score = 0
    sheet.right_count = sheet.wrong_count = sheet.left_count = sheet.invalid_count = sheet.partial_count = 0
    db.query(SheetQuestionResult).filter(SheetQuestionResult.sheet_id == sheet.id).delete()
    sheet.error_message = ""
    return {
        "sheet_id": sheet.id,
        "filename": sheet.filename,
        "ok": True,
        "skew_angle": meta.get("skew_angle"),
        "confidence": meta.get("confidence"),
        "method": meta.get("method"),
        "rotated_180": meta.get("rotated_180"),
        "used_extrapolated_corner": meta.get("used_extrapolated_corner"),
        "exported_path": exported,
    }


@router.get("/{exam_id}/sheets", response_model=list[SheetOut])
def list_sheets(exam_id: int, db: Session = Depends(get_db)):
    exam = _load_exam(db, exam_id)
    required = required_numeric(rules_for(exam), grace_questions(exam))
    return [_sheet_out(sheet, required) for sheet in exam.sheets]


@router.put("/{exam_id}/sheets/{sheet_id}/numeric-responses", response_model=SheetOut)
def save_numeric_responses(
    exam_id: int, sheet_id: int, payload: NumericResponsesIn,
    db: Session = Depends(get_db), user: AppUser = Depends(get_current_user),
):
    lock_for_change(db)
    exam = _load_exam(db, exam_id)
    sheet = _get_sheet(db, exam_id, sheet_id)
    rules = rules_for(exam)
    allowed = required_numeric(rules)
    if not allowed:
        raise HTTPException(400, "This exam has no numerical-response questions.")
    required = required_numeric(rules, grace_questions(exam))
    if required - payload.responses.keys() or payload.responses.keys() - allowed:
        raise HTTPException(400, "Enter or confirm blank for every numerical question without grace. Do not include option questions.")
    numeric = dict(sheet.numeric_responses or {})
    for q, value in payload.responses.items():
        value = value.strip()
        if value:
            try:
                numeric_value(value)
            except ValueError as exc:
                raise HTTPException(400, f"Question {q}: {exc}") from exc
        numeric[q] = value
    if numeric != sheet.numeric_responses:
        sheet.numeric_responses = numeric
        if sheet.status in ("evaluated", "unmatched") and sheet.max_score:
            score_sheet(db, exam, sheet, json.loads(sheet.answers_json), sheet.detected_roll,
                        alignment=json.loads(sheet.alignment_json or "{}"))
            _unpublish(exam)
        record_exam_change(db, exam_id, user, "numeric_responses", f"Saved numerical responses for sheet #{sheet.id}.")
        db.commit()
    return _sheet_out(sheet, required)


@router.post("/{exam_id}/process-omr")
def process_omr_sheets(exam_id: int, debug: bool = True, db: Session = Depends(get_db)):
    exam = _load_exam(db, exam_id)
    _unpublish(exam)
    if not exam.sheets:
        raise HTTPException(400, "Upload scanned OMR sheets before processing")
    layout = parse_layout(exam.layout.config_json)
    processed = 0
    failed = 0
    results = []
    for sheet in exam.sheets:
        try:
            results.append(_process_one_sheet(db, exam, sheet, layout, debug=debug))
            processed += 1
        except (OMRAlignmentError, ValueError, Exception) as exc:  # noqa: BLE001
            failed += 1
            sheet.status = "error"
            sheet.error_message = str(exc)
            results.append({"sheet_id": sheet.id, "filename": sheet.filename, "ok": False, "error": str(exc)})
    db.commit()
    return {
        "processed": processed,
        "failed": failed,
        "results": results,
        "output_dir": str(exam_processed_dir(db, exam)),
    }


@router.post("/{exam_id}/sheets/{sheet_id}/process")
def process_one_omr_sheet(exam_id: int, sheet_id: int, debug: bool = True, db: Session = Depends(get_db)):
    exam = _load_exam(db, exam_id)
    _unpublish(exam)
    sheet = next((row for row in exam.sheets if row.id == sheet_id), None)
    if sheet is None:
        raise HTTPException(404, "Sheet not found")
    layout = parse_layout(exam.layout.config_json)
    try:
        result = _process_one_sheet(db, exam, sheet, layout, debug=debug)
        db.commit()
        return result
    except (OMRAlignmentError, ValueError, Exception) as exc:  # noqa: BLE001
        sheet.status = "error"
        sheet.error_message = str(exc)
        db.commit()
        raise HTTPException(400, str(exc)) from exc


class ExamEvaluationSelection(SheetIdsIn):
    model_config = {"extra": "forbid", "strict": True}


_evaluation_progress: dict[tuple[int, int, UUID], tuple[int, int] | None] = {}
_evaluation_lock = Lock()


@router.get("/{exam_id}/evaluate/progress/{progress_id}")
def evaluation_progress(exam_id: int, progress_id: UUID, user: AppUser = Depends(get_current_user)):
    with _evaluation_lock:
        counts = _evaluation_progress.get((user.id, exam_id, progress_id))
    data = {"completed": counts[0], "total": counts[1]} if counts else None
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.post("/{exam_id}/evaluate")
def evaluate_exam(
    exam_id: int,
    db: Session = Depends(get_db),
    payload: ExamEvaluationSelection | bytes | None = None,
    progress_id: UUID | None = None,
    user: AppUser = Depends(get_current_user),
):
    if progress_id is None:
        return _evaluate_exam(exam_id, db, payload)

    job = (user.id, exam_id, progress_id)
    with _evaluation_lock:
        if job in _evaluation_progress:
            raise HTTPException(409, "This evaluation is already running")
        _evaluation_progress[job] = None

    def report(completed: int, total: int) -> None:
        with _evaluation_lock:
            _evaluation_progress[job] = (completed, total)

    try:
        return _evaluate_exam(exam_id, db, payload, report)
    finally:
        with _evaluation_lock:
            _evaluation_progress.pop(job, None)


def _evaluate_exam(exam_id, db, payload, report=None):
    # Older browser clients post "{}" as text/plain for actions without a payload.
    if isinstance(payload, bytes):
        if payload.strip() != b"{}":
            raise HTTPException(422, "Send sheet IDs as a JSON object")
        payload = None
    targeted = payload is not None and "ids" in payload.model_fields_set
    # Check eligibility and recorded numerical values after prior writes finish.
    lock_for_change(db)
    exam = _load_exam(db, exam_id)
    key = json.loads(exam.answer_key_json or "{}")
    _validated_key(exam, key, complete=True)
    if not exam.sheets:
        raise HTTPException(400, "Upload scanned OMR sheets before evaluating")

    sheets = exam.sheets
    if targeted:
        selected_ids = set(payload.ids)
        if not selected_ids:
            raise HTTPException(400, "Select at least one sheet to retry")
        sheets = [sheet for sheet in sheets if sheet.id in selected_ids]
        if len(sheets) != len(selected_ids):
            raise HTTPException(404, "One or more selected sheets were not found in this exam")
        if any(sheet.status == "evaluated" and sheet.student_id is not None for sheet in sheets):
            raise HTTPException(409, "Already evaluated sheets cannot be retried. Refresh the scan review and try again.")

    layout = parse_layout(exam.layout.config_json)
    rules = rules_for(exam)
    multiple = {q for q, rule in rules.items() if rule.kind == "multiple"}
    required = required_numeric(rules, grace_questions(exam))
    evaluated = 0
    errors = []
    if report:
        report(0, len(sheets))
    for completed, sheet in enumerate(sheets, 1):
        if required - (sheet.numeric_responses or {}).keys():
            errors.append({"sheet_id": sheet.id, "error": "Confirm all numerical responses in scan review before evaluating."})
            if report:
                report(completed, len(sheets))
            continue
        try:
            with db.begin_nested():
                image = load_image(sheet.stored_path)
                result = evaluate_image(image, layout, multiple_questions=multiple) if multiple else evaluate_image(image, layout)
                overlay_path = str(Path(sheet.stored_path).with_name(f"overlay-{sheet.id}-detected.png"))
                save_image(overlay_path, result["overlay"])
                sheet.overlay_path = overlay_path
                score_sheet(db, exam, sheet, result["answers"], result["roll"], alignment=result.get("alignment"))
            evaluated += 1
        except Exception as exc:  # noqa: BLE001
            sheet.status = "error"
            sheet.error_message = str(exc)
            errors.append({"sheet_id": sheet.id, "error": str(exc)})
        if report:
            report(completed, len(sheets))
    has_existing_scores = (targeted or bool(rules)) and any(
        sheet.status == "evaluated"
        or (sheet.status == "unmatched" and sheet.answers_json not in (None, "", "{}"))
        for sheet in exam.sheets
    )
    exam.status = "evaluated" if evaluated or has_existing_scores else "draft"
    db.commit()
    return {"evaluated": evaluated, "errors": errors}


@router.post("/{exam_id}/publish")
def publish_exam(exam_id: int, db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    lock_for_change(db)
    exam = _load_exam(db, exam_id)
    if exam.status not in ("evaluated", "published"):
        raise HTTPException(400, "Evaluate sheets before publishing")
    _validated_key(exam, json.loads(exam.answer_key_json or "{}"), complete=True)
    if not exam.sheets or any(s.status != "evaluated" or s.student_id is None for s in exam.sheets):
        raise HTTPException(400, "Resolve all failed, unevaluated, and unmatched sheets before publishing")
    students = [s.student_id for s in exam.sheets]
    if len(students) != len(set(students)):
        raise HTTPException(400, "Resolve duplicate sheets for the same student before publishing")
    require_reconciled_roster(db, exam)
    if exam.status != "published":
        prior = db.query(ExamAuditEvent.id).filter_by(exam_id=exam_id, action="publish").first()
        verb = "Republished" if prior else "Published"
        record_exam_change(db, exam_id, user, "publish", f"{verb} results for {len(students)} student(s).")
    exam.status = "published"
    db.commit()
    return {"status": "published"}


@router.get("/{exam_id}/audit")
def exam_audit(exam_id: int, db: Session = Depends(get_db)):
    if db.get(Exam, exam_id) is None:
        raise HTTPException(404, "Exam not found")
    rows = db.query(ExamAuditEvent).filter_by(exam_id=exam_id).order_by(ExamAuditEvent.id.desc()).limit(100).all()
    return [
        {"id": row.id, "actor": row.actor_name, "at": row.created_at, "action": row.action, "details": row.details}
        for row in rows
    ]


@router.get("/{exam_id}/results")
def exam_results(exam_id: int, db: Session = Depends(get_db)):
    exam = _load_exam(db, exam_id, with_results=True)
    result = build_analytics(exam)
    result.update(build_topic_diagnostics(db, exam, result["item_analysis"]))
    if db.get(ExamRoster, exam_id) is not None:
        roster = roster_view(db, exam)
        result["roster_check"] = {
            "expected": len(roster["students"]),
            "ready": roster["counts"]["ready"],
            "absent": roster["counts"]["absent"],
            "missing_scan": roster["counts"]["missing_scan"],
            "ready_to_publish": roster["ready_to_publish"],
            "scope_changed": roster["scope_changed"],
        }
    return result


def _rank_export_rows(analytics):
    subject_names = [s["subject_name"] for s in analytics["subjects"]]
    fields = [("R", "right"), ("W", "wrong"), ("L", "left")]
    advanced = analytics["marking_scheme"] == JEE_ADV
    if advanced:
        fields.append(("P", "partial"))
    yield (
        ["Rank", "Roll No", "Name", "Class", "Section", "Right", "Wrong", "Left", "Invalid", "Score", "Max", "Percentage"]
        + (["Partial"] if advanced else [])
        + [f"{name} {label}" for label, _ in fields for name in subject_names]
    )
    for row in analytics["results"]:
        by_subject = {s["subject_name"]: s for s in row["subjects"]}
        yield (
            [
                row["rank"],
                row["roll_no"],
                row["name"],
                row["class_name"],
                row["section"],
                row["right"],
                row["wrong"],
                row["left"],
                row["invalid"],
                row["score"],
                row["max_score"],
                row["percentage"],
            ]
            + ([row["partial"]] if advanced else [])
            + [by_subject.get(name, {}).get(key, "") for _, key in fields for name in subject_names]
        )


@router.get("/{exam_id}/results.csv")
def exam_results_csv(exam_id: int, db: Session = Depends(get_db)):
    exam = _load_exam(db, exam_id, with_results=True)
    analytics = build_analytics(exam)
    buf = StringIO()
    csv.writer(buf).writerows(_rank_export_rows(analytics))
    data = buf.getvalue().encode("utf-8")
    filename = f"{exam.name.replace(' ', '_')}_rwl.csv"
    return StreamingResponse(
        iter([data]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/{exam_id}/results.xlsx")
def exam_results_xlsx(exam_id: int, request: Request, db: Session = Depends(get_db)):
    exam = _load_exam(db, exam_id, with_results=True)
    analytics = build_analytics(exam)
    advanced = analytics["marking_scheme"] == JEE_ADV
    wb = Workbook()
    ranks = wb.active
    ranks.title = "Rank list"
    for row in _rank_export_rows(analytics):
        ranks.append(row)
    for cell in ranks[1]:
        cell.font = Font(bold=True)
    overall = wb.create_sheet("Overall RWL")
    overall.append(["Exam", analytics["exam_name"]])
    overall.append(["Appeared", analytics["appeared"]])
    overall.append(["Average", analytics["average_score"]])
    overall.append(["Highest", analytics["highest_score"]])
    overall.append(["Lowest", analytics["lowest_score"]])
    overall.append([])
    overall.append(["Subject", "Right", "Wrong", "Left", "Invalid", "Accuracy", "Score", "Max"] + (["Partial"] if advanced else []))
    for cell in overall[7]:
        cell.font = Font(bold=True)
    rwl_rows = [analytics["overall_rwl"], *analytics["subjects"]]
    for item in rwl_rows:
        overall.append(
            [item["subject_name"], item["right"], item["wrong"], item["left"], item["invalid"], item["accuracy"], item["score"], item["max_score"]]
            + ([item["partial"]] if advanced else [])
        )

    items = wb.create_sheet("Item analysis")
    items.append(["Question", "Key", "Right", "Wrong", "Left", "Invalid", "Difficulty"] + (["Partial"] if advanced else []))
    for cell in items[1]:
        cell.font = Font(bold=True)
    for item in analytics["item_analysis"]:
        items.append([item["question_no"], item["correct"], item["right"], item["wrong"], item["left"], item["invalid"], item["difficulty"]]
                     + ([item["partial"]] if advanced else []))

    add_formatted_result_sheets(wb, exam, analytics, str(request.base_url).rstrip("/"))

    buf = BytesIO()
    wb.save(buf)
    filename = f"{exam.name.replace(' ', '_')}_rwl.xlsx"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


def _get_sheet(db: Session, exam_id: int, sheet_id: int) -> ExamSheet:
    sheet = db.get(ExamSheet, sheet_id)
    if not sheet or sheet.exam_id != exam_id:
        raise HTTPException(404, "Sheet not found")
    return sheet


@router.get("/{exam_id}/sheets/{sheet_id}/overlay")
def sheet_overlay(exam_id: int, sheet_id: int, db: Session = Depends(get_db)):
    sheet = _get_sheet(db, exam_id, sheet_id)
    if sheet.overlay_path and Path(sheet.overlay_path).exists():
        return FileResponse(sheet.overlay_path)
    if sheet.stored_path and Path(sheet.stored_path).exists():
        return FileResponse(sheet.stored_path)
    raise HTTPException(404, "Sheet image not found")


@router.get("/{exam_id}/sheets/{sheet_id}/image")
def sheet_image(exam_id: int, sheet_id: int, db: Session = Depends(get_db), original: bool | None = None, compact: bool = False):
    sheet = _get_sheet(db, exam_id, sheet_id)
    if original is not True and sheet.overlay_path and Path(sheet.overlay_path).exists():
        path = sheet.overlay_path
    elif original is False:
        raise HTTPException(404, "Sheet overlay not found")
    else:
        path = sheet.stored_path
    if not path or not Path(path).exists():
        raise HTTPException(404, "Sheet image not found")
    if original is not True and sheet.overlay_path and path == sheet.overlay_path:
        # Older syncs converted overlays to bilevel TIFF, destroying annotations.
        # Regenerate only the visual derivative; never score or update the sheet.
        from PIL import Image
        with Image.open(path) as saved:
            legacy_overlay = saved.mode in ('1', 'L')
        if legacy_overlay:
            from hashlib import sha256
            exam = _load_exam(db, exam_id)
            source = Path(sheet.stored_path)
            stat = source.stat()
            identity = sha256((str(source)+str(stat.st_size)+str(stat.st_mtime_ns)+exam.layout.config_json+'colour-overlay-v1').encode()).hexdigest()
            preview = UPLOAD_DIR/'academic-web-previews'/(identity+'.png')
            if not preview.is_file():
                rules = rules_for(exam)
                multiple = {q for q, rule in rules.items() if rule.kind == 'multiple'}
                visual = evaluate_image(load_image(source), parse_layout(exam.layout.config_json), multiple_questions=multiple)
                save_image(preview, visual['overlay'])
            path = preview
    if compact:
        from ..image_previews import compact_image
        try:path=compact_image(Path(path),UPLOAD_DIR/'academic-web-previews')
        except (OSError,ValueError):pass
    from ..image_previews import browser_image
    try:path=browser_image(Path(path),UPLOAD_DIR/'academic-web-previews')
    except (OSError,ValueError):
        raise HTTPException(422, 'Source scan could not be converted to a browser image')
    return FileResponse(path)


@router.post("/{exam_id}/sheets/bulk-delete")
def bulk_delete_sheets(exam_id: int, payload: SheetIdsIn, db: Session = Depends(get_db)):
    exam = _load_exam(db, exam_id)
    _unpublish(exam)
    removed = 0
    for sheet in list(exam.sheets):
        if sheet.id not in payload.ids:
            continue
        for path in (sheet.stored_path, sheet.overlay_path):
            if path and Path(path).exists():
                Path(path).unlink(missing_ok=True)
        db.delete(sheet)
        removed += 1
    db.commit()
    return {"ok": True, "removed": removed}


@router.put("/{exam_id}/sheets/{sheet_id}/assign", response_model=SheetOut)
def assign_sheet(
    exam_id: int, sheet_id: int, payload: AssignSheetIn,
    db: Session = Depends(get_db), user: AppUser = Depends(get_current_user),
):
    exam = _load_exam(db, exam_id)
    _unpublish(exam)
    sheet = _get_sheet(db, exam_id, sheet_id)
    student = db.get(Student, payload.student_id)
    if not student:
        raise HTTPException(404, "Student not found")
    sheet.student_id = student.id
    sheet.assigned_manually = True
    metadata=json.loads(sheet.alignment_json or '{}')
    metadata.pop('roll_review',None)
    metadata['manual_roll_confirmation']={'student_id':student.id,'detected_roll':sheet.detected_roll}
    sheet.alignment_json=json.dumps(metadata)
    if sheet.status != "error":
        sheet.error_message = ""
    if sheet.status in ("evaluated", "unmatched") and sheet.answers_json and sheet.answers_json != "{}":
        sheet.status = "evaluated"
    elif sheet.status == "unmatched":
        sheet.status = "uploaded"
    if metadata.get('reliable') is False or metadata.get('orientation_confident') is False:
        sheet.status='unmatched'
        sheet.error_message=metadata.get('orientation_note') or metadata.get('note') or 'Sheet alignment needs review before accepting results.'
    record_exam_change(db, exam_id, user, "roll_assignment", f"Assigned sheet #{sheet.id} to roll {student.roll_no}.")
    db.commit()
    db.refresh(sheet)
    return _sheet_out(sheet)


@router.post("/{exam_id}/reset-omr")
def reset_omr(exam_id: int, db: Session = Depends(get_db)):
    exam = _load_exam(db, exam_id)
    removed = 0
    for sheet in list(exam.sheets):
        for path in (sheet.stored_path, sheet.overlay_path):
            if path:
                file_path = Path(path)
                if file_path.exists() and file_path.is_file():
                    file_path.unlink()
        db.delete(sheet)
        removed += 1
    if exam.status in ("evaluated", "published"):
        exam.status = "draft"
    db.commit()
    return {"ok": True, "removed": removed, "status": exam.status}


@router.post("/{exam_id}/sample-sheet")
def make_sample_sheet(
    exam_id: int,
    roll: str = Form(...),
    answers: str = Form(""),
    db: Session = Depends(get_db),
):
    exam = _load_exam(db, exam_id)
    _unpublish(exam)
    layout = parse_layout(exam.layout.config_json)
    key = json.loads(exam.answer_key_json or "{}")
    parsed: dict[int, str] = {}
    if answers:
        parsed = {int(q): a for q, a in _validated_key(exam, _parse_key(answers, exam)).items()}
    elif key:
        parsed = {int(k): v for k, v in key.items()}
    rules = rules_for(exam)
    sample_marks: dict[int, MarkedChoices] = {
        q: frozenset(a) if rules and rules[q].kind == "multiple" else a
        for q, a in parsed.items()
        if a != "GG" and (not rules or rules[q].kind != "numeric")
    }
    image = generate_sheet(
        layout,
        roll,
        sample_marks,
        test_id=exam.test_id or "",
        test_no=exam.test_no or "",
        exam_date=str(exam.exam_date),
    )
    dest = UPLOAD_DIR / f"exam-{exam.id}" / f"sample-{uuid4().hex}.png"
    save_image(dest, image)
    sheet = ExamSheet(exam_id=exam.id, filename=dest.name, stored_path=str(dest), status="uploaded")
    db.add(sheet)
    db.commit()
    db.refresh(sheet)
    return _sheet_out(sheet)


@router.get("/{exam_id}/prefilled-omr")
def prefilled_omr_pdf(exam_id: int, db: Session = Depends(get_db)):
    exam = _load_exam(db, exam_id)
    students = assigned_students(db, exam)
    if not students:
        raise HTTPException(400, "No students assigned to this exam. Set class, section, and batch from the student list.")
    layout = parse_layout(exam.layout.config_json)
    render_studio = uses_regenerated_studio_sheet(layout)
    if render_studio:
        try:
            validate_studio_layout(layout, exam.layout.total_questions)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    else:
        sample_path = getattr(exam.layout, "sample_path", "") or ""
        if not sample_path or not Path(sample_path).exists():
            raise HTTPException(400, "Upload an OMR layout sample PDF/JPG before generating pre-filled sheets.")
        base = load_image(sample_path)
    pages = []
    exam_date = str(exam.exam_date)
    for student in students:
        fields = dict(
            roll=student.roll_no,
            student_name=student.name,
            test_id=exam.test_id or "",
            test_no=exam.test_no or "",
            exam_date=exam_date,
        )
        if render_studio:
            image = generate_studio_sheet(layout, print_prefill_fields=True, **fields)
        else:
            image = prefill_on_layout_sample(base, layout, **fields)
        pages.append(image)
    use_saved_size = render_studio or layout.get("pdf_import")
    blob = sheets_bgr_to_pdf(
        pages,
        width_mm=layout.get("page_width_mm", 210) if use_saved_size else 210,
        height_mm=layout.get("page_height_mm", 297) if use_saved_size else 297,
    )
    filename = f"{exam.name.replace(' ', '_')}_prefilled_omr.pdf"
    return StreamingResponse(
        iter([blob]),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get('/{exam_id}/tagging-status')
def exam_tagging_status(exam_id:int,online:bool=True,db:Session=Depends(get_db)):
    exam=_load_exam(db,exam_id);remote=None;warning=''
    if online:
        from ..online_tagging import fetch_tagging_status
        try:remote=fetch_tagging_status()
        except HTTPException:warning='Online tagging status could not be refreshed. Counts below use local mappings.'
    return {'teachers':tagging_status(exam,remote),'teacher_ids':exam.teacher_ids or [],'subject_ids':[m.subject_id for m in exam.subject_maps],'warning':warning}


@router.get('/assignment/teacher-options')
def exam_teacher_options(db:Session=Depends(get_db)):
    from ..teacher_models import Teacher
    return [{'id':t.id,'name':t.name,'subject_id':t.subject_id,'subject_name':t.subject.name if t.subject else ''}
            for t in db.query(Teacher).order_by(Teacher.name) if t.is_active and t.login_user and t.login_user.is_active and t.login_user.role=='teacher']


class TeacherAllotmentIn(BaseModel):
    teacher_ids:list[int]=Field(max_length=100)

@router.put('/{exam_id}/teacher-allotment')
def update_teacher_allotment(exam_id:int,payload:TeacherAllotmentIn,db:Session=Depends(get_db)):
    lock_for_change(db);exam=_load_exam(db,exam_id);set_teachers(db,exam,payload.teacher_ids);db.commit()
    from ..online_tagging import read_config,push_catalog
    warning=''
    if read_config().get('publish_secret'):
        try:push_catalog(db)
        except HTTPException:warning='Allotments saved locally. Online update failed; use Push exam & syllabus data before teachers continue.'
    else:warning='Allotments saved locally. Configure and push online data to apply website access.'
    return {'ok':True,'warning':warning}
