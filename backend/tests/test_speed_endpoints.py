from app.database import SessionLocal
from app.models import AppUser, Exam, ExamSheet, Student, UserSession
from app.security import hash_password
from app.main import app
from conftest import TestClient
from app.settings_store import get_settings
import json


def _login(client):
    response = client.post("/api/auth/login", json={"username": "admin", "password": "admin"})
    assert response.status_code == 200, response.text
    client.headers.update({"Authorization": f"Bearer {response.json()['token']}"})


def test_workspace_preview_students_paginates_and_escapes_wildcards():
    client = TestClient(app)
    _login(client)
    with SessionLocal() as db:
        db.add_all([
            Student(roll_no="SPEED-A", name="Alpha 100%"),
            Student(roll_no="SPEED-B", name="Alpha 100x"),
            Student(roll_no="SPEED-C", name="Beta"),
        ])
        db.commit()
    page = client.get("/api/workspace-preview/students", params={"q": "100%", "limit": 1, "offset": 0})
    assert page.status_code == 200, page.text
    body = page.json()
    assert body["total"] == 1 and len(body["items"]) == 1
    assert body["items"][0]["name"] == "Alpha 100%"
    assert body["has_more"] is False


def test_workspace_preview_exams_is_permission_sensitive_and_bounded():
    client = TestClient(app)
    _login(client)
    response = client.get("/api/workspace-preview/exams", params={"limit": 1, "offset": 0})
    assert response.status_code == 200, response.text
    assert {"items", "total", "next_offset", "has_more"} <= response.json().keys()

    with SessionLocal() as db:
        user = AppUser(username="speed-view-only", password_hash=hash_password("test-password"), role="user", is_active=True)
        db.add(user)
        settings = get_settings(db)
        original_permissions = settings.role_permissions_json
        permissions = json.loads(original_permissions or "{}")
        permissions.setdefault("user", {})["exams"] = []
        settings.role_permissions_json = json.dumps(permissions)
        db.commit()
        user_id = user.id
    try:
        raw = TestClient(app)
        login = raw.post("/api/auth/login", json={"username": "speed-view-only", "password": "test-password"})
        assert login.status_code == 200
        raw.headers.update({"Authorization": f"Bearer {login.json()['token']}"})
        denied = raw.get("/api/workspace-preview/exams")
        assert denied.status_code == 403
    finally:
        with SessionLocal() as db:
            row = db.get(AppUser, user_id)
            if row:
                db.query(UserSession).filter(UserSession.user_id == user_id).delete()
                db.delete(row)
            get_settings(db).role_permissions_json = original_permissions
            db.commit()


def test_branding_logo_supports_revision_etag_and_not_modified():
    client = TestClient(app)
    _login(client)
    first = client.get("/api/branding/metadata")
    assert first.status_code == 200
    url = first.json()["logo_url"]
    logo = client.get(url)
    assert logo.status_code == 200
    assert logo.headers.get("etag")
    unchanged = client.get(url, headers={"If-None-Match": logo.headers["etag"]})
    assert unchanged.status_code == 304
    assert unchanged.headers["etag"] == logo.headers["etag"]
