import shutil
import sqlite3
import stat
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile, ZipInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine

from app import backup_restore as service
from app.database import Base
from app.routers import backup_restore as routes
from app.security import get_current_user, hash_password


ORIGIN = 'https://academic.example.test'
PASSWORD = 'test-only-non-default-password'


@pytest.fixture
def root(tmp_path):
    root = tmp_path / 'website'
    (root / 'database').mkdir(parents=True)
    (root / 'uploads').mkdir()
    private = root / 'private'
    private.mkdir()
    (private / 'private-config.json').write_text('never store this file in a ZIP')
    logo = root / 'uploads' / 'logo.png'
    Image.new('RGB', (12, 16), 'white').save(logo)
    engine = create_engine('sqlite:///' + str(root / service.DATABASE))
    Base.metadata.create_all(engine)
    with engine.begin() as db:
        db.execute(Base.metadata.tables['app_users'].insert(), {
            'id': 1, 'username': 'school-owner', 'password_hash': hash_password(PASSWORD), 'role': 'admin', 'is_active': True,
        })
        db.execute(Base.metadata.tables['students'].insert(), {'id': 1, 'roll_no': '001', 'name': 'Saved name'})
        db.execute(Base.metadata.tables['app_settings'].insert(), {'id': 1, 'logo_path': str(logo)})
        db.execute(Base.metadata.tables['user_sessions'].insert(), {'token': 'session-preserved-only-live', 'user_id': 1})
    engine.dispose()
    return root


def progress(_phase, _percent):
    pass


def create(root):
    result = service.create_backup(root, progress)
    return service.store(root) / result['name']


def current(root):
    with closing(service.readonly(root / service.DATABASE)) as db:
        return (
            db.execute('SELECT name FROM students WHERE id=1').fetchone()[0],
            db.execute('SELECT COUNT(*) FROM user_sessions').fetchone()[0],
            db.execute('SELECT logo_path FROM app_settings WHERE id=1').fetchone()[0],
        )


def queue(root, path, scratch):
    directory = service.store(root)
    upload_id = 'b' * 32
    inbox = directory / 'incoming'
    inbox.mkdir(exist_ok=True)
    upload = inbox / (upload_id + '.zip')
    shutil.copyfile(path, upload)
    scratch.mkdir()
    reviewed = service.inspect_archive(root, upload, scratch, progress)
    service.atomic_json(directory / 'pending.json', {'id': upload_id, 'manifest_digest': reviewed['manifest_digest']})
    return directory, upload


def test_zip_download_roundtrip_keeps_records_and_rebases_media(root, tmp_path):
    archive = create(root)
    assert service.ARCHIVE_NAME.fullmatch(archive.name)
    with ZipFile(archive) as zip_file:
        assert set(zip_file.namelist()) == {service.DATABASE, service.MANIFEST, 'media/000001.png'}
        assert b'session-preserved-only-live' not in zip_file.read(service.DATABASE)
        assert b'never store this file' not in zip_file.read(service.DATABASE)
    assert current(root)[1] == 1
    directory, _ = queue(root, archive, tmp_path / 'review')
    with closing(sqlite3.connect(root / service.DATABASE)) as live, live:
        live.execute("UPDATE students SET name='Edited after backup' WHERE id=1")
    service.apply_pending_restore(root)
    status = service.read_json(directory / 'restore-status.json')
    assert status['state'] == 'completed'
    assert not (directory / 'pending.json').exists()
    name, sessions, logo = current(root)
    assert (name, sessions) == ('Saved name', 0)
    assert (root / 'uploads' / 'website-restored') in Path(logo).parents
    with Image.open(logo) as image:
        assert image.size == (12, 16)
    with ZipFile(directory / status['rollback']) as zip_file:
        scratch = tmp_path / 'rollback.db'
        scratch.write_bytes(zip_file.read(service.DATABASE))
    with closing(service.readonly(scratch)) as db:
        assert db.execute('SELECT name FROM students WHERE id=1').fetchone()[0] == 'Edited after backup'


@pytest.mark.parametrize('bad_entry', ['../escaped.png', 'symlink', 'oversized', 'hash'])
def test_unsafe_or_tampered_archives_are_rejected(root, tmp_path, bad_entry, monkeypatch):
    original = create(root)
    altered = tmp_path / 'bad.zip'
    with ZipFile(original) as source, ZipFile(altered, 'w') as target:
        for name in source.namelist():
            data = source.read(name)
            if name == 'media/000001.png' and bad_entry == 'symlink':
                info = ZipInfo(name)
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                target.writestr(info, data)
            else:
                target.writestr(name, data[::-1] if name == 'media/000001.png' and bad_entry == 'hash' else data)
        if bad_entry == '../escaped.png':
            target.writestr(bad_entry, 'unsafe')
    if bad_entry == 'oversized':
        monkeypatch.setattr(service, 'MAX_EXPANDED', 1)
    scratch = tmp_path / 'review'
    scratch.mkdir()
    with pytest.raises(service.BackupError):
        service.inspect_archive(root, altered, scratch, progress)
    assert not (tmp_path / 'escaped.png').exists()
    assert current(root)[0] == 'Saved name'


def test_restore_failure_keeps_current_records(root, tmp_path, monkeypatch):
    directory, _ = queue(root, create(root), tmp_path / 'review')
    with closing(sqlite3.connect(root / service.DATABASE)) as live, live:
        live.execute("UPDATE students SET name='Latest name' WHERE id=1")

    def no_disk_space(*_args):
        raise OSError('synthetic disk failure')

    monkeypatch.setattr(service, 'create_backup', no_disk_space)
    service.apply_pending_restore(root)
    status = service.read_json(directory / 'restore-status.json')
    assert status['state'] == 'failed'
    assert not (directory / 'pending.json').exists()
    assert current(root)[:2] == ('Latest name', 1)


def test_replacement_after_review_is_rejected(root, tmp_path):
    directory, upload = queue(root, create(root), tmp_path / 'review')
    with closing(sqlite3.connect(root / service.DATABASE)) as live, live:
        live.execute("UPDATE students SET name='Latest name' WHERE id=1")
    shutil.copyfile(create(root), upload)
    service.apply_pending_restore(root)
    status = service.read_json(directory / 'restore-status.json')
    assert status['state'] == 'failed'
    assert 'changed after it was reviewed' in status['phase']
    assert current(root)[:2] == ('Latest name', 1)


def test_interrupted_restore_cannot_apply_again_at_startup(root, tmp_path):
    directory, _ = queue(root, create(root), tmp_path / 'review')
    (directory / 'pending.json').rename(directory / 'applying.json')
    with closing(sqlite3.connect(root / service.DATABASE)) as live, live:
        live.execute("UPDATE students SET name='Current name' WHERE id=1")
    service.apply_pending_restore(root)
    assert service.read_json(directory / 'restore-status.json')['state'] == 'failed'
    assert not (directory / 'applying.json').exists()
    assert current(root)[:2] == ('Current name', 1)


def test_archive_made_before_schema_change_cannot_restore(root, tmp_path):
    archive = create(root)
    with closing(sqlite3.connect(root / service.DATABASE)) as live, live:
        live.execute('ALTER TABLE students ADD COLUMN local_only TEXT')
    scratch = tmp_path / 'review'
    scratch.mkdir()
    with pytest.raises(service.BackupError, match='schema'):
        service.inspect_archive(root, archive, scratch, progress)


def test_admin_website_routes_enforce_scope_and_review(root, monkeypatch):
    monkeypatch.setattr(routes, 'STORAGE_ROOT', root)
    monkeypatch.setattr(routes, 'DATA_DIR', root / 'database')
    monkeypatch.setenv('OMR_HOSTING', 'true')
    monkeypatch.setenv('OMR_ALLOWED_HOSTS', 'academic.example.test')
    monkeypatch.setenv('OMR_ALLOWED_ORIGINS', ORIGIN)
    monkeypatch.setenv('ACADEMIC_SUITE', '1')
    monkeypatch.setenv('ACADEMIC_DIRECT', '1')
    monkeypatch.setenv('ACADEMIC_DESKTOP', '0')
    app = FastAPI()
    app.include_router(routes.router)
    user = SimpleNamespace(id=1, role='staff', password_hash=hash_password(PASSWORD))
    app.dependency_overrides[get_current_user] = lambda: user
    path = '/api/backup-restore'
    origin = {'Origin': ORIGIN}
    client = TestClient(app)
    assert client.get(path + '/status').status_code == 403
    assert client.post(path + '/backup', headers=origin).status_code == 403
    user.role = 'admin'
    monkeypatch.setenv('ACADEMIC_DESKTOP', '1')
    assert client.get(path + '/status').status_code == 404
    monkeypatch.setenv('ACADEMIC_DESKTOP', '0')
    assert client.post(path + '/restore/upload', json={'bytes': 3}).status_code == 403
    created = create(root)
    data = created.read_bytes()
    download = client.get(path + '/download/' + created.name)
    assert download.content == data
    assert download.headers['cache-control'] == 'private, no-store'
    started = client.post(path + '/restore/upload', headers=origin, json={'bytes': len(data)})
    assert started.status_code == 201
    upload_id = started.json()['id']
    append = path + '/restore/upload/' + upload_id
    review = path + '/restore/' + upload_id + '/review'
    schedule = path + '/restore/' + upload_id + '/schedule'
    upload_headers = {**origin, 'Content-Type': 'application/octet-stream'}
    assert client.post(review, headers=origin).status_code == 409
    assert client.put(append + '?offset=3', headers=upload_headers, content=data).status_code == 409
    assert client.put(append + '?offset=0', headers=upload_headers, content=data).json()['received'] == len(data)
    assert client.post(review, headers=origin).status_code == 202
    for _ in range(100):
        state = client.get(path + '/status').json()['upload']
        if state['state'] != 'validating':
            break
        time.sleep(.03)
    assert state['state'] == 'review', state
    confirmation = {'confirmation': 'RESTORE ACADEMIC WEBSITE', 'password': PASSWORD}
    assert client.post(schedule, headers=origin, json={**confirmation, 'password': 'wrong'}).status_code == 403
    assert client.post(schedule, headers=origin, json=confirmation).status_code == 202
    assert current(root)[:2] == ('Saved name', 1)
    assert client.delete(path + '/restore/' + upload_id, headers=origin).status_code == 200
    assert not (service.store(root) / 'pending.json').exists()
