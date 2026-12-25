"""Exercise website reset using disposable media and account records."""
import hashlib
import secrets
import sqlite3
from contextlib import closing
from threading import Event
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app import factory_reset as reset
from app.database import Base
from app.routers import factory_reset as routes


KEY = secrets.token_urlsafe(32)
ORIGIN = {'Origin': 'https://academic.jeeneetprep.in'}


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    root = tmp_path / 'receiver'
    (root / 'database').mkdir(parents=True)
    (root / 'uploads').mkdir()
    (root / 'uploads/sheet.txt').write_text('private sample')
    engine = create_engine('sqlite:///' + str(root / 'database/omr.db'))
    Base.metadata.create_all(engine)
    with engine.begin() as db:
        db.execute(Base.metadata.tables['app_users'].insert(), [
            {'id': 1, 'username': 'owner', 'password_hash': 'retained', 'role': 'admin', 'is_active': True},
            {'id': 2, 'username': 'student', 'password_hash': 'old', 'role': 'student', 'is_active': True},
        ])
        db.execute(Base.metadata.tables['students'].insert(), {'id': 1, 'roll_no': '001', 'name': 'Student'})
        db.execute(Base.metadata.tables['academic_student_accounts'].insert(), {'user_id': 2, 'student_id': 1})
        db.execute(Base.metadata.tables['user_sessions'].insert(), [
            {'token': 'owner-session', 'user_id': 1}, {'token': 'student-session', 'user_id': 2},
        ])
    engine.dispose()
    monkeypatch.setattr(reset, 'STORAGE_ROOT', root)
    monkeypatch.setattr(reset, 'DATA_DIR', root / 'database')
    monkeypatch.setattr(reset, 'WRITES', 0)
    monkeypatch.setattr(reset, 'RESETTING', False)
    for name, value in {
        'ACADEMIC_FACTORY_RESET_ENABLED': '1', 'ACADEMIC_SUITE': '1', 'ACADEMIC_DESKTOP': '0',
        'ACADEMIC_RESET_OWNER_ID': '1', 'ACADEMIC_RESET_KEY_SHA256': hashlib.sha256(KEY.encode()).hexdigest(),
        'ACADEMIC_RESET_DATA_DIR': str(root),
    }.items():
        monkeypatch.setenv(name, value)
    return SimpleNamespace(id=1, role='admin'), root


@pytest.fixture
def client(sandbox):
    owner, _ = sandbox
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[routes.require_admin] = lambda: owner
    with TestClient(app) as client:
        yield client


def test_options_are_explicit_and_receiver_owner_only(sandbox, monkeypatch):
    owner, root = sandbox
    assert len(reset.options(owner)['options']) == 13
    for user in [SimpleNamespace(id=2, role='admin'), SimpleNamespace(id=1, role='teacher')]:
        with pytest.raises(HTTPException) as denied:
            reset.options(user)
        assert denied.value.status_code == 403
    with monkeypatch.context() as env:
        env.setenv('ACADEMIC_RESET_KEY_SHA256', 'weak')
        with pytest.raises(HTTPException) as denied:
            reset.options(owner)
        assert denied.value.status_code == 403
    monkeypatch.setenv('ACADEMIC_DESKTOP', '1')
    with pytest.raises(HTTPException):
        reset.options(owner)
    assert (root / 'database/omr.db').is_file()


def test_student_login_reset_preserves_students_owner_and_verified_backup(sandbox):
    owner, root = sandbox
    plan = reset.preview(owner, ['student_logins'])
    existing_backup = root / 'backups/website/prior.zip'
    existing_backup.parent.mkdir(parents=True)
    existing_backup.write_text('existing backup')
    result = reset.execute(owner, plan['plan_id'], KEY, reset.CONFIRMATION)
    assert result['backup_verified'] and result['owner_retained']
    with closing(reset.connection()) as db:
        assert [tuple(row) for row in db.execute('SELECT username,password_hash FROM app_users')] == [('owner', 'retained')]
        assert db.execute('SELECT COUNT(*) FROM students').fetchone()[0] == 1
        assert db.execute('SELECT COUNT(*) FROM user_sessions').fetchone()[0] == 0
    backup = next((root / 'backups/factory-reset').iterdir())
    assert (backup / 'data/uploads/sheet.txt').read_text() == 'private sample'
    assert not (backup / 'data/backups').exists()
    assert existing_backup.is_file()
    with closing(sqlite3.connect(backup / 'data/database/omr.db')) as db:
        assert db.execute('SELECT COUNT(*) FROM app_users').fetchone()[0] == 2
        assert db.execute('SELECT COUNT(*) FROM user_sessions').fetchone()[0] == 0
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    with pytest.raises(HTTPException):
        reset.execute(owner, plan['plan_id'], KEY, reset.CONFIRMATION)


def test_student_records_require_linked_login_reset(sandbox):
    owner, _ = sandbox
    plan = reset.preview(owner, ['students'])
    assert not plan['can_reset']
    assert {'id': 'student_logins', 'label': reset.OPTIONS['student_logins'][0]} in plan['required_options']


def test_wrong_key_limit_applies_across_previews(sandbox):
    owner, _ = sandbox
    plan = reset.preview(owner, ['student_logins'])
    with pytest.raises(HTTPException) as bad_confirmation:
        reset.execute(owner, plan['plan_id'], KEY, 'reset')
    assert bad_confirmation.value.status_code == 400
    wrong = secrets.token_urlsafe(32)
    for _ in range(5):
        with pytest.raises(HTTPException) as denied:
            reset.execute(owner, plan['plan_id'], wrong, reset.CONFIRMATION)
        assert denied.value.status_code == 403
        plan = reset.preview(owner, ['student_logins'])
    with pytest.raises(HTTPException) as limited:
        reset.execute(owner, plan['plan_id'], KEY, reset.CONFIRMATION)
    assert limited.value.status_code == 429
    attempts = (reset.private() / 'key-attempts.json').read_text()
    assert KEY not in attempts and wrong not in attempts
    with closing(reset.connection()) as db:
        assert db.execute('SELECT COUNT(*) FROM app_users').fetchone()[0] == 2


def test_changed_data_and_active_write_block_reset(sandbox):
    owner, _ = sandbox
    plan = reset.preview(owner, ['student_logins'])
    with reset.write_request(), pytest.raises(HTTPException) as active_write:
        reset.execute(owner, plan['plan_id'], KEY, reset.CONFIRMATION)
    assert active_write.value.status_code == 409
    with reset.maintenance(), pytest.raises(HTTPException) as maintenance:
        reset.execute(owner, plan['plan_id'], KEY, reset.CONFIRMATION)
    assert maintenance.value.status_code == 409
    with closing(reset.connection()) as db, db:
        db.execute("UPDATE app_users SET display_name='Changed' WHERE id=2")
    with pytest.raises(HTTPException) as stale:
        reset.execute(owner, plan['plan_id'], KEY, reset.CONFIRMATION)
    assert stale.value.status_code == 409
    assert not reset.RESETTING


def test_expired_preview_does_not_reset(sandbox):
    owner, _ = sandbox
    plan = reset.preview(owner, ['student_logins'])
    saved = reset.read('plan.json')
    saved['expires'] = 0
    reset.write('plan.json', saved)
    with pytest.raises(HTTPException) as expired:
        reset.execute(owner, plan['plan_id'], KEY, reset.CONFIRMATION)
    assert expired.value.status_code == 409


def test_queued_restore_blocks_reset(sandbox):
    owner, root = sandbox
    plan = reset.preview(owner, ['student_logins'])
    pending = root / 'backups/website/pending.json'
    pending.parent.mkdir(parents=True)
    pending.write_text('{}')
    with pytest.raises(HTTPException) as queued:
        reset.execute(owner, plan['plan_id'], KEY, reset.CONFIRMATION)
    assert queued.value.status_code == 409
    assert pending.is_file() and not reset.RESETTING


def test_backup_failure_leaves_records_untouched(sandbox, monkeypatch):
    owner, _ = sandbox
    plan = reset.preview(owner, ['student_logins'])

    def fail(*args, **kwargs):
        raise OSError('test backup failure')

    monkeypatch.setattr(reset.shutil, 'copytree', fail)
    with pytest.raises(OSError):
        reset.execute(owner, plan['plan_id'], KEY, reset.CONFIRMATION)
    with closing(reset.connection()) as db:
        assert db.execute('SELECT COUNT(*) FROM app_users').fetchone()[0] == 2
    assert not reset.RESETTING
    assert reset.status(owner)['failed']


def test_selecting_all_data_retains_only_owner_in_disposable_database(sandbox):
    owner, root = sandbox
    sync_private = root / 'private/academic-sync'
    sync_private.mkdir(parents=True)
    (sync_private / 'instance.json').write_text('{"id":"old-lineage"}')
    plan = reset.preview(owner, list(reset.OPTIONS))
    assert plan['can_reset'], plan
    reset.execute(owner, plan['plan_id'], KEY, reset.CONFIRMATION)
    with closing(reset.connection()) as db:
        assert db.execute('SELECT COUNT(*) FROM students').fetchone()[0] == 0
        assert db.execute('SELECT COUNT(*) FROM app_users').fetchone()[0] == 1
        assert db.execute('PRAGMA foreign_key_check').fetchone() is None
    assert 'old-lineage' not in (sync_private / 'instance.json').read_text()


def test_execute_endpoint_does_not_echo_invalid_key(client, sandbox):
    owner, _ = sandbox
    plan = reset.preview(owner, ['student_logins'])
    payload = {'key': KEY, 'plan_id': plan['plan_id'], 'confirmation': 123}
    response = client.post('/api/factory-reset/execute', json=payload, headers=ORIGIN)
    assert response.status_code == 400 and KEY not in response.text
    response = client.post('/api/factory-reset/execute', json={**payload, 'confirmation': reset.CONFIRMATION})
    assert response.status_code == 403 and KEY not in response.text


def test_execute_endpoint_runs_backup_before_removing_records(client, sandbox, monkeypatch):
    owner, _ = sandbox
    plan = reset.preview(owner, ['student_logins'])
    copying, allow_copy, finished = Event(), Event(), Event()
    copytree = reset.shutil.copytree
    run_background = reset.run_background

    def pause_copy(*args, **kwargs):
        copying.set()
        assert allow_copy.wait(10)
        return copytree(*args, **kwargs)

    def observed_background(plan):
        try:
            run_background(plan)
        finally:
            finished.set()

    monkeypatch.setattr(reset.shutil, 'copytree', pause_copy)
    monkeypatch.setattr(reset, 'run_background', observed_background)
    try:
        payload = {'key': KEY, 'plan_id': plan['plan_id'], 'confirmation': reset.CONFIRMATION}
        response = client.post('/api/factory-reset/execute', json=payload, headers=ORIGIN)
        assert response.status_code == 202 and KEY not in response.text
        assert copying.wait(10)
        status = client.get('/api/factory-reset/progress').json()
        assert status['running'] and status['phase'] == 'Creating private backup'
        with pytest.raises(HTTPException) as locked, reset.write_request():
            pytest.fail('Maintenance must block writes')
        assert locked.value.status_code == 503
        with closing(reset.connection()) as db:
            assert db.execute('SELECT COUNT(*) FROM app_users').fetchone()[0] == 2
    finally:
        allow_copy.set()
        assert finished.wait(10)
    status = client.get('/api/factory-reset/progress').json()
    assert not status['running'] and not status['failed'] and status['step'] == status['total']
    with closing(reset.connection()) as db:
        assert db.execute('SELECT COUNT(*) FROM app_users').fetchone()[0] == 1
