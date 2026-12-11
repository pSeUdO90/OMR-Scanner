"""Apply selected, declarative updates to an existing OMR SQLite database."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile


_COMPONENTS = ("database", "layouts")
_RECEIPTS = "_omr_component_versions"
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_AFFINITIES = {"TEXT", "INTEGER", "REAL", "BLOB"}
_FIELD_MAP = '{"date": "exam_date", "test_id": "test_id", "test_no": "test_no"}'
_ROW_WRITES = {sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE}


class ComponentDataError(ValueError):
    """The selected data update could not be applied."""


def _channel_key(channel: str) -> str:
    if not isinstance(channel, str):
        raise ComponentDataError("The update channel must be a repository and branch.")
    repo, _, branch = channel.partition("#")
    if (not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repo)
            or not branch or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in branch)):
        raise ComponentDataError("The update channel must be a repository and branch.")
    return f"{repo.lower()}#{branch}"


def _version_key(version: str) -> tuple[int, ...]:
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){1,3}", version):
        raise ComponentDataError("Invalid data component version.")
    numbers = tuple(map(int, version.split(".")))
    return numbers + (0,) * (4 - len(numbers))


def _open(db: Path, mode: str) -> sqlite3.Connection:
    if not db.is_file():
        raise ComponentDataError("The existing OMR database was not found. No replacement was created.")
    return sqlite3.connect(db.resolve().as_uri() + f"?mode={mode}", uri=True)


def _tables(conn: sqlite3.Connection) -> set[str]:
    # table_list distinguishes ordinary tables from views, virtual tables and their shadow tables.
    return {row[1].lower() for row in conn.execute("PRAGMA main.table_list")
            if row[2] == "table" and not row[1].lower().startswith("sqlite_")}


def _installed(conn: sqlite3.Connection, channel: str) -> dict[str, str]:
    tables = _tables(conn)
    if not tables - {_RECEIPTS}:
        raise ComponentDataError("The existing database has no application tables.")
    if _RECEIPTS not in tables:
        return {}
    versions = dict(conn.execute(
        f'SELECT component, version FROM main."{_RECEIPTS}" '
        "WHERE channel = ? AND component IN (?, ?)", (channel, *_COMPONENTS),
    ))
    for version in versions.values():
        _version_key(version)
    return versions


def installed_components(db: Path, channel: str) -> dict[str, str]:
    """Read the recorded revisions for this repo#branch, omitting uninstalled components."""
    channel = _channel_key(channel)
    try:
        with closing(_open(db, "ro")) as conn:
            return _installed(conn, channel)
    except sqlite3.Error as exc:
        raise ComponentDataError(f"Could not read the OMR database component versions: {exc}") from exc


def _backup(db: Path, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    date = datetime.now().strftime("%Y%m%d-%H%M%S")
    fd, filename = tempfile.mkstemp(prefix=f"before-components-{date}-", suffix=".db", dir=folder)
    os.close(fd)
    backup = Path(filename)
    try:
        # The writer has reserved the database but has not changed it yet.
        # A separate reader copies the committed snapshot (including WAL pages).
        with closing(_open(db, "ro")) as source, closing(sqlite3.connect(backup)) as target:
            source.backup(target)
            if target.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
                raise ComponentDataError("Could not make a standalone OMR database backup.")
        with closing(_open(backup, "ro")) as snapshot:
            if snapshot.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ComponentDataError("The OMR database backup failed its integrity check.")
    except BaseException:
        backup.unlink(missing_ok=True)
        raise
    return backup


def _payload_items(payload: object, key: str) -> list:
    if (not isinstance(payload, dict) or set(payload) != {"schema", key}
            or type(payload["schema"]) is not int or payload["schema"] != 1
            or not isinstance(payload[key], list)):
        raise ComponentDataError(f"Expected a schema 1 component payload with a {key} list.")
    return payload[key]


def _identifier(value: object) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ComponentDataError("Database operations require plain SQLite identifiers.")
    if value.lower().startswith("sqlite_") or value.lower() == _RECEIPTS:
        raise ComponentDataError("Database operations cannot target reserved SQLite or updater identifiers.")
    return value


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _operations(payload: object) -> list[tuple]:
    operations = []
    for operation in _payload_items(payload, "operations"):
        if not isinstance(operation, dict):
            raise ComponentDataError("Invalid database operation.")
        if (operation.get("type") == "add_column"
                and set(operation) == {"type", "table", "column", "affinity"}):
            table, column = _identifier(operation["table"]), _identifier(operation["column"])
            affinity = operation["affinity"]
            if not isinstance(affinity, str) or affinity not in _AFFINITIES:
                raise ComponentDataError("Column affinity must be TEXT, INTEGER, REAL or BLOB.")
            operations.append(("add_column", table, column, affinity))
        elif (operation.get("type") == "create_index"
                and set(operation) == {"type", "table", "name", "columns"}):
            table, name = _identifier(operation["table"]), _identifier(operation["name"])
            if not isinstance(operation["columns"], list) or not operation["columns"]:
                raise ComponentDataError("An index requires a nonempty list of columns.")
            columns = tuple(_identifier(column) for column in operation["columns"])
            if len({column.lower() for column in columns}) != len(columns):
                raise ComponentDataError("Index columns cannot be repeated.")
            operations.append(("create_index", table, name, columns))
        else:
            raise ComponentDataError("Database updates support only add_column and create_index operations.")
    return operations


def _sqlite_affinity(declaration: str) -> str:
    declaration = declaration.upper()
    if "INT" in declaration:
        return "INTEGER"
    if any(fragment in declaration for fragment in ("CHAR", "CLOB", "TEXT")):
        return "TEXT"
    if not declaration or "BLOB" in declaration:
        return "BLOB"
    if any(fragment in declaration for fragment in ("REAL", "FLOA", "DOUB")):
        return "REAL"
    return "NUMERIC"


def _apply_operations(conn: sqlite3.Connection, operations: list[tuple]) -> None:
    tables = _tables(conn)
    for kind, table, name, argument in operations:
        if table.lower() not in tables:
            raise ComponentDataError(f"Database update table '{table}' does not exist or is not an ordinary table.")
        columns = {row[1].lower(): row for row in conn.execute(f"PRAGMA main.table_xinfo({_quote(table)})")}
        if kind == "add_column":
            prior = columns.get(name.lower())
            if prior is None:
                conn.execute(f"ALTER TABLE main.{_quote(table)} ADD COLUMN {_quote(name)} {argument}")
            elif prior[6] != 0 or _sqlite_affinity(prior[2]) != argument:
                raise ComponentDataError(f"Existing column '{table}.{name}' conflicts with the update.")
            continue

        wanted = tuple(column.lower() for column in argument)
        if not all(column in columns and columns[column][6] == 0 for column in wanted):
            raise ComponentDataError(f"Index '{name}' refers to a missing or nonordinary column in '{table}'.")
        existing = conn.execute(
            "SELECT type, tbl_name FROM main.sqlite_schema WHERE name = ? COLLATE NOCASE", (name,)
        ).fetchone()
        if existing is None:
            quoted_columns = ", ".join(map(_quote, argument))
            conn.execute(f"CREATE INDEX main.{_quote(name)} ON {_quote(table)} ({quoted_columns})")
            continue
        if existing[0] == "index" and existing[1].lower() == table.lower():
            index = next(row for row in conn.execute(f"PRAGMA main.index_list({_quote(table)})")
                         if row[1].lower() == name.lower())
            keys = [row for row in conn.execute(f"PRAGMA main.index_xinfo({_quote(name)})") if row[5]]
            if (index[2] == 0 and index[4] == 0
                    and all(row[1] >= 0 and row[3] == 0 for row in keys)
                    and tuple(row[2].lower() for row in keys) == wanted):
                continue
        raise ComponentDataError(f"Existing database object '{name}' conflicts with the requested index.")


def _studio_tools(program: Path, data: Path):
    backend = str((program / "backend").resolve())
    if backend not in sys.path:
        sys.path.insert(0, backend)
    # The router owns the canonical Studio config factory. If its database module
    # has not been loaded in this process, bind it to the supplied installation
    # for import only. Do not initialize app.main or open a SQLAlchemy session.
    if "app.database" not in sys.modules:
        settings = {"OMR_DATA_DIR": str(data / "database"), "OMR_UPLOAD_DIR": str(data / "uploads")}
        before = {key: os.environ.get(key) for key in settings}
        try:
            os.environ.update(settings)
            from app.routers.layouts import _studio_config
        finally:
            for key, value in before.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
    else:
        from app.routers.layouts import _studio_config
    from app.omr.studio_json import studio_payload_from_json
    return studio_payload_from_json, _studio_config


def _validate_render_bounds(layout) -> None:
    from app.omr.studio_render import DPI, MM_PER_INCH, _geo

    geo = _geo({"studio_geometry": layout.geometry})
    width, height = geo["pageWidthMm"], geo["pageHeightMm"]
    # Match the Studio draft PDF's raster limit before allowing on-demand rendering.
    if max(width, height) > 1200 or width * height * (DPI / MM_PER_INCH) ** 2 > 32_000_000:
        raise ValueError("The sheet is too large to render.")
    # Timing rows outside the largest valid grid could never be rendered.
    if geo["extraTimingRows"] > 1000:
        raise ValueError("Extra timing rows exceed the maximum grid size.")


def _layout_configs(program: Path, data: Path, channel: str, version: str, payload: object) -> list[tuple[str, dict]]:
    entries = _payload_items(payload, "layouts")
    if not entries:
        return []
    from fastapi import HTTPException

    parse, config_factory = _studio_tools(program, data)
    configs = []
    seen = set()
    for item in entries:
        if not isinstance(item, dict) or set(item) != {"id", "studio"}:
            raise ComponentDataError("Each layout must have an ID and a Studio document.")
        key = item["id"]
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", key):
            raise ComponentDataError("A layout ID must be a stable key containing letters, digits, dots, dashes or underscores.")
        if key in seen:
            raise ComponentDataError(f"Duplicate layout ID '{key}'.")
        seen.add(key)
        slug_part = re.sub(r"[^a-z0-9]+", "-", key.lower())[:16].rstrip("-")
        identity = json.dumps([channel, key, _version_key(version)]).encode("utf-8")
        digest = hashlib.sha256(identity).hexdigest()[:24]
        slug = f"update-{slug_part}-{digest}"
        try:
            layout = parse(item["studio"])
            _validate_render_bounds(layout)
            config = config_factory(layout, slug)
            # Do not persist permissive JSON extensions (NaN/Infinity) in layout config.
            json.dumps(config, allow_nan=False)
        except HTTPException as exc:
            raise ComponentDataError(f"Layout '{key}': {exc.detail}") from exc
        except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError) as exc:
            raise ComponentDataError(f"Layout '{key}' has invalid Studio data: {exc}") from exc
        configs.append((layout.name, config))
    return configs


def _insert_layouts(conn: sqlite3.Connection, version: str, configs: list[tuple[str, dict]]) -> None:
    if not configs:
        return
    existing = conn.execute('SELECT name, slug FROM main."omr_layouts"').fetchall()
    names = {name.casefold() for name, _ in existing}
    slugs = {slug.lower() for _, slug in existing}
    for title, config in configs:
        slug_base = config["slug"]
        slug = slug_base
        suffix = 2
        while slug in slugs:
            slug = f"{slug_base}-{suffix}"
            suffix += 1
        marker = f" (v{version})"
        name = title[:160 - len(marker)] + marker
        suffix = 2
        while name.casefold() in names:
            marker = f" (v{version}) ({suffix})"
            name = title[:160 - len(marker)] + marker
            suffix += 1
        names.add(name.casefold())
        slugs.add(slug)
        # The Studio title belongs to the printed sheet; config["name"] is an
        # optional scan field, so the versioned title belongs on the row only.
        config["slug"] = slug
        inserted = conn.execute(
            'INSERT INTO main."omr_layouts" '
            "(slug, name, description, total_questions, options, config_json, "
            "is_builtin, is_finalized, sample_path, field_map_json) VALUES (?, ?, ?, ?, ?, ?, 0, 1, '', ?)",
            (slug, name, config["description"], config["total_questions"], config["options"],
             json.dumps(config, allow_nan=False), _FIELD_MAP),
        )
        if inserted.rowcount != 1:
            raise ComponentDataError(f"Could not insert the new layout '{name}'.")


def _allow_direct_writes(action, _object, _column, _database, origin):
    # A legacy/local trigger must not indirectly rewrite live rows during installation.
    return sqlite3.SQLITE_DENY if origin is not None and action in _ROW_WRITES else sqlite3.SQLITE_OK


def apply_components(program: Path, data: Path, channel: str, components: dict[str, dict]) -> dict:
    """Return {'versions': installed revisions, 'backup': Path or None} after applying the selection."""
    channel = _channel_key(channel)
    if not isinstance(components, dict) or set(components) - set(_COMPONENTS):
        raise ComponentDataError("Select database and/or layouts data components.")
    db = (data / "database" / "omr.db").resolve()
    if not components:
        return {"versions": installed_components(db, channel), "backup": None}
    requested = {}
    for component, entry in components.items():
        if not isinstance(entry, dict) or "payload" not in entry:
            raise ComponentDataError(f"Missing payload for the {component} component.")
        requested[component] = _version_key(entry.get("version"))

    try:
        with closing(_open(db, "rw")) as conn, conn:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("BEGIN IMMEDIATE")
            conn.set_authorizer(_allow_direct_writes)
            installed = _installed(conn, channel)
            pending = {}
            for component, revision in requested.items():
                if component in installed:
                    current = _version_key(installed[component])
                    if revision < current:
                        raise ComponentDataError(
                            f"The {component} component is already at {installed[component]}; downgrade was blocked."
                        )
                    if revision == current:
                        continue
                entry = components[component]
                pending[component] = (entry["version"], entry["payload"])
            if not pending:
                return {"versions": installed, "backup": None}

            operations = _operations(pending["database"][1]) if "database" in pending else []
            layouts = _layout_configs(program, data.resolve(), channel, *pending["layouts"]) if "layouts" in pending else []
            backup = _backup(db, data / "backups")
            _apply_operations(conn, operations)
            if "layouts" in pending:
                # The app can render samples lazily; no files need to be written in this transaction.
                _insert_layouts(conn, pending["layouts"][0], layouts)
            conn.execute(
                f'CREATE TABLE IF NOT EXISTS main."{_RECEIPTS}" ('
                "channel TEXT NOT NULL, component TEXT NOT NULL, version TEXT NOT NULL, "
                "PRIMARY KEY (channel, component))"
            )
            for component, (version, _) in pending.items():
                receipt = conn.execute(
                    f'INSERT INTO main."{_RECEIPTS}" (channel, component, version) VALUES (?, ?, ?) '
                    "ON CONFLICT (channel, component) DO UPDATE SET version = excluded.version",
                    (channel, component, version),
                )
                if receipt.rowcount != 1:
                    raise ComponentDataError(f"Could not record the {component} component revision.")
                installed[component] = version
            return {"versions": installed, "backup": backup}
    except sqlite3.Error as exc:
        raise ComponentDataError(f"Could not update the OMR database: {exc}") from exc
