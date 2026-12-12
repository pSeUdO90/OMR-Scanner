from contextlib import closing
import importlib
import json
from pathlib import Path
import sqlite3

import pytest


@pytest.fixture
def upgrade(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    engine = importlib.import_module("installer_engine")
    program, data, source = (tmp_path / name for name in ("program", "data", "source"))
    for folder in (program, source):
        (folder / "backend" / "app").mkdir(parents=True)
    original = program / "backend" / "app" / "main.py"
    original.write_text("old = True\n")
    replacement = source / "backend" / "app" / "main.py"
    replacement.write_text("new = True\n")
    (program / "OMR Data Path.txt").write_text(str(data))
    (program / "MAC.md").write_text("# Test activation configuration\n")
    (source / "MAC.md").write_text("# Replaceable package default\n")
    (program / "release.json").write_text('{"version":"2026.12.11.3"}')
    (source / "release.json").write_text(json.dumps({
        "version": "2026.002", "files": {"backend/app/main.py": engine.sha(replacement)},
    }))
    database = data / "database" / "omr.db"
    database.parent.mkdir(parents=True)
    with closing(sqlite3.connect(database)) as conn, conn:
        for table in ("app_users", "exams", "students", "omr_layouts"):
            conn.execute(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY)")
        conn.execute("INSERT INTO students VALUES (1)")
    monkeypatch.setattr(engine, "running_processes", lambda *args: [])
    return engine, program, data, source, database, original


def test_verified_upgrade_removes_temporary_software_copy(upgrade, monkeypatch, tmp_path):
    engine, program, data, source, database, original = upgrade
    (program / "Start OMR LAN.bat").write_bytes(b"rem Host-only configuration\r\n")
    steps = []
    monkeypatch.setattr(engine, "initialize", lambda *args: None)
    result = engine.install(source, program, data, "keep", "update", progress=steps.append)
    assert steps == [2, 3, 4, 5, 6]
    assert result["version"] == "2026.002"
    assert original.read_text() == "new = True\n"
    assert (program / "MAC.md").read_text() == "# Test activation configuration\n"
    assert (program / "Start OMR LAN.bat").read_bytes() == b"rem Host-only configuration\r\n"
    assert result["software_backup"] is None
    assert not list(tmp_path.glob(".omr-*"))
    assert Path(result["database_backup"]).is_file()
    with closing(sqlite3.connect(database)) as conn:
        assert conn.execute("SELECT id FROM students").fetchall() == [(1,)]


@pytest.mark.parametrize("older", ["2026.12.11.3", "2026.001"])
def test_installer_rejects_downgrade_from_sequential_version(upgrade, older):
    engine, program, data, source, _, original = upgrade
    (program / "release.json").write_text('{"version":"2026.002"}')
    release = source / "release.json"
    manifest = json.loads(release.read_text())
    manifest["version"] = older
    release.write_text(json.dumps(manifest))

    with pytest.raises(ValueError, match="downgrade was blocked"):
        engine.install(source, program, data, "keep", "update")

    assert original.read_text() == "old = True\n"


def test_failed_upgrade_restores_previous_software_and_data(upgrade, monkeypatch, tmp_path):
    engine, program, data, source, database, original = upgrade

    def failed_start(*args):
        assert original.read_text() == "new = True\n"
        with closing(sqlite3.connect(database)) as conn, conn:
            conn.execute("INSERT INTO students VALUES (2)")
        raise RuntimeError("Simulated verification failure")

    monkeypatch.setattr(engine, "initialize", failed_start)
    with pytest.raises(RuntimeError, match="Simulated verification failure"):
        engine.install(source, program, data, "keep", "update")
    assert original.read_text() == "old = True\n"
    assert not list(tmp_path.glob(".omr-*"))
    with closing(sqlite3.connect(database)) as conn:
        assert conn.execute("SELECT id FROM students").fetchall() == [(1,)]


@pytest.mark.parametrize(("enable", "existing"), [(False, False), (True, False), (False, True), (True, True)])
def test_full_setup_only_enables_lan_on_request_and_preserves_existing_host(upgrade, monkeypatch, enable, existing):
    engine, program, data, source, _, _ = upgrade
    starter = source / "scripts" / "lan-host" / "Start OMR LAN.bat"
    starter.parent.mkdir(parents=True)
    starter.write_bytes(b"rem packaged LAN starter\r\n")
    release = source / "release.json"
    manifest = json.loads(release.read_text())
    manifest["files"][starter.relative_to(source).as_posix()] = engine.sha(starter)
    release.write_text(json.dumps(manifest))
    flag = program / starter.name
    if existing:
        flag.write_bytes(b"rem existing host starter\r\n")
    monkeypatch.setattr(engine, "initialize", lambda *args: None)

    report = engine.install(source, program, data, "keep", "full", lan_host=enable)

    assert report["lan_host"] == (enable or existing)
    if existing:
        assert flag.read_bytes() == b"rem existing host starter\r\n"
    elif enable:
        assert flag.read_bytes() == b"rem packaged LAN starter\r\n"
    else:
        assert not flag.exists()


@pytest.mark.parametrize(("package", "message"), [
    ("full", "does not contain a verified LAN host starter"),
    ("update", "only by the full installer"),
])
def test_install_rejects_lan_request_without_supported_package(upgrade, package, message):
    engine, program, data, source, _, original = upgrade

    with pytest.raises(ValueError, match=message):
        engine.install(source, program, data, "keep", package, lan_host=True)

    assert original.read_text() == "old = True\n"
    assert not (program / "Start OMR LAN.bat").exists()
