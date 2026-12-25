"""Portable Academic Studio backups. A queued restore runs before the web writer starts."""

import json
import re
import shutil
import sqlite3
import stat
import tempfile
import time
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from io import BufferedReader
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile


CHUNK = 8 * 1024**2
MAX_ARCHIVE = 8 * 1024**3
MAX_EXPANDED = 12 * 1024**3
MAX_MEMBER = 1024**3
MAX_MEMBERS = 50_000
DATABASE = 'database/omr.db'
MANIFEST = 'manifest.json'
MANIFEST_LIMIT = 8 * 1024**2
MAX_ZIP_READ = 16 * 1024**2
FORMAT = 1
MEDIA_TYPES = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.pdf', '.svg', '.tif', '.tiff', '.bmp'}
ARCHIVE_NAME = re.compile(r'academic-v[0-9.]+-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}[.]zip')
MEDIA_NAME = re.compile(r'media/[0-9]{6}[.][a-z0-9]{2,5}')
COUNTS = ('students', 'exams', 'exam_sheets', 'app_users')
MEDIA_COLUMNS = {
    'app_settings': ('logo_path',),
    'omr_layouts': ('sample_path',),
    'exams': ('sample_path',),
    'exam_sheets': ('stored_path', 'overlay_path'),
    'analytics_report_jobs': ('pdf_path',),
}


class BackupError(ValueError):
    """An actionable message that can be returned without disclosing server paths."""


def release():
    path = Path(__file__).resolve().parents[2] / 'release.json'
    value = json.loads(path.read_text(encoding='utf-8-sig'))['version']
    if not re.fullmatch(r'[0-9.]{1,25}', value):
        raise BackupError('The installed release version is invalid.')
    return value


def store(root):
    path = root / 'backups' / 'website'
    if path.resolve() != path.absolute():
        raise BackupError('The backup folder must be on local storage.')
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def atomic_json(path, data):
    temporary = path.with_name('.' + uuid4().hex + '.tmp')
    try:
        with temporary.open('x', encoding='utf-8') as stream:
            json.dump(data, stream, separators=(',', ':'))
        for attempt in range(5):
            try:
                temporary.replace(path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                # Windows scanners can briefly hold the old file open.
                time.sleep(0.025 * (attempt + 1))
    finally:
        temporary.unlink(missing_ok=True)


def read_json(path):
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding='utf-8'))


def readonly(path):
    db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=10)
    db.execute('PRAGMA query_only=ON')
    db.execute('PRAGMA trusted_schema=OFF')
    return db


def schema(db):
    return db.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_schema"
        " WHERE name NOT GLOB 'sqlite_*' ORDER BY type, name"
    ).fetchall()


def check_db(db):
    if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise BackupError('The database did not pass its integrity check.')
    if db.execute('PRAGMA foreign_key_check').fetchone():
        raise BackupError('The database contains invalid record relationships.')
    return {name: db.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] for name in COUNTS}


def media_rows(db):
    tables = {item[0] for item in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
    for table, columns in MEDIA_COLUMNS.items():
        if table not in tables:
            continue
        for column in columns:
            for rowid, value in db.execute(f'SELECT rowid, "{column}" FROM "{table}"').fetchall():
                if value:
                    yield table, column, rowid, value


def change_path(db, table, column, rowid, value):
    db.execute(f'UPDATE "{table}" SET "{column}"=? WHERE rowid=?', (value, rowid))


def collect_media(db, root):
    paths = {}
    new_values = {}
    for table, column, rowid, value in media_rows(db):
        source = Path(value)
        path = source.resolve()
        allowed = (source.is_absolute() and not source.is_symlink() and path.suffix.lower() in MEDIA_TYPES
                   and any(path.is_relative_to(root / folder) for folder in ('uploads', 'processed', 'imported_files')))
        if table == 'analytics_report_jobs' and (not allowed or not path.is_file() or path.suffix.lower() != '.pdf'):
            # Old generated PDFs can be missing or use paths from the former server.
            # Deleting these cache entries lets the report regenerate on demand.
            db.execute('DELETE FROM analytics_report_jobs WHERE rowid=?', (rowid,))
            continue
        if not allowed:
            raise BackupError('A record references a file outside the permitted website media folders.')
        if not path.is_file():
            raise BackupError('A referenced media file is missing. The backup was not saved.')
        if path not in new_values:
            name = f'media/{len(paths) + 1:06}{path.suffix.lower()}'
            paths[name] = path
            new_values[path] = name
        change_path(db, table, column, rowid, new_values[path])
    db.execute("UPDATE app_settings SET processed_images_dir=''")
    db.execute('DELETE FROM user_sessions')
    return paths


def member_allowed(name):
    return name == DATABASE or bool(MEDIA_NAME.fullmatch(name) and Path(name).suffix in MEDIA_TYPES)


def copy_content(source, target, limit, update):
    digest = sha256()
    size = 0
    for block in iter(lambda: source.read(CHUNK), b''):
        size += len(block)
        if size > limit:
            raise BackupError('An archive file exceeded its declared or permitted size.')
        target.write(block)
        digest.update(block)
        update(len(block))
    return {'bytes': size, 'sha256': digest.hexdigest()}


def progress_counter(total, progress, phase, start, end):
    completed = 0

    previous = start

    def advance(amount):
        nonlocal completed, previous
        completed += amount
        percent = start + int((end - start) * min(1, completed / max(1, total)))
        if percent != previous:
            progress(phase, percent)
            previous = percent

    return advance


def create_backup(root, progress):
    root = root.resolve()
    location = store(root)
    created = datetime.now(timezone.utc)
    version = release()
    name = f'academic-v{version}-{created:%Y%m%dT%H%M%SZ}-{uuid4().hex[:8]}.zip'
    result = location / name
    temporary = result.with_suffix('.partial')
    progress('Copying the database', 5)
    with tempfile.TemporaryDirectory(dir=location) as scratch:
        snapshot = Path(scratch) / 'database.db'
        with closing(readonly(root / DATABASE)) as original, closing(sqlite3.connect(snapshot)) as db:
            original.backup(db)
            db.execute('PRAGMA trusted_schema=OFF')
            media = collect_media(db, root)
            counts = check_db(db)
            db.commit()
            # Remove freed session records from the physical SQLite pages too.
            db.execute('VACUUM')
        files = {DATABASE: snapshot, **media}
        total = sum(path.stat().st_size for path in files.values())
        if total > MAX_EXPANDED or len(files) + 1 > MAX_MEMBERS:
            raise BackupError('The dataset exceeds the backup size or file-count limit.')
        if shutil.disk_usage(location).free < min(total, MAX_ARCHIVE) + CHUNK * 4:
            raise BackupError('The server does not have enough free space for this backup.')
        update = progress_counter(total, progress, 'Writing database and media to ZIP', 10, 85)
        manifest = {'format': FORMAT, 'version': version, 'created_at': created.isoformat(), 'counts': counts, 'files': {}}
        try:
            with ZipFile(temporary, 'x', compression=ZIP_STORED) as archive:
                for member, path in files.items():
                    before = path.stat()
                    with path.open('rb') as data, archive.open(member, 'w', force_zip64=True) as entry:
                        info = copy_content(data, entry, MAX_MEMBER, update)
                    after = path.stat()
                    if (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size) or info['bytes'] != before.st_size:
                        raise BackupError('A media file changed during backup. Please try again.')
                    manifest['files'][member] = info
                archive.writestr(MANIFEST, json.dumps(manifest, separators=(',', ':')))
            progress('Verifying the ZIP', 86)
            if temporary.stat().st_size > MAX_ARCHIVE:
                raise BackupError('The ZIP exceeds the supported backup upload size.')
            with ZipFile(temporary) as archive:
                verify_members(archive, manifest, progress, start=86, end=99)
            temporary.replace(result)
        finally:
            temporary.unlink(missing_ok=True)
    return {'name': name, 'bytes': result.stat().st_size, 'created_at': created.isoformat(), 'version': version}


class Discard:
    def write(self, data):
        return len(data)


class BoundedZipReader(BufferedReader):
    """Bound the central-directory read before ZipFile parses its entries."""

    def read(self, size=-1):
        if size < 0:
            start = self.tell()
            size = self.seek(0, 2) - start
            self.seek(start)
        if size > MAX_ZIP_READ:
            raise BackupError('The ZIP directory exceeds the supported size.')
        return super().read(size)


@contextmanager
def open_zip(path):
    with BoundedZipReader(path.open('rb', buffering=0)) as reader, ZipFile(reader) as archive:
        yield archive


def checked_manifest(archive):
    entries = archive.infolist()
    if len(entries) > MAX_MEMBERS:
        raise BackupError('The ZIP contains too many entries.')
    members = {}
    for entry in entries:
        name = entry.filename
        mode = stat.S_IFMT(entry.external_attr >> 16)
        if (name in members or not (name == MANIFEST or member_allowed(name))
                or entry.orig_filename != name or mode not in (0, stat.S_IFREG)
                or entry.flag_bits & 1 or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                or entry.file_size > (MANIFEST_LIMIT if name == MANIFEST else MAX_MEMBER)):
            raise BackupError('The ZIP has an unsupported or unsafe file entry.')
        members[name] = entry
    if sum(entry.file_size for entry in entries) > MAX_EXPANDED:
        raise BackupError('The expanded ZIP exceeds the restore size limit.')
    if MANIFEST not in members or DATABASE not in members:
        raise BackupError('Choose a ZIP created by Academic Studio Backup & Restore.')
    try:
        manifest = json.loads(archive.read(MANIFEST))
        files = manifest['files']
        version = manifest['version']
        created = datetime.fromisoformat(manifest['created_at'])
        if (manifest['format'] != FORMAT or not re.fullmatch(r'[0-9.]{1,25}', version)
                or created.utcoffset() is None or set(files) != set(members) - {MANIFEST}):
            raise ValueError
        for name, info in files.items():
            if (set(info) != {'bytes', 'sha256'} or type(info['bytes']) is not int
                    or info['bytes'] != members[name].file_size or not re.fullmatch(r'[0-9a-f]{64}', info['sha256'])):
                raise ValueError
    except (AttributeError, ValueError, KeyError, TypeError):
        raise BackupError('The backup manifest is invalid or uses an unsupported format.') from None
    return manifest


def verify_members(archive, manifest, progress, destination=None, keep_media=False, *, start=5, end=92):
    files = manifest['files']
    total = sum(info['bytes'] for info in files.values())
    update = progress_counter(total, progress, 'Checking archive file hashes', start, end)
    for name, expected in files.items():
        with archive.open(name) as stream:
            if destination is not None and (name == DATABASE or keep_media):
                path = destination / name
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with path.open('xb') as target:
                    record = copy_content(stream, target, expected['bytes'], update)
            else:
                record = copy_content(stream, Discard(), expected['bytes'], update)
        if record != expected:
            raise BackupError('A file hash does not match the backup manifest.')


def inspect_archive(root, path, destination, progress, keep_media=False):
    try:
        if path.stat().st_size > MAX_ARCHIVE:
            raise BackupError('The ZIP exceeds the restore upload limit.')
        with open_zip(path) as archive:
            manifest = checked_manifest(archive)
            if manifest['version'] != release():
                raise BackupError('The ZIP was made with a different release. Restore it with that release first.')
            required = sum(item['bytes'] for item in manifest['files'].values()) if keep_media else manifest['files'][DATABASE]['bytes']
            if shutil.disk_usage(destination).free < required + CHUNK * 4:
                raise BackupError('The server does not have enough free space to validate this restore.')
            verify_members(archive, manifest, progress, destination, keep_media)
        progress('Checking the database and media references', 94)
        with closing(readonly(destination / DATABASE)) as backup, closing(readonly(root / DATABASE)) as live:
            if schema(backup) != schema(live):
                raise BackupError('This backup database schema does not match the installed website.')
            counts = check_db(backup)
            if backup.execute('SELECT 1 FROM user_sessions LIMIT 1').fetchone():
                raise BackupError('The archive contains active sign-in sessions.')
            media = {value for _, _, _, value in media_rows(backup)}
            if media != set(manifest['files']) - {DATABASE}:
                raise BackupError('The backup database and archive media references do not match.')
            if not backup.execute("SELECT 1 FROM app_users WHERE is_active=1 AND role='admin'").fetchone():
                raise BackupError('The backup must contain an active administrator.')
            candidate_hashes = backup.execute('SELECT password_hash FROM app_users WHERE is_active=1').fetchall()
            # Run the same hosted boot guard before any database replacement.
            from .security import verify_password
            for (password_hash,) in candidate_hashes:
                if (not isinstance(password_hash, str) or not re.fullmatch(r'pbkdf2[$][a-f0-9]{32}[$][a-f0-9]{64}', password_hash)
                        or verify_password('admin', password_hash) or verify_password('password', password_hash)):
                    raise BackupError('The archive contains an active account with an invalid or default password.')
        manifest_digest = sha256(json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        return {
            'counts': counts, 'version': manifest['version'], 'created_at': manifest['created_at'],
            'media': len(media), 'manifest_digest': manifest_digest,
        }
    except (BadZipFile, EOFError, UnicodeError, sqlite3.DatabaseError, RuntimeError, OSError):
        raise BackupError('The archive could not be read or its database is invalid.') from None


def apply_pending_restore(root):
    """Called with the application stopped, before hosted startup opens SQLite."""
    location = store(root)
    pending_file = location / 'pending.json'
    active_file = location / 'applying.json'
    status = location / 'restore-status.json'
    if active_file.is_file():
        # An interrupted update may have already finished SQLite's atomic
        # backup transaction. Require review instead of replaying it at boot.
        state = read_json(status) or {}
        interrupted = read_json(active_file)
        intake_path = location / 'incoming.json'
        intake = read_json(intake_path)
        if state.get('state') != 'completed':
            state.update(state='failed', phase='The previous restore was interrupted. Check the current records and rollback ZIP before trying again.', percent=0)
            atomic_json(status, state)
        if intake and intake['id'] == interrupted['id']:
            intake.update(state='applied' if state['state'] == 'completed' else 'failed', phase=state['phase'])
            atomic_json(intake_path, intake)
        active_file.unlink()
        return
    pending = read_json(pending_file)
    if not pending:
        return
    restore_id = pending.get('id', '')
    if not re.fullmatch(r'[a-f0-9]{32}', restore_id):
        raise BackupError('The queued restore identifier is invalid.')
    archive = location / 'incoming' / (restore_id + '.zip')
    pending_file.rename(active_file)
    rollback = None

    def progress(phase, percent):
        atomic_json(status, {'state': 'applying', 'phase': phase, 'percent': percent, 'rollback': rollback and rollback['name']})

    committed = False
    try:
        with tempfile.TemporaryDirectory(dir=location) as scratch:
            staged = Path(scratch)
            summary = inspect_archive(root, archive, staged, lambda phase, percent: progress(phase, percent // 3), keep_media=True)
            if summary['manifest_digest'] != pending.get('manifest_digest'):
                raise BackupError('The ZIP changed after it was reviewed. Upload and review it again.')
            rollback = create_backup(root, lambda phase, percent: progress('Pre-restore backup · ' + phase, 35 + percent // 2))
            progress('Activating restored records and media', 91)
            assets = root / 'uploads' / 'website-restored' / (restore_id + '-' + uuid4().hex[:8])
            if assets.resolve() != assets.absolute():
                raise BackupError('The restored media folder must be on local storage.')
            assets.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if assets.exists():
                raise BackupError('The restored media location already exists.')
            if (staged / 'media').exists():
                assets.mkdir(mode=0o700)
                (staged / 'media').rename(assets / 'media')
            with closing(sqlite3.connect(staged / DATABASE)) as source:
                source.execute('PRAGMA trusted_schema=OFF')
                with source:
                    for table, column, rowid, value in media_rows(source):
                        change_path(source, table, column, rowid, str(assets / value))
                    source.execute('UPDATE app_settings SET processed_images_dir=?', (str(root / 'processed'),))
                check_db(source)
                with closing(sqlite3.connect(root / DATABASE)) as target:
                    source.backup(target)
                committed = True
        atomic_json(status, {'state': 'completed', 'phase': 'Restore complete', 'percent': 100, 'rollback': rollback['name']})
        # Success is already durable in SQLite. An archive cleanup issue must
        # never turn a completed restore into a failed application startup.
        try:
            archive.unlink(missing_ok=True)
        except OSError:
            pass
    except (BackupError, OSError, sqlite3.Error) as error:
        if committed:
            raise
        phase = str(error) if isinstance(error, BackupError) else 'The server could not apply the restore.'
        atomic_json(status, {'state': 'failed', 'phase': phase, 'percent': 0, 'rollback': rollback and rollback['name']})
    finally:
        intake_path = location / 'incoming.json'
        intake = read_json(intake_path)
        if intake and intake.get('id') == restore_id:
            final = read_json(status)
            if final and final['state'] in ('completed', 'failed'):
                intake.update(state='applied' if final['state'] == 'completed' else 'failed', phase=final['phase'])
                atomic_json(intake_path, intake)
        active_file.unlink(missing_ok=True)
