import os
import sqlite3
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from .storage_location import data_root

# Overridable so a test run, which creates and deletes users, exams and sheets,
# can be pointed somewhere other than the database the app is serving from.
STORAGE_ROOT = data_root()
if not os.environ.get('OMR_DATA_DIR') and not (STORAGE_ROOT/'database/omr.db').exists():
    raise RuntimeError('Database not found. Check OMR Data Path.txt or run Setup OMR.cmd. No empty replacement was created.')
DATA_DIR = Path(os.environ.get("OMR_DATA_DIR") or STORAGE_ROOT / "database")
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR = Path(os.environ.get("OMR_UPLOAD_DIR") or STORAGE_ROOT / "uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = f"sqlite:///{DATA_DIR / 'omr.db'}"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False, "timeout": 30})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@event.listens_for(engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
    """Enforce declared relationships for every application SQLite connection."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()


@event.listens_for(engine, "checkout")
def _restore_sqlite_foreign_keys(dbapi_connection, _connection_record, _connection_proxy) -> None:
    """Restore the application invariant when a pooled connection is reused."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
