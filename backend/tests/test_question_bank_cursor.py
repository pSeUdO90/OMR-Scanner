"""Cursor agent API regressions, isolated from live credentials and network."""
import base64
import json
from io import BytesIO
from uuid import uuid4

import httpx
import pytest
from PIL import Image

from app.main import app
from app.database import SessionLocal
from app.models import AppUser
from app.security import hash_password
from app.question_bank_models import BankAiJob
from app.question_bank_credentials import provider_credentials
from conftest import TestClient
from test_question_bank import library, create, succeeded, BANK


@pytest.fixture
def cursor_api(monkeypatch):
    from app import question_bank_ai as service
    from app.routers import question_bank as router
    monkeypatch.setattr(service, "provider_credentials", lambda _: ("test-key", "", ""))
    monkeypatch.setattr(router, "provider_credentials", lambda _: ("test-key", "", ""))
    state = {"status": "RUNNING", "result": '{"answers":[1]}', "posts": [], "fail_first": False}
    def handler(request):
        if request.url.path == "/v1/agents" and request.method == "POST":
            state["posts"].append(json.loads(request.content))
            if state["fail_first"]:
                state["fail_first"] = False
                raise httpx.ReadTimeout("lost submission response", request=request)
            return httpx.Response(201, json={"run": {"id": "run-test"}})
        if request.url.path.endswith("/cancel"):
            return httpx.Response(200, json={"id": "run-test"})
        return httpx.Response(200, json={"status": state["status"], "result": state["result"]})
    real_client = httpx.AsyncClient
    monkeypatch.setattr(service.httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs))
    yield state
    with SessionLocal() as db:
        db.query(BankAiJob).delete()
        db.commit()


def request_body(**overrides):
    return {"action": "answer", "prompt": "What is 2 + 2?", "options": ["3", "4", "5", "6"],
            "details": {"ai_provider": "cursor"}, "request_id": str(uuid4()), **overrides}


def test_cursor_retries_and_reloads_same_job(cursor_api):
    client = TestClient(app)
    body = request_body()
    job = succeeded(client.post(BANK + "/assist", json=body))
    assert job["status"] == "CREATING"
    assert "repos" not in cursor_api["posts"][0]
    assert cursor_api["posts"][0]["autoCreatePR"] is False
    assert "commit" in cursor_api["posts"][0]["prompt"]["text"]
    again = succeeded(client.post(BANK + "/assist", json=body))
    assert job["job_id"] == again["job_id"] and len(cursor_api["posts"]) == 1
    assert succeeded(client.get(BANK + "/assist/jobs/" + job["job_id"]))["status"] == "RUNNING"
    cursor_api["status"] = "FINISHED"
    result = succeeded(client.get(BANK + "/assist/jobs/" + job["job_id"]))
    assert result["result"] == {"answers": [1]}
    assert client.post(BANK + "/assist", json={**body, "prompt": "different"}).status_code == 409


def test_cursor_solution_fences_and_invalid_indices(cursor_api):
    client = TestClient(app)
    cursor_api["status"] = "FINISHED"
    cursor_api["result"] = "FENCEjson\n{\"solution\":\"2 + 2 = 4.\"}\nFENCE".replace("FENCE", chr(96)*3)
    job = succeeded(client.post(BANK + "/assist", json=request_body(action="solution")))
    assert succeeded(client.get(BANK + "/assist/jobs/" + job["job_id"]))["result"] == {"solution": "2 + 2 = 4."}
    cursor_api["result"] = '{"answers":[9]}'
    job = succeeded(client.post(BANK + "/assist", json=request_body()))
    assert succeeded(client.get(BANK + "/assist/jobs/" + job["job_id"]))["status"] == "ERROR"


def test_cancel_and_ownership(cursor_api):
    client = TestClient(app)
    job = succeeded(client.post(BANK + "/assist", json=request_body()))
    with SessionLocal() as db:
        admin_id = db.query(AppUser.id).filter(AppUser.role == "admin").order_by(AppUser.id).first()[0]
        other = AppUser(username="cursor-owner-" + uuid4().hex, password_hash=hash_password("test1234"), role="user", is_active=True)
        db.add(other)
        db.flush()
        row = db.get(BankAiJob, job["job_id"])
        row.user_id = other.id
        db.commit()
        other_id = other.id
    assert client.get(BANK + "/assist/jobs/" + job["job_id"]).status_code == 404
    with SessionLocal() as db:
        row = db.get(BankAiJob, job["job_id"])
        row.user_id = admin_id
        db.commit()
    assert succeeded(client.post(BANK + "/assist/jobs/" + job["job_id"] + "/cancel"))["status"] == "CANCELLED"
    with SessionLocal() as db:
        db.delete(db.get(AppUser, other_id))
        db.commit()


def test_interrupted_submission_keeps_request_id(cursor_api):
    client = TestClient(app)
    cursor_api["fail_first"] = True
    body = request_body()
    assert client.post(BANK + "/assist", json=body).status_code == 503
    job = succeeded(client.post(BANK + "/assist", json=body))
    assert job["job_id"] == body["request_id"]
    assert cursor_api["posts"][0]["agentId"] == cursor_api["posts"][1]["agentId"]


def test_diagram_payload_and_limit(cursor_api):
    client = TestClient(app)
    buffer = BytesIO()
    Image.new("RGB", (2, 3)).save(buffer, format="PNG")
    image = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    body = request_body(details={"ai_provider": "cursor", "images": {"prompt": image, "0": image, "explanation": image}})
    succeeded(client.post(BANK + "/assist", json=body))
    images = cursor_api["posts"][0]["prompt"]["images"]
    assert len(images) == 2 and images[0]["mimeType"] == "image/png"
    body = request_body(details={"ai_provider": "cursor", "images": {str(i): image for i in range(6)}})
    assert client.post(BANK + "/assist", json=body).status_code == 422
    body = request_body(details={"ai_provider": "cursor", "diagram_review": True})
    assert client.post(BANK + "/assist", json=body).status_code == 422


def test_bulk_apply_is_repeatable_and_rejects_concurrent_edit(cursor_api, library):
    client, _, _, _, _, _, _, subtopic, *_ = library
    question = create(client, subtopic, details={"ai_provider": "cursor"})
    body = {"action": "solution", "ids": [question["id"]], "request_id": str(uuid4())}
    job = succeeded(client.post(BANK + "/assist/bulk", json=body))["results"][0]
    cursor_api["status"] = "FINISHED"
    cursor_api["result"] = '{"solution":"Cursor solved the sample."}'
    succeeded(client.get(BANK + "/assist/jobs/" + job["job_id"]))
    apply_url = BANK + "/assist/jobs/" + job["job_id"] + "/apply"
    succeeded(client.post(apply_url))
    succeeded(client.post(apply_url))
    assert succeeded(client.get(BANK + "/" + str(question["id"])))["explanation"] == "Cursor solved the sample."
    assert succeeded(client.post(BANK + "/assist/bulk", json=body))["results"][0]["job_id"] == job["job_id"]
    job2 = succeeded(client.post(BANK + "/assist/bulk", json={**body, "request_id": str(uuid4())}))["results"][0]
    succeeded(client.get(BANK + "/assist/jobs/" + job2["job_id"]))
    with SessionLocal() as db:
        from app.question_bank_models import BankQuestion
        row = db.get(BankQuestion, question["id"])
        row.prompt = "Changed during generation"
        db.commit()
    assert client.post(BANK + "/assist/jobs/" + job2["job_id"] + "/apply").status_code == 409


def test_old_cursor_credential_file_still_loads(monkeypatch, tmp_path):
    from app import question_bank_credentials as credentials
    path = tmp_path / "cursor.json"
    path.write_text(json.dumps(["old-key"]))
    monkeypatch.setattr(credentials, "provider_path", lambda _: path)
    monkeypatch.setattr("app.academic_sync.decrypt_token", lambda text: text)
    assert provider_credentials("cursor") == ("old-key", "", "")


def test_cursor_settings_keep_key_and_allow_optional_repository(cursor_api, monkeypatch):
    from app.routers import question_bank as router
    from app import question_bank_ai as service
    saved = []
    monkeypatch.setattr(router, "save_provider_credentials", lambda provider, values: saved.append((provider, values)))
    client = TestClient(app)
    succeeded(client.put(BANK + "/import/settings", json={"provider": "cursor", "credentials": ["", "https://github.com/example/questions", "main"]}))
    assert saved[-1] == ("cursor", ["test-key", "https://github.com/example/questions", "main"])
    assert client.put(BANK + "/import/settings", json={"provider": "cursor", "credentials": ["key", "http://example.com/repo", ""]}).status_code == 400
    monkeypatch.setattr(service, "provider_credentials", lambda _: ("test-key", "https://github.com/example/questions", "main"))
    succeeded(client.post(BANK + "/assist", json=request_body()))
    assert cursor_api["posts"][0]["repos"] == [{"url": "https://github.com/example/questions", "startingRef": "main"}]


def test_corrupt_diagram_returns_validation_error(cursor_api):
    client = TestClient(app)
    image = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jrO0AAAAASUVORK5CYII="
    response = client.post(BANK + "/assist", json=request_body(details={"ai_provider": "cursor", "images": {"prompt": image}}))
    assert response.status_code == 422
