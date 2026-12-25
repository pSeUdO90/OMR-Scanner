"""AI review flows with synthetic questions and mocked provider responses."""
import base64
import json
from io import BytesIO
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient as AnonymousClient
from PIL import Image

from app.database import SessionLocal
from app.main import app
from app.models import AppUser
from app.question_bank_models import BankAiJob
from app.routers import question_bank as router
from app.security import hash_password
from conftest import TestClient
from test_question_bank import BANK, create, library, payload, succeeded


ANSWER = {"answers": [2], "solution": "The answer is 4, since 2 + 2 equals 4."}


@pytest.fixture
def providers(monkeypatch):
    def credentials(provider):
        return ("https://api.example.test/v1", "test-key", "example-model", "chat/completions") if provider == "third_party" else ("test-key",)

    monkeypatch.setattr(router, "provider_credentials", credentials)
    monkeypatch.setenv("QUESTION_BANK_OPENAI_BASE_URL", "https://api.openai.com/v1")
    state = {"result": ANSWER, "requests": []}

    def handler(request):
        body = json.loads(request.content)
        state["requests"].append((request.url, body))
        content = {"type": "text", "text": json.dumps(state["result"])}
        if request.url.path.endswith("/messages"):
            response = {"content": [content]}
        elif request.url.path.endswith("/chat/completions"):
            response = {"choices": [{"message": {"content": content["text"]}}]}
        else:
            response = {"output": [{"type": "message", "content": [{**content, "type": "output_text"}]}]}
        return httpx.Response(200, json=response)

    real_client = httpx.AsyncClient
    monkeypatch.setattr(router.httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
    yield state
    with SessionLocal() as db:
        db.query(BankAiJob).delete()
        db.commit()


@pytest.mark.parametrize("provider,route", [("chatgpt", "/v1/responses"), ("claude", "/v1/messages"), ("third_party", "/v1/chat/completions")])
def test_combined_action_parses_each_provider_and_sends_question_images(providers, provider, route):
    image = BytesIO()
    Image.new("RGB", (3, 4), "blue").save(image, "PNG")
    source = "data:image/png;base64," + base64.b64encode(image.getvalue()).decode()
    with TestClient(app) as client:
        result = succeeded(client.post(BANK + "/assist", json={
            "action": "key_solution", "prompt": "What is 2 + 2?", "options": ["1", "2", "4", "5"],
            "details": {"ai_provider": provider, "images": {"prompt": source, "explanation": source}},
        }))
    assert result == ANSWER
    url, body = providers["requests"][0]
    assert url.path == route
    assert json.dumps(body).count(source.split(",", 1)[1]) == 1


def test_multiselect_reviews_then_applies_only_checked_results(providers, library):
    client, _, _, _, _, _, _, node, *_ = library
    first = create(client, node)
    second = create(client, node, prompt="Another question")
    ids = [second["id"], first["id"], second["id"]]
    body = {"action": "key_solution", "ids": ids, "request_id": str(uuid4()), "provider": "claude"}
    response = succeeded(client.post(BANK + "/assist/bulk", json=body))
    assert [item["id"] for item in response["results"]] == ids[:2]
    result, other = response["results"]
    assert result["status"] == "FINISHED" and result["result"] == ANSWER
    assert not result["applied"] and result["agent_url"] is None
    path = BANK + "/" + str(second["id"])
    assert succeeded(client.get(path)) == second
    assert succeeded(client.post(BANK + "/assist/bulk", json=body)) == response
    assert len(providers["requests"]) == 2
    apply_url = BANK + "/assist/jobs/" + result["job_id"] + "/apply"
    succeeded(client.post(apply_url))
    succeeded(client.post(apply_url))
    updated = succeeded(client.get(path))
    assert updated["correct_options"] == [2] and updated["explanation"] == ANSWER["solution"]
    assert succeeded(client.get(BANK + "/" + str(first["id"]))) == first
    assert succeeded(client.get(BANK + "/assist/jobs/" + other["job_id"]))["applied"] is False


@pytest.mark.parametrize("result", [{"answers": [4], "solution": "Wrong index"}, {"answers": [1], "solution": " "}, {"answers": [True], "solution": "Boolean index"}])
def test_combined_results_require_both_valid_fields(providers, library, result):
    client, _, _, _, _, _, _, node, *_ = library
    question = create(client, node)
    providers["result"] = result
    body = {"action": "key_solution", "ids": [question["id"]]}
    review = succeeded(client.post(BANK + "/assist/bulk", json=body))["results"][0]
    assert review["status"] == "ERROR"
    assert client.post(BANK + "/assist/jobs/" + review["job_id"] + "/apply").status_code == 409
    assert succeeded(client.get(BANK + "/" + str(question["id"]))) == question


def test_stale_review_and_editor_save_cannot_overwrite_changes(providers, library):
    client, _, _, _, _, _, _, node, *_ = library
    question = create(client, node)
    path = BANK + "/" + str(question["id"])
    body = {"action": "key_solution", "ids": [question["id"]]}
    review = succeeded(client.post(BANK + "/assist/bulk", json=body))["results"][0]
    latest = succeeded(client.put(path, json=payload(node, prompt="Changed after generation")))
    assert client.post(BANK + "/assist/jobs/" + review["job_id"] + "/apply").status_code == 409
    assert client.put(path, params={"expected_updated_at": question["updated_at"]}, json=payload(node)).status_code == 409
    assert succeeded(client.get(path)) == latest


def test_teacher_and_anonymous_cannot_request_or_apply_suggestions(providers, library):
    client, _, _, subject, _, _, _, node, *_ = library
    question = create(client, node)
    body = {"action": "key_solution", "ids": [question["id"]]}
    job = succeeded(client.post(BANK + "/assist/bulk", json=body))["results"][0]
    job_path = BANK + "/assist/jobs/" + job["job_id"]
    with AnonymousClient(app) as anon:
        assert anon.post(BANK + "/assist/bulk", json=body).status_code == 401
    username = "bank-ai-teacher-" + uuid4().hex
    with SessionLocal() as db:
        teacher = AppUser(username=username, role="teacher", teacher_subject_id=subject["id"],
                          password_hash=hash_password("fixture-password"), is_active=True)
        db.add(teacher)
        db.commit()
        teacher_id = teacher.id
    try:
        with AnonymousClient(app) as teacher:
            token = succeeded(teacher.post("/api/auth/login", json={"username": username, "password": "fixture-password"}))["token"]
            teacher.headers.update({"Authorization": "Bearer " + token})
            assert teacher.post(BANK + "/assist/bulk", json=body).status_code == 403
            assert teacher.get(job_path).status_code == 404
            assert teacher.post(job_path + "/apply").status_code == 403
            assert teacher.get(BANK + "/import/settings").status_code == 403
    finally:
        with SessionLocal() as db:
            db.delete(db.get(AppUser, teacher_id))
            db.commit()
    assert len(providers["requests"]) == 1


def test_provider_settings_require_supported_https_and_never_echo_keys(monkeypatch):
    saved = []
    monkeypatch.setattr(router, "save_provider_credentials", lambda provider, values: saved.append((provider, values)))
    monkeypatch.setattr(router, "credential_status", lambda: {"third_party": True})
    with TestClient(app) as client:
        endpoint = BANK + "/import/settings"
        for url, api_name in [("http://api.example.test/v1", "responses"), ("https://user:pass@api.example.test/v1", "responses"),
                              ("https://api.example.test/v1", "other")]:
            response = client.put(endpoint, json={"provider": "third_party", "credentials": [url, "fake-secret", "model", api_name]})
            assert response.status_code == 400
        assert not saved
        status = succeeded(client.put(endpoint, json={"provider": "third_party",
                          "credentials": ["https://api.example.test/v1", "fake-secret", "model", "responses"]}))
        assert saved[0][1][1] == "fake-secret"
        assert status == {"third_party": True}
