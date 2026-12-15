"""Poll Hostinger and reconcile teacher tags with local exam mappings."""
import hashlib
import re
import ssl
import threading
from datetime import datetime, timezone
from time import monotonic

import httpx
import truststore
from fastapi import HTTPException
from pydantic import BaseModel, Field, StrictInt, ValidationError

from . import online_tagging as connection
from .academic import lock_for_change
from .database import SessionLocal
from .models import AppUser, Exam
from .online_tag_models import OnlineTagReview, OnlineTagSnapshot
from .routers.question_mapping import Batch, Entry, save_batch
from .syllabus_models import Curriculum, ExamSyllabus
from .syllabus_service import catalog, mapping_dict, mapping_rows

INTERVAL = 120
_pull_lock = threading.Lock()
_last_result = None
_last_error = None


class ExamIdentity(BaseModel):
    name: str
    exam_date: str
    total_questions: StrictInt


class Tag(BaseModel):
    question_no: StrictInt = Field(gt=0)
    concept_ids: list[StrictInt] = Field(max_length=12)
    primary_concept_id: StrictInt | None
    suggestion: str = Field(default="", max_length=2000)
    identity: ExamIdentity

    def normalized(self):
        return self.model_copy(update={
            "concept_ids": sorted(self.concept_ids),
            "primary_concept_id": self.primary_concept_id if len(self.concept_ids) != 1 else self.concept_ids[0],
        })


class Snapshot(BaseModel):
    version: str = Field(pattern=r"^[a-f0-9]{64}$")
    questions: list[Tag]


def mapping_for(local, tag):
    # Online sync changes concept selections only, never local teaching metadata.
    return Entry(**{
        **(local or {}), "question_no": tag.question_no,
        "concept_ids": tag.concept_ids, "primary_concept_id": tag.primary_concept_id,
    })


def invalid_reason(exam, assignment, curriculum, nodes, tag):
    if tag.identity.model_dump() != {
        "name": exam.name, "exam_date": exam.exam_date.isoformat(), "total_questions": exam.layout.total_questions,
    }:
        return "The online exam details do not match this exam."
    if not assignment or not curriculum or curriculum.id != assignment.curriculum_id or curriculum.archived:
        return "This exam is not linked to the same active syllabus."
    if tag.question_no > exam.layout.total_questions:
        return "This question number is outside the exam."
    subjects = {m.subject_id for m in exam.subject_maps if m.start_q <= tag.question_no <= m.end_q}
    ids = set(tag.concept_ids)
    if (len(ids) != len(tag.concept_ids)
            or (tag.primary_concept_id is not None and tag.primary_concept_id not in ids)):
        return "The online concept selection is invalid."
    if len(subjects) != 1 or any(
        node_id not in nodes or nodes[node_id]["effective_archived"]
        or nodes[node_id]["subject_id"] not in subjects or ids.intersection(nodes[node_id]["ancestors"])
        for node_id in ids
    ):
        return "An online concept is unavailable or does not match the question subject."
    return ""


def exam_context(db, exam_id, curriculum_id):
    exam = db.get(Exam, exam_id)
    assignment = db.get(ExamSyllabus, exam_id)
    curriculum = db.get(Curriculum, curriculum_id)
    nodes = {n["id"]: n for n in catalog(db, curriculum_id)} if curriculum else {}
    local = {row.question_no: mapping_dict(row) for row in mapping_rows(db, exam_id)}
    return exam, assignment, curriculum, nodes, local


def reconcile(db, exam_id, curriculum_id, snapshot, user_id=None):
    lock_for_change(db)
    if not db.get(Exam, exam_id):
        return 0
    receipt = db.get(OnlineTagSnapshot, (exam_id, curriculum_id))
    if receipt and receipt.version == snapshot.version:
        return 0
    exam, assignment, curriculum, nodes, local = exam_context(db, exam_id, curriculum_id)
    if user_id is None:
        user_id = db.query(AppUser.id).filter_by(role="admin", is_active=True).order_by(AppUser.id).limit(1).scalar()
    if user_id is None:
        raise HTTPException(409, "An active local administrator is required for online tag imports.")
    known = {r.question_no: r for r in db.query(OnlineTagReview).filter_by(
        exam_id=exam_id, curriculum_id=curriculum_id)}
    incoming = {q.question_no: q.normalized() for q in snapshot.questions}
    if len(incoming) != len(snapshot.questions):
        raise HTTPException(502, "Hostinger returned duplicate question numbers.")
    changes = []
    for q, tag in incoming.items():
        previous = known.get(q)
        fingerprint = hashlib.sha256(tag.model_dump_json().encode()).hexdigest()
        if previous and previous.fingerprint == fingerprint:
            continue
        current = local.get(q)
        # A first-time empty row is not a request to erase a local mapping.
        if not tag.concept_ids and not tag.suggestion and not (previous and previous.payload["concept_ids"]):
            if previous:
                previous.payload, previous.fingerprint = tag.model_dump(), fingerprint
                previous.state, previous.reason = "kept", ""
            continue
        reason = invalid_reason(exam, assignment, curriculum, nodes, tag)
        if not reason and tag.suggestion:
            reason = "The teacher suggested a missing syllabus entry."
        matches = (
            sorted((current or {}).get("concept_ids", [])) == tag.concept_ids
            and (current or {}).get("primary_concept_id") == tag.primary_concept_id
        )
        if not reason and not matches:
            if (current and current["concept_ids"]) or (previous and previous.state in ("applied", "kept")):
                reason = "The online tags differ from the local mapping or an earlier review."
            elif tag.concept_ids:
                changes.append(mapping_for(current, tag))
        if not previous:
            previous = OnlineTagReview(exam_id=exam_id, curriculum_id=curriculum_id, question_no=q)
            db.add(previous)
        previous.payload, previous.fingerprint = tag.model_dump(), fingerprint
        previous.state, previous.reason = ("review", reason) if reason else ("applied", "")
    # Chunk for larger legacy layouts; mapping writes and receipts commit together.
    if changes:
        for start in range(0, len(changes), 300):
            if start:
                db.refresh(assignment)
            save_batch(db, exam_id, Batch(curriculum_id=curriculum_id, expected_revision=assignment.revision,
                                          questions=changes[start:start+300]), user_id, source="online_auto", commit=False)
    if receipt:
        receipt.version = snapshot.version
    else:
        db.add(OnlineTagSnapshot(exam_id=exam_id, curriculum_id=curriculum_id, version=snapshot.version))
    db.commit()
    return len(changes)


def pull_status():
    config = connection.read_config()
    with SessionLocal() as db:
        pending = db.query(OnlineTagReview).filter_by(state="review").count()
    return {
        "enabled": connection.configured(config) and config.get("auto_pull", True),
        "interval_seconds": INTERVAL, "running": _pull_lock.locked(),
        "last_result": _last_result, "last_error": _last_error, "pending": pending,
    }


def fetch_index(client, config):
    index = connection.request_tags(client, config, {"action": "tag_revision_index"}).get("index")
    if not isinstance(index, dict) or any(
        not re.fullmatch(r"[1-9]\d*:[1-9]\d*", key)
        or not isinstance(version, str) or not re.fullmatch(r"[a-f0-9]{64}", version)
        for key, version in index.items()
    ):
        raise HTTPException(502, "Hostinger returned an invalid tag index.")
    return index


def fetch_record(client, config, exam_id, curriculum_id):
    body = connection.request_tags(client, config, {
        "action": "pull_tag_record", "exam_id": exam_id, "syllabus_id": curriculum_id,
    }).get("record")
    return Snapshot.model_validate(body) if body is not None else None


def preview_test_tags():
    """Run the same read protocol against test without touching the working database."""
    config = connection.read_config("test")
    if not connection.configured(config, "test"):
        raise HTTPException(400, "Configure the test connection in Settings → Sync first.")
    records = tagged = suggestions = 0
    try:
        with httpx.Client(timeout=20, follow_redirects=False, verify=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)) as client:
            for key in fetch_index(client, config):
                record = fetch_record(client, config, *map(int, key.split(":")))
                if record is None:
                    continue
                records += 1
                tagged += sum(bool(question.concept_ids) for question in record.questions)
                suggestions += sum(bool(question.suggestion) for question in record.questions)
    except ValidationError:
        raise HTTPException(502, "Hostinger returned invalid question tags.") from None
    return {"records": records, "tagged": tagged, "suggestions": suggestions}


def pull_once(user_id=None, *, stop=None):
    global _last_result, _last_error
    if not _pull_lock.acquire(blocking=False):
        raise HTTPException(409, "An online tag pull is already running.")
    try:
        config = connection.read_config()
        if not connection.configured(config):
            if stop is not None:
                return
            raise HTTPException(400, "Configure the online connection in Settings → Sync first.")
        if stop is not None and not config.get("auto_pull", True):
            return
        with httpx.Client(timeout=20, follow_redirects=False, verify=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)) as client:
            index = fetch_index(client, config)
            with SessionLocal() as db:
                exams = {exam_id for exam_id, in db.query(Exam.id)}
                known = {(r.exam_id, r.curriculum_id): r.version for r in db.query(OnlineTagSnapshot)}
            applied = 0
            for key, version in index.items():
                if stop is not None and stop.is_set():
                    return
                exam_id, curriculum_id = map(int, key.split(":"))
                if exam_id not in exams or known.get((exam_id, curriculum_id)) == version:
                    continue
                snapshot = fetch_record(client, config, exam_id, curriculum_id)
                if snapshot is None:  # Record removed since the index read; never erase local mappings.
                    continue
                with SessionLocal() as db:
                    applied += reconcile(db, exam_id, curriculum_id, snapshot, user_id)
        _last_result = {"at": datetime.now(timezone.utc).isoformat(), "applied": applied}
        _last_error = None
        return _last_result
    except (HTTPException, ValidationError) as error:
        if isinstance(error, ValidationError):
            error = HTTPException(502, "Hostinger returned invalid question tags.")
        _last_error = str(error.detail)
        raise error from None
    except Exception:
        _last_error = "The pull could not finish. GVOMR will retry on the next check."
        raise
    finally:
        _pull_lock.release()


def repeat_pull(stop, logger):
    wait = INTERVAL
    while not stop.wait(wait):
        started = monotonic()
        try:
            pull_once(stop=stop)
        except HTTPException:
            pass  # The Sync page shows connection failures; retry without filling the log.
        except Exception:
            logger.exception("Online question tag pull failed")
        wait = max(0, INTERVAL - (monotonic() - started))


def review_rows(db, exam_id):
    if not db.get(Exam, exam_id):
        raise HTTPException(404, "Exam not found.")
    return [
        {"curriculum_id": row.curriculum_id, "question_no": row.question_no,
         "fingerprint": row.fingerprint, "reason": row.reason, **row.payload}
        for row in db.query(OnlineTagReview).filter_by(exam_id=exam_id, state="review")
        .order_by(OnlineTagReview.question_no, OnlineTagReview.curriculum_id)
    ]


def resolve(db, exam_id, curriculum_id, question_no, decision, fingerprint, expected_revision, user_id):
    lock_for_change(db)
    row = db.get(OnlineTagReview, (exam_id, curriculum_id, question_no))
    if not row or row.state != "review" or row.fingerprint != fingerprint:
        raise HTTPException(409, "This online tag changed. Reload the review before deciding.")
    if decision == "apply":
        exam, assignment, curriculum, nodes, local = exam_context(db, exam_id, curriculum_id)
        if not exam:
            raise HTTPException(404, "Exam not found.")
        tag = Tag.model_validate(row.payload)
        if tag.suggestion:
            raise HTTPException(409, "Add the missing entry in Syllabus, map it locally, then close this review.")
        reason = invalid_reason(exam, assignment, curriculum, nodes, tag)
        if reason:
            raise HTTPException(409, reason)
        save_batch(db, exam_id, Batch(curriculum_id=curriculum_id, expected_revision=expected_revision,
                                     questions=[mapping_for(local.get(question_no), tag)]), user_id,
                   source="online_review", commit=False)
    row.state = "applied" if decision == "apply" else "kept"
    row.reason = ""
    db.commit()
