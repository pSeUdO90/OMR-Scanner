from __future__ import annotations

import secrets
import os
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from ..branding_cache import logo_revision
from PIL import Image
from pydantic import BaseModel, Field, StrictInt
from sqlalchemy.orm import Session
from sqlalchemy import text

from ..database import UPLOAD_DIR, get_db
from ..academic import lock_for_change
from ..models import AppUser, Subject, UserSession, Student
from ..academic_models import StudentAccount
from ..navigation_access import hidden_menus
from ..question_bank_models import QuestionTagRequest
from ..security import create_session, get_current_user, hash_password, require_admin, verify_password
from ..permissions import APP_TABS, load_role_permissions, permissions_for_user, save_role_permissions
from ..settings_store import (
    ALLOWED_LOGO_TYPES,
    DEFAULT_PROCESSED_DIR,
    MAX_LOGO_BYTES,
    get_settings,
    list_folders,
    processed_root,
    resolve_logo_path,
)

router = APIRouter(prefix="/api", tags=["auth"])


@router.get("/system/schema-migrations")
def schema_migrations(_: AppUser = Depends(require_admin)):
    from ..database import engine
    from ..schema_migrations import migration_diagnostics
    return {"migrations": migration_diagnostics(engine)}


class LoginIn(BaseModel):
    username: str
    password: str


class UserIn(BaseModel):
    username: str
    password: str = ""
    display_name: str = ""
    role: str = "user"
    student_id: StrictInt | None = Field(default=None, gt=0, le=2**63 - 1)
    teacher_subject_id: StrictInt | None = Field(default=None, gt=0, le=2**63 - 1)
    is_active: bool = True


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str
    role: str
    is_active: bool
    must_change_password: bool = False
    teacher_subject_id: int | None = None
    teacher_subject_name: str | None = None
    student_id: int | None = None
    hidden_menus: list[str] = Field(default_factory=list)
    permissions: dict[str, list[str]] = Field(default_factory=dict)

    model_config = {"from_attributes": True}


# Avoids 0/O and 1/l/I so a password read off a screen can be typed back.
TEMP_PASSWORD_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
TEMP_PASSWORD_LENGTH = 10


def generate_temp_password() -> str:
    return "".join(secrets.choice(TEMP_PASSWORD_ALPHABET) for _ in range(TEMP_PASSWORD_LENGTH))


class PasswordIn(BaseModel):
    current_password: str
    new_password: str


class SettingsIn(BaseModel):
    processed_images_dir: str | None = None
    role_permissions: dict | None = None


def _user_out(user: AppUser, db: Session) -> UserOut:
    subject = db.get(Subject, user.teacher_subject_id) if user.role == "teacher" and user.teacher_subject_id else None
    return UserOut(
        id=user.id,
        username=user.username,
        display_name=user.display_name or user.username,
        role=user.role,
        is_active=bool(user.is_active),
        must_change_password=bool(user.must_change_password),
        teacher_subject_id=subject.id if subject else None,
        teacher_subject_name=subject.name if subject else None,
        permissions=permissions_for_user(user, db),
        hidden_menus=hidden_menus(user, db),
        student_id=(db.get(StudentAccount,user.id).student_id if db.get(StudentAccount,user.id) else None),
    )


@router.post("/auth/login")
def login(payload: LoginIn, db: Session = Depends(get_db)):
    user = db.query(AppUser).filter(AppUser.username == payload.username.strip()).one_or_none()
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "Invalid username or password")
    if os.environ.get("ACADEMIC_SUITE")=="1" and any(verify_password(value,user.password_hash) for value in ("admin","password")):
        raise HTTPException(403,"This account needs a secure password before online access. Contact the administrator.")
    token = create_session(db, user)
    return {"token": token, "user": _user_out(user, db)}


@router.post("/auth/logout")
def logout(request: Request, db: Session = Depends(get_db)):
    header = request.headers.get("authorization") or ""
    token = header.split(" ", 1)[1].strip() if header.lower().startswith("bearer ") else None
    if token:
        db.query(UserSession).filter(UserSession.token == token).delete()
        db.commit()
    return {"ok": True}


@router.get("/auth/me", response_model=UserOut)
def me(user: AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return _user_out(user, db)


@router.get("/users", response_model=list[UserOut])
def list_users(_: AppUser = Depends(require_admin), db: Session = Depends(get_db)):
    return [_user_out(row, db) for row in db.query(AppUser).order_by(AppUser.username).all()]


@router.get("/users/teaching-subjects")
def teaching_subjects(_: AppUser = Depends(require_admin), db: Session = Depends(get_db)):
    return [{"id": row.id, "name": row.name} for row in db.query(Subject).order_by(Subject.name)]


def _teacher_subject(payload: UserIn, db: Session) -> int | None:
    if payload.role not in ("admin", "user", "teacher", "student"):
        raise HTTPException(400, "Role must be admin, user, teacher, or student")
    if payload.role != "teacher":
        if payload.teacher_subject_id is not None:
            raise HTTPException(400, "Assign a teaching subject only to a teacher account")
        return None
    if payload.teacher_subject_id is None or db.get(Subject, payload.teacher_subject_id) is None:
        raise HTTPException(400, "Select an existing teaching subject")
    return payload.teacher_subject_id


def _student_link(payload: UserIn, db: Session, user_id: int):
    link=db.get(StudentAccount,user_id)
    if link and (payload.role!="student" or payload.student_id!=link.student_id):raise HTTPException(409,"A student account must stay linked to its student profile. Manage it in Students and accounts.")
    if payload.role != "student":
        if payload.student_id is not None: raise HTTPException(400,"Link a student record only to a student account")
        if link: db.delete(link)
        return
    if payload.student_id is None or db.get(Student,payload.student_id) is None:
        raise HTTPException(400,"Choose an existing student record")
    other=db.query(StudentAccount).filter(StudentAccount.student_id==payload.student_id,StudentAccount.user_id!=user_id).first()
    if other: raise HTTPException(409,"This student already has a login account")
    if link: link.student_id=payload.student_id
    else: db.add(StudentAccount(user_id=user_id,student_id=payload.student_id))


@router.post("/users", response_model=UserOut)
def create_user(payload: UserIn, _: AppUser = Depends(require_admin), db: Session = Depends(get_db)):
    username = payload.username.strip()
    if not username or not payload.password:
        raise HTTPException(400, "Username and password are required")
    lock_for_change(db)
    subject_id = _teacher_subject(payload, db)
    if db.query(AppUser).filter(AppUser.username == username).first():
        raise HTTPException(409, "Username already exists")
    row = AppUser(
        username=username,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name.strip() or username,
        role=payload.role,
        teacher_subject_id=subject_id,
        is_active=payload.is_active,
        must_change_password=payload.role in ("teacher", "student"),
    )
    db.add(row)
    db.flush()
    _student_link(payload,db,row.id)
    db.commit()
    db.refresh(row)
    return _user_out(row, db)


@router.put("/users/{user_id}", response_model=UserOut)
def update_user(user_id: int, payload: UserIn, _: AppUser = Depends(require_admin), db: Session = Depends(get_db)):
    lock_for_change(db)
    row = db.query(AppUser).filter(AppUser.id == user_id).one_or_none()
    if not row:
        raise HTTPException(404, "User not found")
    username = payload.username.strip()
    if not username:
        raise HTTPException(400, "Username is required")
    subject_id = _teacher_subject(payload, db)
    taken = db.query(AppUser).filter(AppUser.username == username, AppUser.id != user_id).first()
    if taken:
        raise HTTPException(409, "Username already exists")
    if row.role == "admin" and row.is_active and (payload.role != "admin" or not payload.is_active):
        admins = db.query(AppUser).filter(AppUser.role == "admin", AppUser.is_active.is_(True)).count()
        if admins <= 1:
            raise HTTPException(400, "Keep at least one admin account")
    row.username = username
    row.display_name = payload.display_name.strip() or username
    previous_link=db.get(StudentAccount,row.id)
    previous_student=previous_link.student_id if previous_link else None
    _student_link(payload,db,row.id)
    scope_changed = row.role != payload.role or row.teacher_subject_id != subject_id or previous_student != payload.student_id
    row.role = payload.role
    row.teacher_subject_id = subject_id
    row.is_active = payload.is_active
    if payload.password:
        row.password_hash = hash_password(payload.password)
        if row.role in ("teacher", "student"):
            row.must_change_password = True
    if scope_changed or not row.is_active or (payload.password and row.role in ("teacher", "student")):
        db.query(UserSession).filter(UserSession.user_id == row.id).delete()
    db.commit()
    db.refresh(row)
    return _user_out(row, db)


class StudentBulkDeleteIn(BaseModel):
    user_ids: list[StrictInt] = Field(min_length=1, max_length=500)


@router.post('/users/bulk-delete-students')
def bulk_delete_students(payload: StudentBulkDeleteIn, current: AppUser = Depends(require_admin), db: Session = Depends(get_db)):
    raise HTTPException(409,"Student accounts are required. Deactivate logins in Students and accounts, or delete eligible student profiles together with their logins.")


@router.delete("/users/{user_id}")
def delete_user(user_id: int, current: AppUser = Depends(require_admin), db: Session = Depends(get_db)):
    lock_for_change(db)
    row = db.query(AppUser).filter(AppUser.id == user_id).one_or_none()
    if not row:
        raise HTTPException(404, "User not found")
    if row.role=="student" and db.get(StudentAccount,row.id):raise HTTPException(409,"This student login is required. Deactivate it or delete the eligible student profile instead.")
    if row.id == current.id:
        raise HTTPException(400, "You cannot delete your own account")
    if row.role == "admin":
        admins = db.query(AppUser).filter(AppUser.role == "admin", AppUser.is_active.is_(True)).count()
        if admins <= 1:
            raise HTTPException(400, "Keep at least one admin account")
    # Preserve reports, approvals, and audit history by clearing nullable
    # account references before removing the identity. Required ownership links
    # produce a clear conflict instead of a raw SQLite integrity error.
    from ..database import Base
    for table in Base.metadata.tables.values():
        if table.name == "app_users":
            continue
        for column in table.columns:
            if not any(fk.target_fullname == "app_users.id" for fk in column.foreign_keys):
                continue
            if not column.nullable:
                if db.execute(text(f"SELECT 1 FROM {table.name} WHERE {column.name} = :user_id LIMIT 1"), {"user_id": row.id}).first():
                    raise HTTPException(409, f"Account is still required by {table.name}.{column.name}; deactivate it or resolve that record first.")
                continue
            db.execute(text(f"UPDATE {table.name} SET {column.name} = NULL WHERE {column.name} = :user_id"), {"user_id": row.id})
    db.query(StudentAccount).filter_by(user_id=row.id).delete()
    db.delete(row)
    db.commit()
    return {"ok": True}


@router.post("/users/{user_id}/reset-password")
def reset_user_password(user_id: int, _: AppUser = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.query(AppUser).filter(AppUser.id == user_id).one_or_none()
    if not row:
        raise HTTPException(404, "User not found")
    temp_password = generate_temp_password()
    row.password_hash = hash_password(temp_password)
    row.must_change_password = True
    db.query(UserSession).filter(UserSession.user_id == row.id).delete()
    db.commit()
    # Returned once, to the admin who asked for the reset, so they can pass it
    # on. The account cannot do anything until the holder replaces it.
    return {"ok": True, "username": row.username, "password": temp_password}


@router.put("/auth/password")
def change_own_password(payload: PasswordIn, user: AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    new_password = payload.new_password.strip()
    if len(new_password) < 6:
        raise HTTPException(400, "New password must be at least 6 characters")
    row = db.get(AppUser, user.id)
    if not row:
        raise HTTPException(404, "User not found")
    if verify_password(new_password, row.password_hash):
        raise HTTPException(400, "New password must be different from the current one")
    row.password_hash = hash_password(new_password)
    row.must_change_password = False
    db.commit()
    return {"ok": True}


def _settings_body(db: Session) -> dict:
    row = get_settings(db)
    root = str(processed_root(db))
    custom = bool((row.logo_path or "").strip() and Path(row.logo_path).exists())
    rev = logo_revision(resolve_logo_path(db))
    return {
        "processed_images_dir": row.processed_images_dir or str(DEFAULT_PROCESSED_DIR),
        "resolved_dir": root,
        "default_dir": str(DEFAULT_PROCESSED_DIR),
        "tabs": [{"key": key, "label": label} for key, label in APP_TABS],
        "actions": ["view", "edit", "delete"],
        "roles": ["admin", "user"],
        "role_permissions": load_role_permissions(db),
        "has_custom_logo": custom,
        "logo_url": f"/api/branding/logo?v={rev}",
    }

@router.get("/settings")
def read_settings(_: AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return _settings_body(db)


@router.get("/settings/folders")
def browse_folders(path: str = Query(""), _: AppUser = Depends(require_admin)):
    try:
        return list_folders(path)
    except FileNotFoundError:
        raise HTTPException(400, f"Folder not found: {path or DEFAULT_PROCESSED_DIR}") from None


@router.put("/settings")
def save_settings(payload: SettingsIn, _: AppUser = Depends(require_admin), db: Session = Depends(get_db)):
    row = get_settings(db)
    if payload.processed_images_dir is not None:
        path = payload.processed_images_dir.strip() or str(DEFAULT_PROCESSED_DIR)
        row.processed_images_dir = path
    if payload.role_permissions is not None:
        save_role_permissions(db, payload.role_permissions)
    else:
        db.commit()
    return _settings_body(db)


@router.get("/branding/logo")
def branding_logo(request: Request, db: Session = Depends(get_db)):
    try:path = resolve_logo_path(db)
    except FileNotFoundError as exc:raise HTTPException(404,str(exc)) from exc
    media = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".svg": "image/svg+xml",
    }.get(path.suffix.lower(), "application/octet-stream")
    revision = logo_revision(path)
    etag = f'"{revision}"'
    # The logo is already public on sign-in; private academic API data stays uncached.
    versioned = request.query_params.get("v") == revision
    headers = {"ETag": etag, "Cache-Control": "public, max-age=86400, immutable" if versioned else "public, max-age=0, must-revalidate"}
    if request.headers.get("if-none-match") in (etag, "*"):
        return Response(status_code=304, headers=headers)
    return FileResponse(path, media_type=media, headers=headers)


@router.get("/branding/metadata")
def branding_metadata(db: Session = Depends(get_db)):
    try:
        revision = logo_revision(resolve_logo_path(db))
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    from fastapi.responses import JSONResponse
    return JSONResponse({"logo_url": f"/api/branding/logo?v={revision}"}, headers={"Cache-Control": "no-cache"})


@router.post("/settings/logo")
async def upload_logo(file: UploadFile = File(...), _: AppUser = Depends(require_admin), db: Session = Depends(get_db)):
    data = await file.read()
    if len(data) > MAX_LOGO_BYTES:
        raise HTTPException(400, "Logo must be under 1 MB")
    ctype = (file.content_type or "").split(";")[0].strip().lower()
    name = (file.filename or "logo.png").lower()
    ext = ALLOWED_LOGO_TYPES.get(ctype)
    if not ext:
        for suffix in ALLOWED_LOGO_TYPES.values():
            if name.endswith(suffix):
                ext = suffix
                break
    if not ext:
        raise HTTPException(400, "Use a PNG, JPG, WEBP, GIF, or SVG image under 1 MB")
    if ext == ".svg":
        text = data.decode("utf-8", errors="ignore").lstrip().lower()
        if "<svg" not in text:
            raise HTTPException(400, "That file is not a valid SVG logo")
    else:
        try:
            Image.open(BytesIO(data)).verify()
        except Exception as exc:
            raise HTTPException(400, "Could not read that image") from exc
    dest_dir = UPLOAD_DIR / "branding"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"school-logo{ext}"
    temporary=dest_dir/f'upload-{uuid4().hex}.tmp'
    temporary.write_bytes(data)
    if dest.exists():
        import hashlib,shutil
        history=dest_dir/'history';history.mkdir(exist_ok=True)
        shutil.copy2(dest,history/f'{dest.stem}-{hashlib.sha256(dest.read_bytes()).hexdigest()[:16]}{ext}')
    temporary.replace(dest)
    row = get_settings(db)
    old = Path(row.logo_path) if row.logo_path else None
    row.logo_path = str(dest)
    db.commit()
    if old and old.exists() and old.parent == dest_dir and old != dest:
        old.unlink(missing_ok=True)
    return _settings_body(db)


@router.delete("/settings/logo")
def reset_logo(_: AppUser = Depends(require_admin), db: Session = Depends(get_db)):
    row = get_settings(db)
    old = Path(row.logo_path) if row.logo_path else None
    row.logo_path = ""
    db.commit()
    if old and old.exists() and old.parent == (UPLOAD_DIR / "branding"):
        old.unlink(missing_ok=True)
    return _settings_body(db)
