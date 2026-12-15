"""Historical evidence imports and teacher-reviewed performance summaries."""
import json
import zipfile
from datetime import date, datetime
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from ..database import get_db
from ..academic import lock_for_change
from ..historical_marks import HistoricalTestIn, HEADERS, MAX_BYTES, canonical, parse_file, records
from ..models import Student, AppUser
from ..permissions import require_resource_permission
from ..security import get_current_user
from ..report_models import HistoricalTest, ReportReview
from ..report_evidence import build_report
from ..syllabus_service import workbook
from .performance import build_performance

router = APIRouter(prefix='/api/students', tags=['student-reports'], dependencies=[Depends(require_resource_permission)])


def require_student(db, student_id):
    if not db.get(Student, student_id):
        raise HTTPException(404, 'Student not found')


def history_payload(db, student_id):
    require_student(db, student_id)
    rows, state = records(db, student_id)
    rows.sort(key=lambda row: (json.loads(row.data_json)['exam_date'], row.id), reverse=True)
    return {'state': state, 'tests': [{'id': row.id, **json.loads(row.data_json)} for row in rows]}


@router.get('/{student_id}/historical-tests')
def historical_tests(student_id: int, db: Session = Depends(get_db)):
    return history_payload(db, student_id)


@router.get('/{student_id}/historical-tests/template.xlsx')
def historical_template(student_id: int, db: Session = Depends(get_db)):
    require_student(db, student_id)
    data = workbook(HEADERS, [])
    return Response(data, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': 'attachment; filename=historical-test-marks.xlsx'})


@router.post('/{student_id}/historical-tests/preview')
def preview_history(student_id: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    current = history_payload(db, student_id)
    try:
        tests = parse_file(file.file.read(MAX_BYTES + 1), file.filename or '')
    except (ValueError, TypeError, UnicodeError, zipfile.BadZipFile, KeyError) as exc:
        raise HTTPException(400, str(exc)) from exc
    existing = {t['external_id'].casefold(): t for t in current['tests']}
    changes = []
    for test in tests:
        previous = existing.get(test.external_id.casefold())
        status = 'new' if previous is None else 'unchanged' if canonical({k: v for k, v in previous.items() if k != 'id'}) == canonical(test.model_dump(mode='json')) else 'replace'
        changes.append({'external_id': test.external_id, 'name': test.name, 'status': status})
    return {'state': current['state'], 'tests': [t.model_dump(mode='json') for t in tests], 'changes': changes}


class ImportIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    state: str = Field(min_length=64, max_length=64)
    tests: list[HistoricalTestIn] = Field(min_length=1, max_length=500)
    replace_existing: bool = False


@router.post('/{student_id}/historical-tests/import')
def import_history(student_id: int, payload: ImportIn, db: Session = Depends(get_db)):
    lock_for_change(db)
    require_student(db, student_id)
    rows, state = records(db, student_id)
    if state != payload.state:
        raise HTTPException(409, 'Historical marks changed since preview. Preview the file again.')
    keys = [t.external_id.casefold() for t in payload.tests]
    if len(keys) != len(set(keys)):
        raise HTTPException(400, 'A batch cannot repeat a Test ID')
    existing = {r.external_id.casefold(): r for r in rows}
    created = updated = unchanged = 0
    # Validate every conflict before modifying any row.
    for t in payload.tests:
        row = existing.get(t.external_id.casefold())
        if row and row.data_json != canonical(t.model_dump(mode='json')) and not payload.replace_existing:
            raise HTTPException(409, f'Test {t.external_id} already has different marks. Enable replacement explicitly or change its Test ID.')
    for t in payload.tests:
        value = canonical(t.model_dump(mode='json'))
        row = existing.get(t.external_id.casefold())
        if row is None:
            db.add(HistoricalTest(student_id=student_id, external_id=t.external_id.casefold(), data_json=value)); created += 1
        elif row.data_json == value:
            unchanged += 1
        else:
            row.data_json = value; row.updated_at = datetime.now(); updated += 1
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, 'Historical tests changed during import. Preview and retry.') from exc
    return {'created': created, 'updated': updated, 'unchanged': unchanged}


@router.delete('/{student_id}/historical-tests/{test_id}')
def delete_history(student_id: int, test_id: int, db: Session = Depends(get_db)):
    row = db.query(HistoricalTest).filter_by(id=test_id, student_id=student_id).one_or_none()
    if row is None:
        raise HTTPException(404, 'Imported test not found')
    db.delete(row); db.commit()
    return {'ok': True}


def report_context(curriculum_id=None, exam_type=None, from_date=None, to_date=None, cohort='same_exam'):
    if cohort not in ('same_exam', 'class', 'section', 'session'):
        raise HTTPException(400, 'Choose an available comparison group')
    return dict(curriculum_id=curriculum_id, exam_type=exam_type, from_date=from_date, to_date=to_date, cohort=cohort)


def report_for(db, student_id, context):
    return build_report(db, student_id, build_performance(db, student_id, **context), context)


@router.get('/{student_id}/performance/report')
def performance_report(student_id: int, curriculum_id: int | None = None, exam_type: str | None = None,
                       from_date: date | None = None, to_date: date | None = None, cohort: str = 'same_exam', db: Session = Depends(get_db)):
    return report_for(db, student_id, report_context(curriculum_id, exam_type, from_date, to_date, cohort))


class ReviewItem(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1500)
    include: bool = True


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    fingerprint: str = Field(min_length=64, max_length=64)
    items: dict[str, ReviewItem] = Field(default_factory=dict, max_length=12)
    teacher_summary: str = Field(default='', max_length=4000)


@router.put('/{student_id}/performance/report-review')
def save_report_review(student_id: int, payload: ReviewIn, curriculum_id: int | None = None, exam_type: str | None = None,
                       from_date: date | None = None, to_date: date | None = None, cohort: str = 'same_exam',
                       db: Session = Depends(get_db), user: AppUser = Depends(get_current_user)):
    lock_for_change(db)
    report = report_for(db, student_id, report_context(curriculum_id, exam_type, from_date, to_date, cohort))
    if report['fingerprint'] != payload.fingerprint:
        raise HTTPException(409, 'Report evidence changed. Reload and review it again.')
    if not set(payload.items).issubset({i['id'] for i in report['items']}):
        raise HTTPException(400, 'Review only observations in the current report')
    row = db.query(ReportReview).filter_by(student_id=student_id, context_key=report['context_key']).one_or_none()
    if row is None:
        row = ReportReview(student_id=student_id, context_key=report['context_key']); db.add(row)
    row.fingerprint = report['fingerprint']; row.items_json = canonical({k: v.model_dump() for k, v in payload.items.items()})
    row.teacher_summary = payload.teacher_summary; row.baseline_json = canonical(report['baseline'])
    row.reviewed_by = user.display_name or user.username; row.reviewed_at = datetime.now()
    db.commit()
    return {'ok': True}
