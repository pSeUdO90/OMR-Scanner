import json
import logging
import os
import time
import threading
from collections import deque
from contextlib import asynccontextmanager
from .hosting_config import hosted, settings
from fastapi.middleware.trustedhost import TrustedHostMiddleware
import re
from pathlib import Path

from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from .database import Base, SessionLocal, engine
from .routers import auth, exams, layouts, students, subjects, syllabus, question_mapping, performance, academics, exam_templates
from .routers import question_bank, question_tagging, student_scorecards, teachers, student_reports, historical_exams, online_tagging, analytics
from . import academic_models
from . import analytics_models  # noqa: F401 — register Analytics 2.0 tables with Base.metadata
from .academic import seed_existing
from .security import user_from_token
from . import machine_license, online_tag_pull
from starlette.concurrency import run_in_threadpool
from .seed import seed_reference_data


def _ensure_columns() -> None:
    with engine.begin() as conn:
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
        bank_cols = {row[1] for row in conn.execute(text('PRAGMA table_info(question_bank_questions)'))}
        if bank_cols and 'correct_options' not in bank_cols:
            conn.execute(text('ALTER TABLE question_bank_questions ADD COLUMN correct_options JSON'))
        if bank_cols and 'details' not in bank_cols:
            conn.execute(text('ALTER TABLE question_bank_questions ADD COLUMN details JSON'))
        _ensure_indexes(conn)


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


def init_db() -> None:
    try:
        Base.metadata.create_all(bind=engine, checkfirst=True)
        _ensure_columns()
        from .analytics.store import ensure_analytics_columns
        ensure_analytics_columns(engine)
    except OperationalError:
        if hosted():raise
    with SessionLocal() as db:
        seed_reference_data(db)
        seed_existing(db)


HOSTING_SETTINGS=settings()
if os.environ.get("ACADEMIC_PRESERVE_DATA")=="1":
    from .database import DATA_DIR
    if not (DATA_DIR/"omr.db").is_file():raise RuntimeError("Existing academic database is required; no replacement was created")
    _ensure_columns()
    from .question_bank_models import BankAiJob
    BankAiJob.__table__.create(bind=engine, checkfirst=True)
else:
    init_db()
if hosted():
    from .models import AppUser
    from .security import verify_password
    with SessionLocal() as db:
        users=db.query(AppUser).filter(AppUser.is_active.is_(True)).all()
        if any(verify_password('admin',u.password_hash) or verify_password('password',u.password_hash) for u in users):
            raise RuntimeError('Change default account passwords in the desktop app before hosting. No account was modified.')

def check_machine_license():
    machine_license.require_licensed_machine(force=True)


@asynccontextmanager
async def lifespan(_app):
    check_machine_license()
    stop = threading.Event()
    if os.environ.get("ACADEMIC_SUITE") != "1":
        threading.Thread(target=online_tag_pull.repeat_pull,
                     args=(stop, logging.getLogger(__name__)),
                     name="omr-tag-pull", daemon=True).start()
    try:
        yield
    finally:
        stop.set()


app = FastAPI(title="GV OMR App - Designed by SID", version="1.0.0", lifespan=lifespan,
    docs_url=None if hosted() else '/docs',redoc_url=None if hosted() else '/redoc',openapi_url=None if hosted() else '/openapi.json')

@app.exception_handler(HTTPException)
async def shared_error_response(request: Request, error: HTTPException):
    return JSONResponse({"ok":False,"detail":error.detail,"error":error.detail},status_code=error.status_code,headers=error.headers)


app.add_middleware(
    CORSMiddleware,
    allow_origins=HOSTING_SETTINGS["origins"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
if hosted():
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=HOSTING_SETTINGS['hosts'])

from .routers import student_portal, academic_studio, local_setup, navigation_roles
from .routers import academic_sync
from .routers import workspace_preview
app.include_router(workspace_preview.router)
app.include_router(navigation_roles.router)
app.include_router(local_setup.router)
app.include_router(student_portal.router)
app.include_router(academic_studio.router)
from .routers import factory_reset,password_recovery
app.include_router(factory_reset.router)
app.include_router(password_recovery.router)
app.include_router(academic_sync.router)
app.include_router(auth.router)
app.include_router(syllabus.router)
app.include_router(question_mapping.router)
app.include_router(performance.router)
app.include_router(student_reports.router)
app.include_router(historical_exams.router)
app.include_router(online_tagging.router)
app.include_router(students.router)
app.include_router(subjects.router)
app.include_router(layouts.router)
app.include_router(exams.router)
app.include_router(academics.router)
app.include_router(exam_templates.router)
app.include_router(teachers.router)
app.include_router(question_bank.router)
app.include_router(question_tagging.router)
app.include_router(student_scorecards.router)
app.include_router(analytics.router)

PUBLIC_API = {"/api/auth/recovery/options","/api/auth/recovery/request","/api/auth/recovery/reset","/api/academic-setup/password","/api/health", "/api/ready", "/api/auth/login", "/api/branding/logo", "/api/branding/version"}

# Reachable while an account still owes a password change, so the user can see
# who they are, set a new password, and sign out. Everything else waits.
PASSWORD_CHANGE_API = {"/api/auth/me", "/api/auth/password", "/api/auth/logout"}


_login_attempts={}
_login_lock=threading.Lock()

@app.middleware('http')
async def hosting_protection(request:Request,call_next):
    if hosted() and request.url.path=='/api/auth/login' and request.method=='POST':
        address=request.client.host if request.client else 'unknown'
        now=time.monotonic()
        with _login_lock:
            for key in list(_login_attempts):
                if not _login_attempts[key] or now-_login_attempts[key][-1]>=60:del _login_attempts[key]
            attempts=_login_attempts.get(address)
            if attempts is not None:
                while attempts and now-attempts[0]>=60:attempts.popleft()
            if (attempts is not None and len(attempts)>=10) or (attempts is None and len(_login_attempts)>=4096):
                return JSONResponse({'detail':'Too many login attempts. Retry after one minute.'},status_code=429,headers={'Retry-After':'60'})
            if attempts is None:attempts=deque();_login_attempts[address]=attempts
            while attempts and now-attempts[0]>=60:attempts.popleft()
            attempts.append(now)
    response=await call_next(request)
    if hosted():
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='no-referrer'
        if request.url.path.startswith('/api/'):
            response.headers['Cache-Control']='no-store'
    return response

@app.middleware("http")
async def require_api_login(request: Request, call_next):
    path = request.url.path
    if os.environ.get("ACADEMIC_SUITE") == "1" and (path.startswith("/api/online-tagging") or (os.environ.get("ACADEMIC_DESKTOP") != "1" and path.startswith(("/api/system/update", "/api/system/restart")))):
        return JSONResponse({"detail": "External publishing and desktop updates are unavailable in the academic suite"}, status_code=403)
    if request.method == "OPTIONS":
        return await call_next(request)
    if path.startswith("/api/") and path not in PUBLIC_API:
        header = request.headers.get("authorization") or ""
        token = header.split(" ", 1)[1].strip() if header.lower().startswith("bearer ") else None
        if not token:
            token = request.query_params.get("token") or request.cookies.get("omr_token")
        with SessionLocal() as db:
            user = user_from_token(db, token)
            must_change = bool(user.must_change_password) if user else False
            is_teacher = user is not None and user.role == "teacher"
            is_student = user is not None and user.role == "student"
        if user is None:
            return JSONResponse({"detail": "Not authenticated"}, status_code=401)
        if must_change and path not in PASSWORD_CHANGE_API:
            return JSONResponse(
                {"detail": "Set a new password before using the app"},
                status_code=403,
            )
        if is_student and path not in PASSWORD_CHANGE_API and not (path == "/api/student-portal" or path.startswith("/api/student-portal/")):
            return JSONResponse({"detail": "Student access is limited to your own portal"}, status_code=403)
        if (is_teacher and path not in PASSWORD_CHANGE_API
                and not any(path == prefix or path.startswith(prefix + "/") for prefix in (
                    "/api/question-bank", "/api/question-tagging", "/api/academic-studio",
                ))):
            return JSONResponse({"detail": "Teacher accounts can only access question tagging"}, status_code=403)
    if path.startswith('/api/') and request.method in {'POST','PUT','PATCH','DELETE'} and not path.startswith('/api/factory-reset/'):
        from . import factory_reset
        try:
            with factory_reset.write_request():
                return await call_next(request)
        except HTTPException as error:
            return JSONResponse({'detail':error.detail},status_code=error.status_code)
    return await call_next(request)


@app.middleware("http")
async def enforce_machine_license(request: Request, call_next):
    try:
        await run_in_threadpool(machine_license.require_licensed_machine)
    except machine_license.LicenseError as error:
        return JSONResponse({"detail": str(error)}, status_code=403)
    return await call_next(request)


@app.get("/api/health")
def health():
    return {"ok": True, "service": "omr-reader"}


@app.get('/api/ready')
def ready():
    try:
        with engine.connect() as connection:connection.execute(text('SELECT 1'))
        return {'ok':True}
    except Exception:
        return JSONResponse({'ok':False},status_code=503)


ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIST = ROOT / "frontend" / "dist"


@app.get("/api/branding/version")
def branding_version():
    # Both the source checkout and the packaged installation place the manifest
    # at ROOT. Read it on each request so the running service never pins a version.
    try:
        manifest = json.loads((ROOT / "release.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        manifest = None
    version = manifest.get("version") if isinstance(manifest, dict) else None
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){1,3}", version):
        version = None
    return JSONResponse({"version": version}, headers={"Cache-Control": "no-store"})


def _dist_asset(full_path: str) -> Path | None:
    """Resolve a request path to a file inside the built frontend, or None.

    The SPA route is deliberately outside the login middleware, so a path that
    escapes the build directory would hand out arbitrary files to anyone.
    """
    root = FRONTEND_DIST.resolve()
    try:
        candidate = (root / full_path).resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    if not candidate.is_relative_to(root) or candidate == root:
        return None
    return candidate if candidate.is_file() else None


if FRONTEND_DIST.exists():
    if (FRONTEND_DIST / "assets").exists():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")
    if (FRONTEND_DIST / "layout-lab").exists():
        app.mount("/layout-lab", StaticFiles(directory=FRONTEND_DIST / "layout-lab", html=True), name="pdf-layout-editor")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        index = FRONTEND_DIST / "index.html"
        if full_path:
            asset = _dist_asset(full_path)
            if asset is not None:
                return FileResponse(asset)
        return FileResponse(index)
