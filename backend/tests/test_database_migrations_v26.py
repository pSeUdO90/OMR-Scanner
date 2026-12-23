import sqlite3

from sqlalchemy import create_engine, inspect, text

from app.database import Base, engine as application_engine
from app.schema_migrations import ensure_columns, migration_diagnostics


def test_question_bank_upgrade_is_idempotent_and_recorded(tmp_path):
    database = create_engine(f"sqlite:///{tmp_path / 'old-question-bank.db'}")
    with database.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE question_bank_questions (id INTEGER PRIMARY KEY, node_id INTEGER NOT NULL, prompt TEXT NOT NULL, options JSON NOT NULL, correct_option INTEGER NOT NULL, explanation TEXT, difficulty VARCHAR(10), search_text TEXT NOT NULL, archived BOOLEAN NOT NULL DEFAULT 0, created_at DATETIME, updated_at DATETIME)"
        )
        connection.exec_driver_sql("INSERT INTO question_bank_questions(id,node_id,prompt,options,correct_option,search_text) VALUES (1,1,'old','[]',0,'old')")

    ensure_columns(database)
    ensure_columns(database)
    columns = {column['name'] for column in inspect(database).get_columns('question_bank_questions')}
    assert {'correct_options', 'details'} <= columns
    with database.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM schema_migrations")).scalar_one() == 2
    diagnostics = migration_diagnostics(database)
    assert [row['version'] for row in diagnostics] == [1, 2]
    assert diagnostics[1]['description'].startswith('Question Bank')
    database.dispose()


def test_application_sqlite_connections_enforce_foreign_keys():
    with application_engine.connect() as connection:
        assert connection.exec_driver_sql('PRAGMA foreign_keys').scalar_one() == 1
