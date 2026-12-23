from __future__ import annotations

import json
from fastapi import Depends, HTTPException, Request

from sqlalchemy.orm import Session

from .models import AppSettings, AppUser
from .settings_store import get_settings
from .database import get_db
from .security import get_current_user

APP_TABS = [
    ("dashboard", "Dashboard"),
    ("students", "Students"),
    ("subjects", "Subjects"),
    ("layouts", "OMR Layouts"),
    ("exams", "Exams"),
    ("evaluation", "Evaluation"),
    ("reports", "Reports"),
    ("settings", "Settings"),
    ("users", "Users"),
]

ACTIONS = ("view", "edit", "delete")
ROLES = ("admin", "user")


def default_permissions() -> dict[str, dict[str, list[str]]]:
    all_actions = list(ACTIONS)
    admin = {key: list(all_actions) for key, _ in APP_TABS}
    user = {
        "dashboard": ["view"],
        "students": ["view", "edit"],
        "subjects": ["view"],
        "layouts": ["view"],
        "exams": ["view", "edit"],
        "evaluation": ["view", "edit"],
        "reports": ["view"],
        "settings": [],
        "users": [],
    }
    return {"admin": admin, "user": user}


def _normalize(raw: dict | None) -> dict[str, dict[str, list[str]]]:
    base = default_permissions()
    if not isinstance(raw, dict):
        return base
    for role in ROLES:
        incoming = raw.get(role) or {}
        if not isinstance(incoming, dict):
            continue
        for key, _label in APP_TABS:
            values = incoming.get(key)
            if not isinstance(values, list):
                continue
            allowed = [item for item in ACTIONS if item in values]
            if "edit" in allowed and "view" not in allowed:
                allowed.insert(0, "view")
            if "delete" in allowed and "view" not in allowed:
                allowed.insert(0, "view")
            base[role][key] = allowed
    if "view" not in base["admin"]["settings"]:
        base["admin"]["settings"] = ["view", "edit", "delete"]
    return base


def load_role_permissions(db: Session) -> dict[str, dict[str, list[str]]]:
    row = get_settings(db)
    raw = {}
    try:
        raw = json.loads(row.role_permissions_json or "{}")
    except json.JSONDecodeError:
        raw = {}
    return _normalize(raw)


def save_role_permissions(db: Session, payload: dict) -> dict[str, dict[str, list[str]]]:
    matrix = _normalize(payload)
    row = get_settings(db)
    row.role_permissions_json = json.dumps(matrix)
    db.commit()
    return matrix


def permissions_for_user(user: AppUser, db: Session) -> dict[str, list[str]]:
    if user.role == "student":
        return {"student_portal": ["view"]}
    if user.role == "teacher":
        return {"question_bank": ["view", "tag"]}
    matrix = load_role_permissions(db)
    role = user.role if user.role in matrix else "user"
    return matrix.get(role) or default_permissions()["user"]


def user_can(user: AppUser, tab: str, action: str, db: Session) -> bool:
    granted = permissions_for_user(user, db).get(tab) or []
    return action in granted


def require_resource_permission(request: Request, user: AppUser = Depends(get_current_user), db: Session = Depends(get_db)) -> None:
    """Authorize shared resources for the screens that actually use them."""
    parts = request.url.path.strip('/').split('/')
    resource = parts[1]
    action = "view" if request.method in ("GET", "HEAD") else "delete" if request.method == "DELETE" else "edit"
    tabs = [resource]
    if resource == "layouts" and request.method == "POST" and parts[2:] == ["studio", "blank-sheet.pdf"]:
        # A draft PDF renders the supplied snapshot without editing saved layouts.
        action = "view"
    if resource == 'historical-exams':
        tabs = ['students']
    if resource == 'classes':
        tabs = ['students','exams','subjects'] if action == 'view' else ['students']
    elif resource == 'exam-templates':
        tabs = ['exams']
    if resource == "syllabus":
        tabs = ["subjects", "exams", "reports", "students"] if action == "view" else ["subjects"]
    if resource == "students" and request.method == "GET" and len(parts) == 2:
        tabs = ["students", "exams", "evaluation", "dashboard"]
    elif resource == "subjects" and request.method == "GET":
        tabs = ["subjects", "exams", "layouts"]
    elif resource == "layouts" and request.method == "GET":
        tabs = ["layouts", "exams", "evaluation"]
    elif resource == "exams":
        operation = parts[3] if len(parts) > 3 else ""
        if operation.startswith("results"):
            tabs = ["reports"]
        elif operation in ("publish", "audit"):
            tabs = ["reports"]
            action = "edit"
        elif operation == "roster":
            tabs = ["exams", "evaluation", "reports"] if action == "view" else ["exams", "evaluation"]
        elif operation in ("sheets", "process-omr", "evaluate", "answer-key", "grace", "reset-omr", "sample-sheet"):
            tabs = ["evaluation"]
            if "bulk-delete" in parts or operation == "reset-omr":
                action = "delete"
        elif action == "view":
            tabs = ["exams", "evaluation", "reports", "dashboard"]
    if not any(user_can(user, tab, action, db) for tab in tabs):
        raise HTTPException(403, f"You do not have permission to {action} this resource")
