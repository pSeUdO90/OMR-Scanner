"""Fail closed on missing data; migrate only a copied hosting dataset."""
import json,os,sqlite3,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
data=Path(os.environ.get('OMR_STORAGE_ROOT','/data')).resolve()
database=data/'database/omr.db'
if not database.exists():
    if os.environ.get('OMR_INITIALIZE_NEW','').lower()!='true':
        raise SystemExit('No database found. Restore the exported data folder; no replacement was created.')
    if len(os.environ.get('OMR_ADMIN_PASSWORD','').strip())<16:
        raise SystemExit('A new hosted database requires an admin password of at least 16 characters.')
    if data.exists() and any(data.iterdir()):raise SystemExit('New database creation requires an empty data folder.')
    database.parent.mkdir(parents=True);sqlite3.connect(database).close()
for name in ['uploads','processed','backups']:(data/name).mkdir(exist_ok=True)
marker=data/'data-location.json'
if os.environ.get('ACADEMIC_DIRECT') == '1' and os.environ.get('ACADEMIC_SUITE') == '1':
    # One direct-hosting process may own this data volume. Keep the lock over
    # exec so a second container cannot apply a restore while this one writes.
    import fcntl
    sys.path.insert(0, str(ROOT / 'backend'))
    from app.backup_restore import apply_pending_restore, store
    lock_fd = os.open(store(data) / 'writer.lock', os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit('Another Academic website process is using this data folder.') from None
    os.set_inheritable(lock_fd, True)
    apply_pending_restore(data)
if marker.exists():
    old=json.loads(marker.read_text(encoding='utf-8'))['data_root']
    if old!=str(data):
        backup=data/'backups'/('before-hosting-'+datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')+'.db')
        with sqlite3.connect(database) as original,sqlite3.connect(backup) as target:original.backup(target)
        sys.path.insert(0,str(ROOT/'scripts'))
        from configure_data import rebase,PATH_COLUMNS
        rebase(database,old,data)
        with sqlite3.connect(database) as db:
            missing=[]
            for table,columns in PATH_COLUMNS.items():
                for column in columns:
                    for value, in db.execute(f'SELECT "{column}" FROM "{table}"'):
                        if value and not Path(value).exists():missing.append(f'{table}.{column}')
            if missing:raise SystemExit('Missing migrated files: '+', '.join(sorted(set(missing)))+'. Restore a complete data export before starting.')
from importlib.util import spec_from_file_location,module_from_spec
spec=spec_from_file_location('data_config',ROOT/'scripts/configure_data.py');config=module_from_spec(spec);spec.loader.exec_module(config)
with sqlite3.connect(database) as db:
    for table,columns in config.PATH_COLUMNS.items():
        if not db.execute("select 1 from sqlite_master where type='table' and name=?",(table,)).fetchone():continue
        for column in columns:
            for value, in db.execute(f'SELECT "{column}" FROM "{table}"'):
                if value and (not Path(value).is_absolute() or not Path(value).exists()):raise SystemExit(f'Missing or invalid hosted file path in {table}.{column}; restore complete exported data.')
marker.write_text(json.dumps({'data_root':str(data)}),encoding='utf-8')
sys.path.insert(0,str(ROOT/'backend'))
os.execvp(sys.executable,[sys.executable,'-m','uvicorn','app.main:app','--app-dir',str(ROOT/'backend'),'--host','0.0.0.0','--port','8000','--workers','1','--proxy-headers','--forwarded-allow-ips=*','--no-access-log'])
