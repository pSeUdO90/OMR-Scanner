"""Additive SQLite upgrades, kept separate from HTTP startup and routing."""
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError


LEDGER_TABLE = "schema_migrations"


def _ensure_ledger(conn) -> None:
    conn.execute(text(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INTEGER PRIMARY KEY, applied_at VARCHAR(40) NOT NULL, description VARCHAR(240) NOT NULL"
        ")"
    ))


def _record(conn, version: int, description: str) -> None:
    conn.execute(
        text("INSERT OR IGNORE INTO schema_migrations(version, applied_at, description) VALUES (:version, :applied_at, :description)"),
        {"version": version, "applied_at": datetime.now(timezone.utc).isoformat(), "description": description},
    )


def ensure_columns(engine) -> None:
    try:
        with engine.begin() as conn:
            _ensure_ledger(conn)
            cols = {row[1] for row in conn.execute(text("PRAGMA table_info(exams)")).fetchall()}
            if cols and "teacher_ids" not in cols:
                conn.execute(text("ALTER TABLE exams ADD COLUMN teacher_ids JSON NOT NULL DEFAULT '[]'"))
            if cols and "sample_path" not in cols:
                conn.execute(text("ALTER TABLE exams ADD COLUMN sample_path VARCHAR(500) DEFAULT ''"))
            layout_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(omr_layouts)")).fetchall()}
            if layout_cols and "sample_path" not in layout_cols:
                conn.execute(text("ALTER TABLE omr_layouts ADD COLUMN sample_path VARCHAR(500) DEFAULT ''"))
            if layout_cols and "field_map_json" not in layout_cols:
                conn.execute(text("ALTER TABLE omr_layouts ADD COLUMN field_map_json TEXT DEFAULT '{}'"))
            if layout_cols and "is_finalized" not in layout_cols:
                conn.execute(text("ALTER TABLE omr_layouts ADD COLUMN is_finalized BOOLEAN DEFAULT 1"))
            if cols and "test_id" not in cols:
                conn.execute(text("ALTER TABLE exams ADD COLUMN test_id VARCHAR(40) DEFAULT ''"))
            if cols and "test_no" not in cols:
                conn.execute(text("ALTER TABLE exams ADD COLUMN test_no VARCHAR(40) DEFAULT ''"))
            if cols and "field_map_json" not in cols:
                conn.execute(text("ALTER TABLE exams ADD COLUMN field_map_json TEXT DEFAULT '{}'"))
            if cols and "grace_marks" not in cols:
                conn.execute(text("ALTER TABLE exams ADD COLUMN grace_marks FLOAT DEFAULT 0"))
            if cols and "grace_questions_json" not in cols:
                conn.execute(text("ALTER TABLE exams ADD COLUMN grace_questions_json TEXT DEFAULT '[]'"))
            if cols and "marking_scheme" not in cols:
                conn.execute(text("ALTER TABLE exams ADD COLUMN marking_scheme VARCHAR(20) NOT NULL DEFAULT 'standard'"))
            if cols and "marking_sections" not in cols:
                conn.execute(text("ALTER TABLE exams ADD COLUMN marking_sections JSON NOT NULL DEFAULT '[]'"))
            if cols and "class_name" not in cols:
                conn.execute(text("ALTER TABLE exams ADD COLUMN class_name VARCHAR(40) DEFAULT ''"))
            if cols and "class_names" not in cols:
                conn.execute(text("ALTER TABLE exams ADD COLUMN class_names JSON"))
            if cols and "section" not in cols:
                conn.execute(text("ALTER TABLE exams ADD COLUMN section VARCHAR(20) DEFAULT ''"))
            if cols and "batch" not in cols:
                conn.execute(text("ALTER TABLE exams ADD COLUMN batch VARCHAR(40) DEFAULT ''"))
            sheet_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(exam_sheets)")).fetchall()}
            if sheet_cols and "assigned_manually" not in sheet_cols:
                conn.execute(text("ALTER TABLE exam_sheets ADD COLUMN assigned_manually BOOLEAN DEFAULT 0"))
            if sheet_cols and "alignment_json" not in sheet_cols:
                conn.execute(text("ALTER TABLE exam_sheets ADD COLUMN alignment_json TEXT DEFAULT '{}'"))
            if sheet_cols and "partial_count" not in sheet_cols:
                conn.execute(text("ALTER TABLE exam_sheets ADD COLUMN partial_count INTEGER NOT NULL DEFAULT 0"))
            if sheet_cols and "numeric_responses" not in sheet_cols:
                conn.execute(text("ALTER TABLE exam_sheets ADD COLUMN numeric_responses JSON NOT NULL DEFAULT '{}'"))
            student_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(students)")).fetchall()}
            if student_cols and "email" not in student_cols:
                conn.execute(text("ALTER TABLE students ADD COLUMN email VARCHAR(254) NOT NULL DEFAULT ''"))
            user_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(app_users)")).fetchall()}
            if user_cols and "must_change_password" not in user_cols:
                conn.execute(text("ALTER TABLE app_users ADD COLUMN must_change_password BOOLEAN DEFAULT 0"))
            if user_cols and "teacher_subject_id" not in user_cols:
                conn.execute(text("ALTER TABLE app_users ADD COLUMN teacher_subject_id INTEGER REFERENCES subjects(id)"))
            setting_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(app_settings)")).fetchall()}
            if setting_cols and "role_permissions_json" not in setting_cols:
                conn.execute(text("ALTER TABLE app_settings ADD COLUMN role_permissions_json TEXT DEFAULT '{}'"))
            if setting_cols and "logo_path" not in setting_cols:
                conn.execute(text("ALTER TABLE app_settings ADD COLUMN logo_path VARCHAR(500) DEFAULT ''"))
            syllabus_cols = {row[1] for row in conn.execute(text('PRAGMA table_info(syllabus_nodes)')).fetchall()}
            for column in ('class_name', 'branch', 'unit'):
                if syllabus_cols and column not in syllabus_cols:
                    conn.execute(text(f"ALTER TABLE syllabus_nodes ADD COLUMN {column} VARCHAR(160) DEFAULT ''"))
            audit_cols = {row[1] for row in conn.execute(text('PRAGMA table_info(question_mapping_audit)')).fetchall()}
            if audit_cols and 'source' not in audit_cols:
                conn.execute(text("ALTER TABLE question_mapping_audit ADD COLUMN source VARCHAR(24) NOT NULL DEFAULT ''"))
            teacher_cols = {row[1] for row in conn.execute(text('PRAGMA table_info(teachers)')).fetchall()}
            for column, declaration in [('subject_id','INTEGER REFERENCES subjects(id)'),('user_id','INTEGER REFERENCES app_users(id)'),('phone',"VARCHAR(40) DEFAULT ''"),('email',"VARCHAR(254) DEFAULT ''")]:
                if teacher_cols and column not in teacher_cols:
                    conn.execute(text(f'ALTER TABLE teachers ADD COLUMN {column} {declaration}'))
            if teacher_cols:
                conn.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS uq_teacher_login ON teachers(user_id) WHERE user_id IS NOT NULL'))
            bank_cols = {row[1] for row in conn.execute(text('PRAGMA table_info(question_bank_questions)')).fetchall()}
            if bank_cols and 'correct_options' not in bank_cols:
                conn.execute(text('ALTER TABLE question_bank_questions ADD COLUMN correct_options JSON'))
            if bank_cols and 'details' not in bank_cols:
                conn.execute(text('ALTER TABLE question_bank_questions ADD COLUMN details JSON'))
            _ensure_indexes(conn)
            _record(conn, 1, "Additive application columns and foreign-key indexes")
            _record(conn, 2, "Question Bank multiple-answer keys and structured details")
    except SQLAlchemyError as exc:
        raise RuntimeError(f"Schema migration failed while applying additive columns and indexes: {exc}") from exc


def migration_diagnostics(engine) -> list[dict[str, str | int]]:
    """Return applied migration steps for diagnostics and support requests."""
    with engine.connect() as conn:
        _ensure_ledger(conn)
        rows = conn.execute(text("SELECT version, applied_at, description FROM schema_migrations ORDER BY version")).mappings()
        return [dict(row) for row in rows]


# Foreign keys that routers filter on. create_all() skips tables that already
# exist, so databases created before these indexes need them added here.
FK_INDEXES = (
    ("ix_exams_layout_id", "exams", "layout_id"),
    ("ix_exam_sheets_exam_id", "exam_sheets", "exam_id"),
    ("ix_exam_sheets_student_id", "exam_sheets", "student_id"),
    ("ix_exam_subject_maps_exam_id", "exam_subject_maps", "exam_id"),
    ("ix_exam_subject_maps_subject_id", "exam_subject_maps", "subject_id"),
    ("ix_sheet_question_results_sheet_id", "sheet_question_results", "sheet_id"),
    ("ix_user_sessions_user_id", "user_sessions", "user_id"),
)


def _ensure_indexes(conn) -> None:
    tables = {row[0] for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
    for name, table, column in FK_INDEXES:
        if table in tables:
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({column})"))
