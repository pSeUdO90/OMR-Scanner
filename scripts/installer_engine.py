"""Offline, transactional OMR installation. Run with the bundled Python runtime."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile
from datetime import datetime

# Windows Setup runs this script with -I, which omits sibling modules.
if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from github_updater import software_version

MANAGED = ("database", "uploads", "processed", "logs")
PATH_COLUMNS = {"app_settings": ("logo_path", "processed_images_dir"),
                "omr_layouts": ("sample_path",), "exams": ("sample_path",),
                "exam_sheets": ("stored_path", "overlay_path")}
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def safe_extract(archive, destination):
    destination = Path(destination).resolve()
    with zipfile.ZipFile(archive) as z:
        for member in z.infolist():
            name = member.filename.replace("\\", "/")
            target = (destination / name).resolve()
            if ":" in name or target == destination or not target.is_relative_to(destination):
                raise ValueError("Unsafe package member: " + name)
            if (member.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("Links are not allowed in packages")
        z.extractall(destination)


def database_info(database):
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("The selected database failed its integrity check")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"app_users", "exams", "students", "omr_layouts"}.issubset(tables):
            raise ValueError("This is not a recognised OMR database")
        return {name: db.execute('SELECT count(*) FROM "' + name + '"').fetchone()[0]
                for name in sorted(tables) if not name.startswith("sqlite_")}


def backup_database(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
        with closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Database backup failed validation")


def protected(relative):
    """Per-installation configuration is never replaced by release defaults."""
    parts = [p.casefold() for p in relative.parts]
    name = parts[-1]
    if parts == ["start omr lan.bat"]:
        # Installed manually only on the chosen host; carry that opt-in forward.
        return True
    # Third-party COPYRIGHT/LICENSE notices are release assets, not activation settings.
    if parts[0] in {"frontend", "runtime"} or relative.suffix.casefold() in {
            '.py', '.pyc', '.pyd', '.dll', '.exe', '.js', '.ts', '.tsx', '.css'}:
        return False
    return (name in {"omr data path.txt", "omr port.txt", "mac.md", "omr updates.json"} or name == ".env" or name.startswith(".env.")
            or any("licen" in p or "dongle" in p or "activation" in p for p in parts)
            or name in {"config.json", "settings.json", "omr config.txt"})


def config_files(program):
    # No need to scan development dependency trees to find installation settings.
    for folder, dirs, files in os.walk(program):
        dirs[:] = [n for n in dirs if n.casefold() not in {
            ".git", "node_modules", ".venv", "venv", "runtime", "__pycache__"}]
        for name in files:
            path = Path(folder) / name
            rel = path.relative_to(program)
            if protected(rel):
                yield path, rel


def rename_retry(source, destination):
    """Allow transient Windows scan/sharing locks to clear; never change permissions."""
    source, destination = Path(source), Path(destination)
    for attempt in range(40):
        try:
            if source.is_file():
                source.replace(destination)
            else:
                source.rename(destination)
            return
        except OSError as error:
            if getattr(error, 'winerror', None) not in {5, 32, 33} or attempt == 39:
                raise
            time.sleep(.5)


def running_processes(program, data=None):
    if os.name != "nt":
        return []
    code = ("$ErrorActionPreference='Stop'; @(Get-CimInstance Win32_Process | "
            "Where-Object { $_.Name -match '^(python(w)?|OMR)\\.exe$' } | "
            "Select-Object ProcessId,ExecutablePath,CommandLine) | ConvertTo-Json -Compress")
    done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", code],
                          capture_output=True, text=True, timeout=30,
                          creationflags=CREATE_NO_WINDOW)
    if done.returncode:
        raise RuntimeError("Cannot check whether OMR is running. Close OMR and try again. " + done.stderr)
    records = json.loads(done.stdout or '[]')
    if isinstance(records, dict):
        records = [records]
    active = []
    for record in records:
        pid = record['ProcessId']
        if pid in {os.getpid(), os.getppid()}:
            continue
        executable = record.get('ExecutablePath')
        if executable and Path(executable).resolve().is_relative_to(program):
            active.append(pid)
            continue
        args = [arg.strip('"') for arg in shlex.split(record.get('CommandLine') or '', posix=False)]
        roots = []
        for index, arg in enumerate(args):
            if arg == '--app-dir' and index + 1 < len(args):
                roots.append(Path(args[index + 1]).resolve().parent)
            if Path(arg).name.casefold() in {'run_omr.py', 'desktop_launcher.py'}:
                roots.append(Path(arg).resolve().parents[1])
        for root in roots:
            pointer = root / 'OMR Data Path.txt'
            if root == program:
                active.append(pid)
                break
            if data is not None and pointer.is_file():
                saved = pointer.read_text(encoding='utf-8-sig').strip().strip('"')
                saved_path = Path(saved)
                saved_path = (root / saved_path).resolve() if not saved_path.is_absolute() else saved_path.resolve()
                if saved_path == data:
                    active.append(pid)
                    break
    return sorted(set(active))


def verify_release(source):
    manifest = json.loads((source / "release.json").read_text(encoding="utf-8"))
    for rel, expected in manifest["files"].items():
        path = (source / rel).resolve()
        if not path.is_relative_to(source.resolve()) or not path.is_file() or sha(path) != expected:
            raise ValueError("Package verification failed: " + rel)
    return manifest


def rebase(database, old, new):
    old = old.replace("\\", "/").rstrip("/")
    if not old:
        raise ValueError("The saved data path is empty")
    with closing(sqlite3.connect(database)) as db, db:
        for table, columns in PATH_COLUMNS.items():
            existing = {r[1] for r in db.execute('PRAGMA table_info("' + table + '")')}
            for column in columns:
                if column not in existing:
                    continue
                for rowid, value in db.execute(f'SELECT rowid,"{column}" FROM "{table}"').fetchall():
                    normalized = (value or "").replace("\\", "/")
                    if normalized.casefold() == old.casefold() or normalized.casefold().startswith(old.casefold() + "/"):
                        suffix = normalized[len(old):].lstrip("/")
                        db.execute(f'UPDATE "{table}" SET "{column}"=? WHERE rowid=?',
                                   (str(new.joinpath(*suffix.split("/"))) if suffix else str(new), rowid))


def initialize(program, data, fresh):
    env = os.environ.copy()
    for key in ("OMR_DATA_DIR", "OMR_UPLOAD_DIR", "OMR_ADMIN_PASSWORD", "PYTHONPATH", "PYTHONHOME"):
        env.pop(key, None)
    env.update(OMR_STORAGE_ROOT=str(data), PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    # Fresh DB gets a random temporary password, always requiring a password change.
    script = "import sys;sys.path.insert(0,sys.argv[1]);import cv2,numpy,openpyxl,pypdfium2,uvicorn;from app.main import app\n"
    credential = data / "First login.txt"
    if fresh:
        script += ("import secrets,string;from app.database import SessionLocal;from app.models import AppUser;"
                   "from app.security import hash_password\n"
                   "password=''.join(secrets.choice(string.ascii_letters+string.digits) for _ in range(16))\n"
                   "with SessionLocal() as db:\n"
                   " user=db.query(AppUser).filter_by(username='admin').one();"
                   "user.password_hash=hash_password(password);user.must_change_password=True;db.commit()\n"
                   "from pathlib import Path\n"
                   "Path(sys.argv[2]).write_text('OMR first login\\nUsername: admin\\nTemporary password: '+password+"
                   "'\\nChange this password at first login. Delete this file after signing in.\\n',encoding='utf-8')\n")
    done = subprocess.run([str(program / "runtime/python.exe"), "-I", "-B", "-c", script,
                           str(program / "backend"), str(credential)], cwd=program,
                          env=env, capture_output=True, text=True, timeout=150,
                          creationflags=CREATE_NO_WINDOW)
    if done.returncode:
        raise RuntimeError("OMR startup validation failed:\n" + done.stderr[-6000:])
    # -I excludes env path injection, but accepts explicit app path in the script.


def install(source, program, data, mode, package, snapshot=None, confirm_new=False, progress=None, *, lan_host=False):
    report = progress or (lambda step: None)
    report(2)
    source, program, data = (Path(p).resolve() for p in (source, program, data))
    if program == data or program.is_relative_to(data) or data.is_relative_to(program):
        raise ValueError("The software and data folders must be separate, with neither inside the other")
    if program == Path(program.anchor) or data == Path(data.anchor):
        raise ValueError("Select a dedicated OMR folder, not the whole drive")
    if source == program or source.is_relative_to(program) or program.is_relative_to(source):
        raise ValueError("The package and installation folders must be separate")
    if package == "update" and mode != "keep":
        raise ValueError("The software-only updater cannot reset data")
    if lan_host and package != "full":
        raise ValueError("LAN hosting can be enabled only by the full installer")
    if mode == "new" and not confirm_new:
        raise ValueError("Creating a fresh database requires explicit confirmation")
    manifest = verify_release(source)
    starter = Path("scripts/lan-host/Start OMR LAN.bat")
    if lan_host and starter.as_posix() not in manifest["files"]:
        raise ValueError("This installer does not contain a verified LAN host starter")
    pointer = program / "OMR Data Path.txt"
    old_pointer = pointer.read_bytes() if pointer.exists() else None
    if package == "update":
        if not pointer.exists():
            raise ValueError("Select the installed OMR software folder (OMR Data Path.txt was not found)")
        saved = pointer.read_text(encoding="utf-8-sig").strip().strip('"')
        saved_path = Path(saved)
        saved_path = (program / saved_path).resolve() if not saved_path.is_absolute() else saved_path.resolve()
        if data != saved_path:
            raise ValueError("Updates must use the existing data path; use the full installer to change it")
    if program.exists() and any(program.iterdir()) and not (program / "backend/app/main.py").exists():
        raise ValueError("The software folder contains other files. Select an empty folder or the existing OMR program")
    installed_release = program / "release.json"
    if installed_release.exists():
        installed = json.loads(installed_release.read_text(encoding="utf-8"))
        if software_version(installed["version"]) > software_version(manifest["version"]):
            raise ValueError("This package is older than the installed version; downgrade was blocked")
    pids = running_processes(program, data)
    if pids:
        raise ValueError("OMR is running. Use Stop OMR or close its running console, then retry. Process IDs: " + str(pids))
    database = data / "database/omr.db"
    exists = database.is_file()
    before = database_info(database) if exists else None
    if data.exists() and any(data.iterdir()) and not exists:
        raise ValueError("The data folder is not empty and has no recognised OMR database. Choose an empty data folder")
    if package == "update" and not exists:
        raise ValueError("The existing database is missing. No empty replacement was created")
    if mode == "keep" and not exists and not snapshot:
        raise ValueError("No database or bundled data backup was found")
    protected_before = {str(rel): sha(path) for path, rel in config_files(program)} if program.exists() else {}
    program.parent.mkdir(parents=True, exist_ok=True)
    data.parent.mkdir(parents=True, exist_ok=True)
    total_bytes = sum(p.stat().st_size for p in source.rglob("*") if p.is_file())
    if shutil.disk_usage(program.parent).free < total_bytes * 2 + 100_000_000:
        raise ValueError("Not enough free disk space for the software and rollback copy")
    tag = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    staged = program.parent / (".omr-install-" + tag)
    previous = program.parent / (".omr-rollback-" + tag)
    archive = data / "backups" / ("fresh-" + tag)
    backup = data / "backups" / ("before-install-" + tag + ".db")
    marker = data / "data-location.json"
    marker_before = marker.read_bytes() if marker.exists() else None
    moved, created = [], []
    swapped = False
    old_program = False
    cloned = mode == "keep" and not exists
    try:
        report(3)
        shutil.copytree(source, staged)
        if program.exists():
            for old, rel in config_files(program):
                target = staged / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(old, target)
        lan_batch = staged / starter.name
        if lan_host and not lan_batch.exists():
            shutil.copy2(staged / starter, lan_batch)
        report(4)
        data.mkdir(parents=True, exist_ok=True)
        if exists:
            # A consistent SQLite snapshot, including WAL contents.
            backup_database(database, backup)
        if mode == "new":
            if exists:
                archive.mkdir(parents=True)
                reset_paths = [data / name for name in MANAGED]
                reset_paths += [p for p in data.iterdir() if p.is_file() and (
                    p.suffix.casefold() in {".db", ".sqlite", ".sqlite3"} or
                    p.name in {"First login.txt", "data-location.json"})]
                for path in reset_paths:
                    if path.exists():
                        target = archive / path.name
                        rename_retry(path, target)
                        moved.append((path, target))
            for name in MANAGED:
                (data / name).mkdir(exist_ok=True)
                created.append(data / name)
            sqlite3.connect(database).close()
        elif cloned:
            with zipfile.ZipFile(snapshot) as bundle:
                bad = bundle.testzip()
                if bad:
                    raise ValueError("The bundled data backup is damaged: " + bad)
                top_names = {p.filename.replace('\\', '/').split('/')[0] for p in bundle.infolist()}
                # Register rollback paths before extracting, including licence sidecars.
                for name in top_names:
                    path = (data / name).resolve()
                    if path != data and path.is_relative_to(data):
                        created.append(path)
            safe_extract(snapshot, data)
            database_info(database)
        else:
            for name in MANAGED:
                folder = data / name
                if not folder.exists():
                    folder.mkdir()
                    created.append(folder)
        if mode == "keep" and marker.exists():
            old_root = json.loads(marker.read_text(encoding="utf-8"))["data_root"]
            if str(data).casefold() != str(Path(old_root)).casefold():
                rebase(database, old_root, data)
        write_json(marker, {"data_root": str(data)})
        new_pointer = old_pointer if package == "update" else (str(data) + "\n").encode("utf-8")
        (staged / "OMR Data Path.txt").write_bytes(new_pointer)
        report(5)
        if program.exists():
            rename_retry(program, previous)
            old_program = True
        rename_retry(staged, program)
        swapped = True
        report(6)
        initialize(program, data, mode == "new")
        after = database_info(database)
        for rel, expected in protected_before.items():
            if rel.casefold() == "omr data path.txt" and package != "update":
                continue
            if sha(program / rel) != expected:
                raise ValueError("Configuration preservation failed: " + rel)
        result = {"ok": True, "version": manifest["version"], "package": package,
                  "mode": mode, "program": str(program), "data": str(data),
                  "before": before, "after": after,
                  "database_backup": str(backup) if exists else None,
                  "fresh_archive": str(archive) if moved else None,
                  "software_backup": None,
                  "lan_host": (program / starter.name).is_file(),
                  "protected_configuration": sorted(protected_before),
                  "first_login_file": str(data / "First login.txt") if mode == "new" else None}
        write_json(program / "last-install.json", result)
    except Exception:
        # Only paths created or explicitly archived by this transaction are touched.
        if swapped:
            rename_retry(program, staged)
        if old_program and previous.exists():
            rename_retry(previous, program)
        if mode == "new" or cloned:
            for path in reversed(created):
                if path.exists() and path.resolve().is_relative_to(data):
                    shutil.rmtree(path) if path.is_dir() else path.unlink()
            if mode == "new" and (data / "First login.txt").exists():
                (data / "First login.txt").unlink()
            for original, archived in reversed(moved):
                rename_retry(archived, original)
        elif exists and backup.exists():
            for suffix in ("-wal", "-shm", "-journal"):
                database.with_name(database.name + suffix).unlink(missing_ok=True)
            shutil.copy2(backup, database)
        if marker_before is not None:
            marker.write_bytes(marker_before)
        else:
            marker.unlink(missing_ok=True)
        raise
    else:
        # A verified installation is now committed. Do not retain a second
        # program folder, or try to roll back to one that was partly deleted.
        if old_program:
            for attempt in range(10):
                try:
                    shutil.rmtree(previous)
                    break
                except FileNotFoundError:
                    if not previous.exists():
                        break
                except OSError:
                    pass
                time.sleep(0.2)
            if previous.exists():
                result["software_cleanup_pending"] = str(previous)
                try:
                    write_json(program / "last-install.json", result)
                except OSError:
                    pass  # The caller still receives the cleanup location.
        return result
    finally:
        if staged.exists():
            shutil.rmtree(staged, ignore_errors=True)


def main():
    p = argparse.ArgumentParser()
    for name in ("source", "program", "data", "mode", "package", "result"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--snapshot")
    p.add_argument("--confirm-new", action="store_true")
    p.add_argument("--progress", action="store_true")
    p.add_argument("--lan-host", action="store_true")
    args = p.parse_args()
    try:
        progress = (lambda step: print(f"OMR_PROGRESS {step}", flush=True)) if args.progress else None
        result = install(args.source, args.program, args.data, args.mode, args.package,
                         args.snapshot, args.confirm_new, progress, lan_host=args.lan_host)
        write_json(args.result, result)
    except Exception as error:
        write_json(args.result, {"ok": False, "error": str(error)})
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
