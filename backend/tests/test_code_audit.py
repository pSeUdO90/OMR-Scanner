"""Regression coverage for the source and database audit. Uses isolated test data."""
from datetime import date, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import event

from app import academic_sync as sync
from app.analytics.jobs import _report_cache_key, create_report_job
from app.analytics.settings import merge_settings
from app.analytics.store import load_settings, save_exam_override, save_settings
from app.database import SessionLocal, engine
from app.exam_teachers import tagging_status
from app.models import AppUser, Exam, ExamSheet, Student, OmrLayout
from app.routers.exams import list_exams
from test_analytics_pdf import _snapshot
from test_syllabus import setup_library, save
from test_storage_and_student_import import workbook


def test_partial_exam_override_preserves_institution_rules():
    with SessionLocal() as db:
        original, _ = load_settings(db)
        try:
            save_settings(db, {"rules": {"accuracy_threshold": 77, "coverage_threshold": 83}}, author_user_id=None)
            layout = OmrLayout(slug="audit-override-" + uuid4().hex, name="Audit override layout", total_questions=1, options="ABCD", config_json="{}")
            db.add(layout); db.flush()
            exam = Exam(name="Audit override", exam_date=date.today(), exam_type="Mock", layout_id=layout.id)
            db.add(exam); db.commit()
            save_exam_override(db, exam.id, {"rules": {"peer_min_cohort": 19}}, author_user_id=None)
            settings, _ = load_settings(db, exam_id=exam.id)
            assert settings.rules.accuracy_threshold == 77
            assert settings.rules.coverage_threshold == 83
            assert settings.rules.peer_min_cohort == 19
            from app.analytics.store import clear_exam_override
            clear_exam_override(db, exam.id)
            # Leave synthetic rows in the isolated test database. Other audit
            # tables may retain references to the exam or layout.
            db.commit()
        finally:
            save_settings(db, original.model_dump(), author_user_id=None)


def test_report_cache_tracks_content_and_ignores_generation_time():
    snapshot = _snapshot('admin')
    settings = merge_settings()
    first = _report_cache_key(snapshot, settings, None)
    snapshot.meta.generated_at += timedelta(seconds=1)
    assert _report_cache_key(snapshot, settings, None) == first
    for change in ('identity', 'question', 'peer', 'note', 'sheet'):
        updated = snapshot.model_copy(deep=True)
        if change == 'identity': updated.student.name = 'Updated Student'
        if change == 'question': updated.questions[0].outcome = 'wrong'
        if change == 'peer': updated.standing.rank = 99
        if change == 'note': updated.confidential_notes.append('Updated note')
        if change == 'sheet': updated.meta.sheet_id += 1
        assert _report_cache_key(updated, settings, None) != first
    assert _report_cache_key(snapshot, settings, {'topic': ('Revise', 'Changed guidance')}) != first


def test_unpublished_report_cannot_reuse_a_completed_job(setup_library, tmp_path):
    client, curriculum, subjects, nodes, exams = setup_library
    student_id = sheet_id = None
    try:
      with SessionLocal() as db:
        exam = db.get(Exam, exams[0])
        student = Student(roll_no=uuid4().hex, name='Audit student')
        db.add(student); db.flush(); student_id = student.id
        sheet = ExamSheet(exam_id=exam.id, student_id=student.id, filename='audit', stored_path='', status='evaluated')
        db.add(sheet); db.commit(); sheet_id = sheet.id
        # Reproduce an unexpired PDF generated while this exam was published.
        from app.analytics.rules import snapshot_cache_key
        from app.analytics_models import AnalyticsReportJob
        settings, version = load_settings(db, exam_id=exam.id)
        revision = '|'.join(str(getattr(sheet, field) or 0) for field in (
            'raw_score', 'max_score', 'right_count', 'wrong_count', 'left_count', 'invalid_count', 'partial_count',
        ))
        cached_pdf = tmp_path / 'previously-published.pdf'
        cached_pdf.write_bytes(b'%PDF-synthetic-test')
        cached = AnalyticsReportJob(
            cache_key=snapshot_cache_key(student_id=student.id, exam_id=exam.id, result_revision=revision,
                settings_version=version, cohort_size=1, analytics_version='2.1-template-v1.2'),
            exam_id=exam.id, sheet_id=sheet.id, audience='student', settings_version=version,
            status='complete', pdf_path=str(cached_pdf), expires_at=datetime.now() + timedelta(days=1),
        )
        db.add(cached); db.commit()
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as rejected:
            create_report_job(db, user=db.query(AppUser).filter_by(username='admin').one(), exam_id=exam.id, sheet_id=sheet.id, audience='student')
        assert rejected.value.status_code == 404
    finally:
        with SessionLocal() as db:
            from app.analytics_models import AnalyticsReportJob
            db.query(AnalyticsReportJob).filter(AnalyticsReportJob.sheet_id == sheet_id).delete()
            if sheet_id:
                db.query(ExamSheet).filter(ExamSheet.id == sheet_id).delete()
            if student_id:
                db.query(Student).filter(Student.id == student_id).delete()
            db.commit()


def test_exam_list_uses_counts_without_loading_scan_rows(setup_library):
    client, curriculum, subjects, nodes, exams = setup_library
    assert save(client, curriculum['id'], exams[0], 0, [{'question_no': 1, 'concept_ids': [nodes[0]['id']]}]).status_code == 200
    with SessionLocal() as db:
        db.add_all([ExamSheet(exam_id=exams[0], filename=str(i), stored_path='', status=status) for i,status in enumerate(['uploaded','evaluated','unmatched'])])
        db.commit()
    statements = []
    def track(conn, cursor, statement, parameters, context, executemany): statements.append(statement)
    event.listen(engine, 'before_cursor_execute', track)
    try:
        with SessionLocal() as db:
            rows = list_exams(db)
            row = next(r for r in rows if r.id == exams[0])
            assert (row.sheet_count, row.evaluated_count) == (3, 2)
            assert not any(isinstance(item, ExamSheet) for item in db.identity_map.values())
            assert row.tagging_status == tagging_status(db.get(Exam, row.id))
    finally:
        event.remove(engine, 'before_cursor_execute', track)
    # Tag progress uses EXISTS rather than one concept query per question.
    assert not any('FROM question_concepts' in sql and 'EXISTS' not in sql for sql in statements)


def test_import_persists_registered_assignment_spelling():
    from conftest import TestClient
    from app.main import app
    client = TestClient(app); roll = uuid4().hex
    result = client.post('/api/students/import', files={'file': ('students.xlsx', workbook([[roll, 'Audit import', '', ' 12 ', 'a']]), 'application/octet-stream')})
    assert result.status_code == 200, result.text
    with SessionLocal() as db:
        student = db.query(Student).filter_by(roll_no=roll).one()
        assert (student.class_name, student.section) == ('12', 'A')
        sid = student.id
    assert client.delete(f'/api/students/{sid}').status_code == 200


def test_sync_private_replace_retries_transient_windows_denial(tmp_path, monkeypatch):
    from pathlib import Path
    monkeypatch.setattr(sync, 'PRIVATE', tmp_path)
    sync.write_private('progress.json', {'phase': 'old'})
    replace = Path.replace; calls = []
    def transient(path, target):
        calls.append(path)
        if len(calls) < 3: raise PermissionError('transient reader')
        return replace(path, target)
    monkeypatch.setattr(Path, 'replace', transient)
    monkeypatch.setattr(sync.time, 'sleep', lambda _: None)
    sync.write_private('progress.json', {'phase': 'new'})
    assert sync.read_private('progress.json') == {'phase': 'new'}
    assert len(calls) == 3 and not list(tmp_path.glob('*.tmp'))


def test_sync_failed_replace_keeps_original_and_removes_temporary(tmp_path, monkeypatch):
    from pathlib import Path
    monkeypatch.setattr(sync, 'PRIVATE', tmp_path)
    sync.write_private('progress.json', {'phase': 'old'})
    def denied(path, target): raise PermissionError('permanent denial')
    monkeypatch.setattr(Path, 'replace', denied)
    monkeypatch.setattr(sync.time, 'sleep', lambda _: None)
    with pytest.raises(PermissionError): sync.write_private('progress.json', {'phase': 'new'})
    assert sync.read_private('progress.json') == {'phase': 'old'}
    assert not list(tmp_path.glob('*.tmp'))
