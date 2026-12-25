"""Administrator endpoints for private website backups and reviewed restores."""

import logging
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .. import backup_restore as service, factory_reset
from ..database import DATA_DIR, STORAGE_ROOT
from ..hosting_config import hosted, settings
from ..models import AppUser
from ..security import require_admin, verify_password


router = APIRouter(prefix='/api/backup-restore', tags=['backup and restore'])
LOCK = threading.RLock()
BACKUP = {'state': 'idle', 'phase': 'Ready', 'percent': 0}
UPLOADS = set()
RESTORE_ATTEMPTS = {}
UPLOAD_TTL = 24 * 60 * 60
log = logging.getLogger(__name__)


def enabled():
    return (
        hosted() and os.environ.get('ACADEMIC_SUITE') == '1'
        and os.environ.get('ACADEMIC_DIRECT') == '1' and os.environ.get('ACADEMIC_DESKTOP') != '1'
        and DATA_DIR.resolve() == (STORAGE_ROOT / 'database').resolve()
    )


def require_website_admin(user: AppUser = Depends(require_admin)):
    if not enabled():
        raise HTTPException(404, 'Backup & Restore is available on the hosted Academic website.')
    return user


def same_origin(request: Request):
    if request.headers.get('origin') not in settings()['origins']:
        raise HTTPException(403, 'Open Backup & Restore on the Academic website.')


def location():
    return service.store(STORAGE_ROOT.resolve())


def incoming_file(directory, upload_id):
    folder = directory / 'incoming'
    folder.mkdir(mode=0o700, exist_ok=True)
    return folder / (upload_id + '.zip')


def read_intake(directory):
    return service.read_json(directory / 'incoming.json')


def write_intake(directory, value):
    service.atomic_json(directory / 'incoming.json', value)


def own_intake(directory, user, upload_id):
    record = read_intake(directory)
    if not record or record['id'] != upload_id or record['owner'] != user.id:
        raise HTTPException(404, 'The upload was not found for this account.')
    return record


def remove_intake(directory, record):
    incoming_file(directory, record['id']).unlink(missing_ok=True)
    (directory / 'incoming.json').unlink(missing_ok=True)


def exposed(record):
    if record is None:
        return None
    return {key: value for key, value in record.items() if key not in {'owner', 'created'}}


@router.get('/status')
def status(user: AppUser = Depends(require_website_admin)):
    directory = location()
    with LOCK:
        record = read_intake(directory)
        archives = sorted(directory.glob('academic-v*.zip'), key=lambda path: path.stat().st_mtime, reverse=True)
        archive_list = [
            {'name': path.name, 'bytes': path.stat().st_size} for path in archives
            if service.ARCHIVE_NAME.fullmatch(path.name) and path.is_file() and not path.is_symlink()
        ]
        return {
            'backup': dict(BACKUP),
            'archives': archive_list,
            'upload': exposed(record) if record and record['owner'] == user.id else None,
            'restore': service.read_json(directory / 'restore-status.json'),
            'max_upload': service.MAX_ARCHIVE,
            'chunk_size': service.CHUNK,
        }


def run_backup(root):
    def progress(phase, percent):
        with LOCK:
            BACKUP.update(phase=phase, percent=percent)

    try:
        with factory_reset.maintenance():
            archive = service.create_backup(root, progress)
        with LOCK:
            BACKUP.update(state='completed', phase='Backup saved', percent=100, archive=archive)
    except (HTTPException, service.BackupError) as error:
        message = error.detail if isinstance(error, HTTPException) else str(error)
        with LOCK:
            BACKUP.update(state='failed', phase=message, percent=0)
    except Exception as error:
        log.error('Academic website backup failed (%s)', type(error).__name__)
        with LOCK:
            BACKUP.update(state='failed', phase='The server could not complete the backup.', percent=0)


@router.post('/backup', status_code=202, dependencies=[Depends(same_origin)])
def create(_: AppUser = Depends(require_website_admin)):
    with LOCK:
        if BACKUP['state'] == 'running':
            raise HTTPException(409, 'A backup is already running.')
        if (location() / 'pending.json').exists():
            raise HTTPException(409, 'A restore is queued for the next restart.')
        BACKUP.clear()
        BACKUP.update(state='running', phase='Preparing the backup', percent=0)
        threading.Thread(target=run_backup, args=(STORAGE_ROOT,), name='academic-website-backup', daemon=True).start()
    return {'accepted': True}


@router.get('/download/{name}')
def download(name: str, _: AppUser = Depends(require_website_admin)):
    if not service.ARCHIVE_NAME.fullmatch(name):
        raise HTTPException(404, 'Backup not found.')
    path = location() / name
    if path.is_symlink() or not path.is_file():
        raise HTTPException(404, 'Backup not found.')
    return FileResponse(path, filename=name, media_type='application/zip', headers={'Cache-Control': 'private, no-store'})


class UploadStart(BaseModel):
    bytes: int = Field(gt=0, le=service.MAX_ARCHIVE)


@router.post('/restore/upload', status_code=201, dependencies=[Depends(same_origin)])
def begin_upload(payload: UploadStart, user: AppUser = Depends(require_website_admin)):
    directory = location()
    with LOCK:
        if (directory / 'pending.json').exists():
            raise HTTPException(409, 'A restore is already queued for the next restart.')
        current = read_intake(directory)
        if current:
            expired = time.time() - current['created'] > UPLOAD_TTL
            if current['id'] in UPLOADS or (not expired and current['state'] not in ('failed', 'applied', 'validating')):
                raise HTTPException(409, 'An upload or reviewed restore is already open. Cancel it before starting another.')
            remove_intake(directory, current)
        if shutil.disk_usage(directory).free < payload.bytes + service.CHUNK * 4:
            raise HTTPException(507, 'The server does not have enough free space for this upload.')
        service.atomic_json(directory / 'restore-status.json', {'state': 'idle', 'phase': 'Ready', 'percent': 0})
        record = {
            'id': uuid4().hex, 'owner': user.id, 'created': time.time(), 'bytes': payload.bytes,
            'received': 0, 'state': 'uploading', 'phase': 'Uploading ZIP', 'percent': 0,
        }
        with incoming_file(directory, record['id']).open('xb'):
            pass
        write_intake(directory, record)
        return exposed(record)


@router.put('/restore/upload/{upload_id}', dependencies=[Depends(same_origin)])
async def append_upload(upload_id: str, offset: int, request: Request, user: AppUser = Depends(require_website_admin)):
    if request.headers.get('content-type') != 'application/octet-stream':
        raise HTTPException(415, 'Expected one binary ZIP chunk.')
    length = request.headers.get('content-length', '')
    if not length.isascii() or not length.isdecimal() or len(length) > 9 or not 0 < int(length) <= service.CHUNK:
        raise HTTPException(413, 'The ZIP chunk size is unsupported.')
    size = int(length)
    directory = location()
    with LOCK:
        record = own_intake(directory, user, upload_id)
        if record['state'] != 'uploading' or upload_id in UPLOADS or offset != record['received']:
            raise HTTPException(409, 'Upload position changed. Reload before resuming.')
        if offset + size > record['bytes']:
            raise HTTPException(413, 'This chunk exceeds the declared ZIP size.')
        UPLOADS.add(upload_id)
    path = incoming_file(directory, upload_id)
    finished = False
    try:
        with path.open('r+b') as target:
            target.seek(offset)
            target.truncate()
            received = 0
            async for data in request.stream():
                received += len(data)
                if received > size:
                    raise HTTPException(400, 'The uploaded chunk size did not match its declared size.')
                await run_in_threadpool(target.write, data)
            if received != size:
                raise HTTPException(400, 'The ZIP chunk did not arrive completely.')
        record['received'] = offset + size
        record['percent'] = int(100 * record['received'] / record['bytes'])
        with LOCK:
            write_intake(directory, record)
        finished = True
    finally:
        with LOCK:
            try:
                if not finished:
                    with path.open('r+b') as target:
                        target.truncate(offset)
            finally:
                UPLOADS.discard(upload_id)
    return exposed(record)


def run_validation(root, directory, record):
    upload_id = record['id']

    def progress(phase, percent):
        with LOCK:
            record.update(phase=phase, percent=percent)
            write_intake(directory, record)

    try:
        with tempfile.TemporaryDirectory(dir=directory) as scratch:
            summary = service.inspect_archive(root, incoming_file(directory, upload_id), Path(scratch), progress)
        with LOCK:
            record.update(state='review', phase='ZIP verified. Review before restoring.', percent=100, summary=summary)
            write_intake(directory, record)
    except Exception as error:
        if not isinstance(error, service.BackupError):
            log.error('Academic ZIP validation failed (%s)', type(error).__name__)
        message = str(error) if isinstance(error, service.BackupError) else 'The server could not verify this ZIP.'
        with LOCK:
            record.update(state='failed', phase=message, percent=0)
            write_intake(directory, record)
    finally:
        with LOCK:
            UPLOADS.discard(upload_id)


@router.post('/restore/{upload_id}/review', status_code=202, dependencies=[Depends(same_origin)])
def review(upload_id: str, user: AppUser = Depends(require_website_admin)):
    directory = location()
    with LOCK:
        record = own_intake(directory, user, upload_id)
        if record['state'] != 'uploading' or record['received'] != record['bytes'] or upload_id in UPLOADS:
            raise HTTPException(409, 'Finish the upload before validating the ZIP.')
        record.update(state='validating', phase='Validating uploaded ZIP', percent=0)
        write_intake(directory, record)
        UPLOADS.add(upload_id)
        threading.Thread(target=run_validation, args=(STORAGE_ROOT.resolve(), directory, record), name='academic-website-restore-review', daemon=True).start()
        return exposed(record)


class RestoreConfirmation(BaseModel):
    confirmation: str = Field(max_length=40)
    password: str = Field(min_length=1, max_length=128)


@router.post('/restore/{upload_id}/schedule', status_code=202, dependencies=[Depends(same_origin)])
def schedule(upload_id: str, value: RestoreConfirmation, user: AppUser = Depends(require_website_admin)):
    directory = location()
    with LOCK:
        record = own_intake(directory, user, upload_id)
        if record['state'] != 'review' or BACKUP['state'] == 'running' or (directory / 'pending.json').exists():
            raise HTTPException(409, 'Review a validated ZIP before scheduling the restore.')
        if value.confirmation != 'RESTORE ACADEMIC WEBSITE':
            raise HTTPException(400, 'Type RESTORE ACADEMIC WEBSITE exactly.')
        now = time.monotonic()
        attempts = [at for at in RESTORE_ATTEMPTS.get(user.id, []) if now - at < 300]
        if len(attempts) >= 5:
            raise HTTPException(429, 'Too many confirmation attempts. Wait five minutes before trying again.')
        RESTORE_ATTEMPTS[user.id] = [*attempts, now]
        if not verify_password(value.password, user.password_hash):
            raise HTTPException(403, 'The current administrator password was incorrect.')
        RESTORE_ATTEMPTS.pop(user.id, None)
        service.atomic_json(directory / 'pending.json', {'id': upload_id, 'manifest_digest': record['summary']['manifest_digest']})
        service.atomic_json(directory / 'restore-status.json', {
            'state': 'queued', 'phase': 'Verified restore queued for the next website restart', 'percent': 0,
        })
        record.update(state='queued', phase='Ready for restart', percent=100)
        write_intake(directory, record)
    return {'accepted': True}


@router.delete('/restore/{upload_id}', dependencies=[Depends(same_origin)])
def cancel(upload_id: str, user: AppUser = Depends(require_website_admin)):
    directory = location()
    with LOCK:
        record = own_intake(directory, user, upload_id)
        if upload_id in UPLOADS:
            raise HTTPException(409, 'Wait for the active upload or validation to finish.')
        pending = service.read_json(directory / 'pending.json')
        if pending and pending.get('id') == upload_id:
            (directory / 'pending.json').unlink()
            service.atomic_json(directory / 'restore-status.json', {'state': 'idle', 'phase': 'Restore cancelled', 'percent': 0})
        remove_intake(directory, record)
    return {'ok': True}
