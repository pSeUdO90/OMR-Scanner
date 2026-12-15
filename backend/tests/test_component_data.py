from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
CHANNEL = "test-org/updates#main"
STUDIO_FIXTURE = Path(__file__).parent / "fixtures" / "grid_position" / "keep-top.json"
_spec = importlib.util.spec_from_file_location("component_data", ROOT / "scripts" / "component_data.py")
updater = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(updater)


def _create_database(data):
    db = data / "database" / "omr.db"
    db.parent.mkdir(parents=True)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.executescript("""
            CREATE TABLE students (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            INSERT INTO students VALUES (1, 'Existing student');
            CREATE TABLE app_users (id INTEGER PRIMARY KEY, username TEXT NOT NULL);
            INSERT INTO app_users VALUES (1, 'Existing user');
            CREATE TABLE omr_layouts (
                id INTEGER PRIMARY KEY,
                slug TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL CHECK (name NOT LIKE 'Reject%'),
                description TEXT NOT NULL,
                total_questions INTEGER NOT NULL,
                options TEXT NOT NULL,
                config_json TEXT NOT NULL,
                is_builtin INTEGER NOT NULL,
                sample_path TEXT NOT NULL,
                field_map_json TEXT NOT NULL,
                is_finalized INTEGER NOT NULL
            );
            INSERT INTO omr_layouts VALUES
                (1, 'local-layout', 'Local layout', 'No changes', 10, 'ABCD', '{"local":1}', 0, 'local.jpg', '{}', 1);
            CREATE TABLE exams (id INTEGER PRIMARY KEY, layout_id INTEGER NOT NULL REFERENCES omr_layouts(id));
            INSERT INTO exams VALUES (1, 1);
        """)
    return db


def _rows(db, statement):
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        return conn.execute(statement).fetchall()


def _db_update(version="1.2", operations=None):
    if operations is None:
        operations = [
            {"type": "add_column", "table": "students", "column": "feed_note", "affinity": "TEXT"},
            {"type": "create_index", "table": "students", "name": "ix_students_feed", "columns": ["feed_note", "name"]},
        ]
    return {"version": version, "payload": {"schema": 1, "operations": operations}}


def _studio(title=None):
    studio = json.loads(STUDIO_FIXTURE.read_text(encoding="utf-8"))
    if title is not None:
        studio["config"]["title"] = title
    return studio


def _layouts_update(version="2.1", layouts=None):
    if layouts is None:
        layouts = [{"id": "test-sheet", "studio": _studio()}]
    return {"version": version, "payload": {"schema": 1, "layouts": layouts}}


def _apply(data, **components):
    return updater.apply_components(ROOT, data, CHANNEL, components)


def test_select_components_independently_without_replacing_live_data(tmp_path):
    from app.omr.processor import parse_layout

    db = _create_database(tmp_path)
    before_bytes = db.read_bytes()
    existing_layouts = _rows(db, "SELECT * FROM omr_layouts")
    assert updater.installed_components(db, CHANNEL) == {}
    assert db.read_bytes() == before_bytes
    assert not (tmp_path / "backups").exists()

    layout_result = _apply(tmp_path, layouts=_layouts_update())
    assert layout_result["versions"] == {"layouts": "2.1"}
    assert layout_result["backup"].parent == tmp_path / "backups"
    assert _rows(layout_result["backup"], "SELECT * FROM omr_layouts") == existing_layouts
    assert _rows(db, "SELECT * FROM students") == [(1, "Existing student")]
    assert _rows(db, "SELECT * FROM omr_layouts WHERE id = 1") == existing_layouts
    assert _rows(db, "SELECT * FROM exams") == [(1, 1)]
    [(slug, name, config, builtin, finalized, sample)] = _rows(db, """
        SELECT slug, name, config_json, is_builtin, is_finalized, sample_path FROM omr_layouts WHERE id <> 1
    """)
    assert name == "Movable grid keep-top (v2.1)"
    assert (builtin, finalized, sample) == (0, 1, "")
    config = json.loads(config)
    assert config["studio"] and config["slug"] == slug
    assert config["studio_geometry"] == _studio()["geometry"]
    assert config["studio_config"]["title"] == "Movable grid keep-top"
    assert len(parse_layout(json.dumps(config))["questions"]) == 10

    database_result = _apply(tmp_path, database=_db_update())
    assert database_result["versions"] == {"database": "1.2", "layouts": "2.1"}
    assert _rows(database_result["backup"], "SELECT * FROM students") == [(1, "Existing student")]
    assert _rows(db, "SELECT * FROM students") == [(1, "Existing student", None)]
    assert _rows(db, "PRAGMA index_info(ix_students_feed)") == [(0, 2, "feed_note"), (1, 1, "name")]
    assert _rows(db, "SELECT * FROM app_users") == [(1, "Existing user")]
    assert _rows(db, "SELECT layout_id FROM exams") == [(1,)]
    assert _rows(db, "SELECT count(*) FROM omr_layouts") == [(2,)]


def test_receipts_persist_are_scoped_and_block_downgrades(tmp_path):
    db = _create_database(tmp_path)
    first = _apply(tmp_path, database=_db_update(), layouts=_layouts_update())
    assert updater.installed_components(db, "TEST-ORG/UPDATES#main") == first["versions"]
    assert updater.installed_components(db, "test-org/updates#Main") == {}
    assert updater.installed_components(db, "another/updates#main") == {}
    assert _apply(tmp_path, database=_db_update("01.02.0"), layouts=_layouts_update("2.1.0")) == {
        "versions": first["versions"], "backup": None,
    }
    with pytest.raises(updater.ComponentDataError, match="downgrade"):
        _apply(tmp_path, database=_db_update("1.1"), layouts=_layouts_update("2.2"))
    assert _rows(db, "SELECT count(*) FROM omr_layouts") == [(2,)]
    assert len(list((tmp_path / "backups").iterdir())) == 1
    later = _apply(tmp_path, database=_db_update("1.10"), layouts=_layouts_update("2.2"))
    assert later["versions"] == {"database": "1.10", "layouts": "2.2"}
    assert _rows(db, "SELECT name FROM omr_layouts WHERE id <> 1 ORDER BY id") == [
        ("Movable grid keep-top (v2.1)",), ("Movable grid keep-top (v2.2)",),
    ]
    channel_result = updater.apply_components(ROOT, tmp_path, "test-org/updates#Main", {"database": _db_update()})
    assert channel_result["versions"] == {"database": "1.2"}
    assert updater.installed_components(db, CHANNEL) == later["versions"]


def test_slug_is_deterministic_and_name_or_slug_collision_preserves_local_layout(tmp_path):
    clean = tmp_path / "clean"
    clean_db = _create_database(clean)
    _apply(clean, layouts=_layouts_update())
    [(slug, name)] = _rows(clean_db, "SELECT slug, name FROM omr_layouts WHERE id <> 1")
    alternate = tmp_path / "alternate"
    alternate_db = _create_database(alternate)
    with closing(sqlite3.connect(alternate_db)) as conn, conn:
        conn.execute("UPDATE omr_layouts SET slug = ?, name = ? WHERE id = 1", (slug.upper(), name.upper()))
    before = _rows(alternate_db, "SELECT * FROM omr_layouts")
    _apply(alternate, layouts=_layouts_update())
    assert _rows(alternate_db, "SELECT slug, name FROM omr_layouts WHERE id <> 1") == [(slug + "-2", name + " (2)")]
    assert _rows(alternate_db, "SELECT * FROM omr_layouts WHERE id = 1") == before
    assert _rows(alternate_db, "SELECT layout_id FROM exams") == [(1,)]


def test_combined_update_rolls_back_ddl_layout_rows_and_versions(tmp_path):
    db = _create_database(tmp_path)
    before = db.read_bytes()
    layouts = [
        {"id": "first", "studio": _studio()},
        {"id": "second", "studio": _studio("Reject this layout at SQLite insertion")},
    ]
    with pytest.raises(updater.ComponentDataError, match="CHECK constraint failed"):
        _apply(tmp_path, database=_db_update(), layouts=_layouts_update(layouts=layouts))
    assert _rows(db, "SELECT * FROM students") == [(1, "Existing student")]
    assert _rows(db, "PRAGMA index_info(ix_students_feed)") == []
    assert _rows(db, "SELECT name FROM omr_layouts") == [("Local layout",)]
    assert updater.installed_components(db, CHANNEL) == {}
    assert db.read_bytes() == before


def test_backup_includes_wal_under_writer_reservation(tmp_path, monkeypatch):
    db = _create_database(tmp_path)
    backup = updater._backup

    def check_reservation(source, destination):
        with closing(sqlite3.connect(db, timeout=0.01)) as contender:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                contender.execute("BEGIN IMMEDIATE")
        return backup(source, destination)

    monkeypatch.setattr(updater, "_backup", check_reservation)
    with closing(sqlite3.connect(db)) as writer:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        writer.execute("INSERT INTO students VALUES (2, 'Committed in WAL only')")
        writer.commit()
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as raw:
            assert raw.execute("SELECT id FROM students").fetchall() == [(1,)]
        result = _apply(tmp_path, database=_db_update())

    saved = result["backup"]
    assert _rows(saved, "SELECT * FROM students") == [(1, "Existing student"), (2, "Committed in WAL only")]
    assert _rows(saved, "PRAGMA journal_mode") == [("delete",)]
    assert _rows(saved, "PRAGMA integrity_check") == [("ok",)]
    assert updater.installed_components(saved, CHANNEL) == {}
    assert updater.installed_components(db, CHANNEL) == {"database": "1.2"}


def test_failed_backup_prevents_all_database_changes(tmp_path, monkeypatch):
    db = _create_database(tmp_path)
    before = db.read_bytes()

    def failed_backup(*args):
        raise OSError("Backup destination is unavailable")

    monkeypatch.setattr(updater, "_backup", failed_backup)
    with pytest.raises(OSError, match="unavailable"):
        _apply(tmp_path, database=_db_update(), layouts=_layouts_update())
    assert db.read_bytes() == before
    assert updater.installed_components(db, CHANNEL) == {}


def test_layout_trigger_cannot_change_existing_records(tmp_path):
    db = _create_database(tmp_path)
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("""
            CREATE TRIGGER change_existing_student AFTER INSERT ON omr_layouts
            BEGIN UPDATE students SET name = 'Changed by trigger' WHERE id = 1; END
        """)
    with pytest.raises(updater.ComponentDataError, match="not authorized"):
        _apply(tmp_path, database=_db_update(), layouts=_layouts_update())
    assert _rows(db, "SELECT * FROM students") == [(1, "Existing student")]
    assert _rows(db, "SELECT name FROM omr_layouts") == [("Local layout",)]
    assert updater.installed_components(db, CHANNEL) == {}


def test_quotes_sql_keywords_and_rejects_conflicting_schema(tmp_path):
    db = _create_database(tmp_path)
    add_column = {"type": "add_column", "table": "students", "column": "select", "affinity": "TEXT"}
    add_index = {"type": "create_index", "table": "students", "name": "order", "columns": ["select"]}
    _apply(tmp_path, database=_db_update(operations=[add_column, add_index]))
    assert _rows(db, 'SELECT "select" FROM students') == [(None,)]
    assert _rows(db, 'PRAGMA index_info("order")') == [(0, 2, "select")]
    for operation in (dict(add_column, affinity="BLOB"), dict(add_index, columns=["name"])):
        with pytest.raises(updater.ComponentDataError, match="conflicts"):
            _apply(tmp_path, database=_db_update("1.3", [operation]))
    assert updater.installed_components(db, CHANNEL) == {"database": "1.2"}


@pytest.mark.parametrize("operation", [
    {"type": "drop_table", "table": "students"},
    {"type": "add_column", "table": "_OMR_COMPONENT_VERSIONS", "column": "other", "affinity": "TEXT"},
    {"type": "add_column", "table": "sqlite_schema", "column": "other", "affinity": "TEXT"},
    {"type": "add_column", "table": "students, other", "column": "other", "affinity": "TEXT"},
    {"type": "add_column", "table": "students", "column": "other", "affinity": "TEXT NOT NULL"},
    {"type": "add_column", "table": "students", "column": "other", "affinity": "TEXT", "default": "value"},
    {"type": "create_index", "table": "students", "name": "missing", "columns": ["not_a_column"]},
    {"type": "create_index", "table": "students", "name": "duplicate", "columns": ["name", "NAME"]},
])
def test_rejects_unsafe_or_invalid_database_operations(tmp_path, operation):
    db = _create_database(tmp_path)
    before = db.read_bytes()
    with pytest.raises(updater.ComponentDataError):
        _apply(tmp_path, database=_db_update(operations=[operation]))
    assert db.read_bytes() == before
    assert updater.installed_components(db, CHANNEL) == {}


@pytest.mark.parametrize("invalid", ["schema", "not-studio", "bad-geometry", "raster-size", "timing-rows", "duplicate-id"])
def test_rejects_invalid_layout_documents(tmp_path, invalid):
    db = _create_database(tmp_path)
    before = db.read_bytes()
    update = _layouts_update()
    layouts = update["payload"]["layouts"]
    if invalid == "schema":
        update["payload"]["schema"] = True
    elif invalid == "not-studio":
        layouts[0]["studio"] = {"unrecognized": True}
    elif invalid == "bad-geometry":
        layouts[0]["studio"]["geometry"]["bubbleDiameterMm"] = 20
    elif invalid == "raster-size":
        layouts[0]["studio"]["geometry"]["pageHeightMm"] = 2000
    elif invalid == "timing-rows":
        layouts[0]["studio"]["geometry"]["extraTimingRows"] = 10000000000
    else:
        layouts.append(layouts[0])
    with pytest.raises(updater.ComponentDataError):
        _apply(tmp_path, database=_db_update(), layouts=update)
    assert db.read_bytes() == before
    assert updater.installed_components(db, CHANNEL) == {}
    assert not (tmp_path / "backups").exists()


def test_never_creates_a_missing_database_or_populates_an_empty_one(tmp_path):
    db = tmp_path / "database" / "omr.db"
    with pytest.raises(updater.ComponentDataError, match="not found"):
        updater.installed_components(db, CHANNEL)
    with pytest.raises(updater.ComponentDataError, match="not found"):
        _apply(tmp_path, database=_db_update())
    assert not db.parent.exists()
    db.parent.mkdir()
    db.touch()
    with pytest.raises(updater.ComponentDataError, match="no application tables"):
        _apply(tmp_path, database=_db_update())
    assert db.read_bytes() == b""


def test_studio_factory_works_after_launcher_imports_without_initializing_app(tmp_path):
    db = _create_database(tmp_path)
    request = tmp_path / "components.json"
    request.write_text(json.dumps({"layouts": _layouts_update()}), encoding="utf-8")
    env = os.environ.copy()
    for key in ("OMR_DATA_DIR", "OMR_UPLOAD_DIR", "OMR_STORAGE_ROOT"):
        env.pop(key, None)
    script = """
import json
from pathlib import Path
import sys
root, data, channel = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
sys.path[:0] = [str(root / 'scripts'), str(root / 'backend')]
from app import machine_license, storage_location
from component_data import apply_components
result = apply_components(root, data, channel, json.loads((data / 'components.json').read_text(encoding='utf-8')))
assert result['versions'] == {'layouts': '2.1'}
assert 'app.main' not in sys.modules
"""
    proc = subprocess.run(
        [sys.executable, "-B", "-c", script, str(ROOT), str(tmp_path), CHANNEL],
        capture_output=True, text=True, env=env, timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    assert updater.installed_components(db, CHANNEL) == {"layouts": "2.1"}
    assert _rows(db, "SELECT * FROM app_users") == [(1, "Existing user")]
