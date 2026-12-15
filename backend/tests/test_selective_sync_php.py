"""Verify the hosted merge against PHP's real local storage and tagging API."""
import copy
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time
from uuid import uuid4

import httpx
import pytest

from app.online_tagging import sign
from app.security import hash_password


@pytest.fixture
def relay(tmp_path):
    php = shutil.which("php")
    if not php:
        pytest.skip("PHP CLI is needed for hosted sync integration")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        address = f"127.0.0.1:{sock.getsockname()[1]}"
    origin = f"http://{address}"
    secret = "local-disposable-sync-" * 3
    config = tmp_path / "config.php"
    config.write_text(
        f"<?php return ['public_origin'=>'{origin}','publish_secret'=>'{secret}',"
        f"'rate_dir'=>'{tmp_path.as_posix()}/rates','teachers'=>[]];",
        encoding="utf-8",
    )
    web = Path(__file__).resolve().parents[2] / "online-tagging" / "public"
    with (tmp_path / "php.log").open("wb") as log:
        process = subprocess.Popen(
            [php, "-d", f"session.save_path={tmp_path}", "-S", address, "-t", str(web)],
            stdout=log, stderr=log,
            env={**os.environ, "GV_TAG_CONFIG": str(config), "GV_TAG_LOCAL_TEST": "1"},
        )
        try:
            with httpx.Client(base_url=origin, headers={"Origin": origin}, trust_env=False, timeout=5) as client:
                for _ in range(50):
                    if process.poll() is not None:
                        pytest.fail("PHP exited before the integration test started")
                    try:
                        client.get("/publish.php")
                        break
                    except httpx.ConnectError:
                        time.sleep(.1)
                else:
                    pytest.fail("PHP did not start")
                yield client, secret, tmp_path / "storage" / "state.json"
        finally:
            process.terminate()
            process.wait(timeout=10)


def test_selective_sync_preserves_unselected_data_and_online_tags(relay):
    client, secret, state_path = relay
    email = "test@example.com"
    password = "Local-Only-Teacher-Test"
    subjects = [{"id": 1, "name": "Physics", "code": "PHY"}]
    nodes = [{"id": 1, "subject_id": 1, "name": "Energy", "path": "Physics > Energy", "parent_id": None, "level": "chapter"}]
    syllabi = [{"id": 1, "name": "Science", "version": "2026", "nodes": nodes}]
    exams = [{"id": 1, "name": "Test 1", "total_questions": 2, "syllabus_id": 1,
              "assigned_teacher_emails": [email], "subject_maps": [{"subject_id": 1, "start_q": 1, "end_q": 2}]}]
    teachers = {"schema": "gv-omr-teachers-v1", "accounts": [
        {"id": 1, "name": "Teacher", "email": email, "password_hash": hash_password(password),
         "is_active": True, "subject_ids": [1], "exam_ids": [1]},
    ]}
    catalog = {"schema": "gv-omr-online-catalog-v1", "subjects": subjects, "syllabi": syllabi, "exams": exams}

    def publish(payload, expected=200):
        response = client.post("/publish.php", json=sign(payload, secret))
        assert response.status_code == expected, response.text
        return response.json()

    def state():
        return json.loads(state_path.read_text(encoding="utf-8"))

    initial = publish({"action": "publish_catalog", "catalog": catalog, "teacher_sync": teachers})
    assert initial["teachers"] == initial["exams"] == initial["syllabi"] == 1
    login = client.post("/api.php?action=login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    bootstrap = client.get("/api.php?action=bootstrap").json()
    assert "password_hash" not in json.dumps(bootstrap)
    client.headers["X-CSRF-Token"] = bootstrap["csrf"]
    saved = client.post("/api.php?action=save", json={
        "exam_id": 1, "syllabus_id": 1, "catalog_version": initial["version"],
        "submission_id": "23456789-1234-1234-1234-123456789012", "expected_revision": 0,
        "questions": [{"question_no": 1, "concept_ids": [1], "primary_concept_id": 1}],
    })
    assert saved.status_code == 200, saved.text
    before = state()

    exam_update = {"action": "publish_components", "components": ["exams"], "catalog": {
        "schema": catalog["schema"], "subjects": subjects,
        "exams": [exams[0], {**exams[0], "id": 2, "name": "Test 2"}],
    }}
    assert publish(exam_update)["exams"] == 2
    after_exams = state()
    assert after_exams["catalog"]["syllabi"] == syllabi
    assert after_exams["teachers"] == before["teachers"]
    assert after_exams["records"] == before["records"]
    # Exam-only updates can allot new exams to an account already synced online.
    bootstrap = client.get("/api.php?action=bootstrap").json()
    assert [exam["id"] for exam in bootstrap["catalog"]["exams"]] == [1, 2]

    syllabus_update = {"action": "publish_components", "components": ["syllabus"], "catalog": {
        "schema": catalog["schema"], "subjects": subjects,
        "syllabi": [{**syllabi[0], "name": "Updated Science"}],
    }}
    assert publish(syllabus_update)["syllabi"] == 1
    after_syllabus = state()
    assert after_syllabus["catalog"]["exams"] == after_exams["catalog"]["exams"]
    assert after_syllabus["teachers"] == before["teachers"]
    remove_syllabus = {**syllabus_update, "catalog": {**syllabus_update["catalog"], "syllabi": []}}
    assert publish(remove_syllabus, 409)["code"] == "exams_required"
    missing_syllabus = copy.deepcopy(exam_update)
    missing_syllabus["catalog"]["exams"][0]["syllabus_id"] = 100
    assert publish(missing_syllabus, 409)["code"] == "syllabus_required"
    assert state() == after_syllabus

    teacher_update = copy.deepcopy(teachers)
    teacher_update["accounts"][0]["is_active"] = False
    result = publish({"action": "publish_components", "components": ["teachers"], "teacher_sync": teacher_update})
    after_teachers = state()
    assert result["teachers"] == 1 and "exams" not in result and "syllabi" not in result
    assert after_teachers["catalog"] == after_syllabus["catalog"]
    assert after_teachers["records"] == before["records"] and after_teachers["receipts"] == before["receipts"]
    assert client.get("/api.php?action=bootstrap").status_code == 401

    # An older desktop sending just metadata cannot overwrite synced accounts.
    legacy = publish({"action": "publish_catalog", "catalog": catalog})
    assert set(legacy["components"]) == {"exams", "syllabus"}
    assert state()["teachers"] == after_teachers["teachers"]


def test_online_tags_round_trip_to_gvomr(relay, monkeypatch):
    from app import online_tag_pull, online_tagging
    from app.database import SessionLocal
    from test_exam_teacher_allotment import fixture

    host, secret, state_path = relay
    desktop, body, _, email = fixture()
    exam = desktop.post("/api/exams", json=body)
    assert exam.status_code == 200, exam.text
    eid, cid = exam.json()["id"], body["syllabus_id"]
    qmapping = f"/api/exams/{eid}/question-mapping"
    review = f"/api/online-tagging/review/{eid}"
    pull = "/api/online-tagging/pull"
    subject_id = body["subject_maps"][0]["subject_id"]

    def node(name, parent=None):
        response = desktop.post(f"/api/syllabus/curricula/{cid}/nodes",
                                json={"subject_id": subject_id, "name": name, "parent_id": parent})
        assert response.status_code == 200, response.text
        return response.json()["id"]

    a = node("Motion")
    b = node("Velocity", a)
    c = node("Instantaneous velocity", b)
    saved = desktop.put(qmapping, json={"curriculum_id": cid, "expected_revision": 0, "questions": [
        {"question_no": 1, "note": "Local note", "difficulty": "hard"},
        {"question_no": 2, "concept_ids": [b], "note": "Keep local metadata"},
    ]})
    assert saved.status_code == 200, saved.text

    with SessionLocal() as db:
        catalog = online_tagging.build_catalog(db)
        accounts = online_tagging.build_teacher_accounts(db)
    def publish(payload, expected=200):
        response = host.post("/publish.php", json=sign(payload, secret))
        assert response.status_code == expected, response.text
        return response.json()

    version = publish({"action": "publish_catalog", "catalog": catalog,
                       "teacher_sync": {"schema": "gv-omr-teachers-v1", "accounts": accounts}})["version"]
    assert host.post("/api.php?action=login", json={"email": email, "password": "test-password"}).status_code == 200
    host.headers["X-CSRF-Token"] = host.get("/api.php?action=bootstrap").json()["csrf"]
    assert host.post("/publish.php", json=sign({"action": "tag_revision_index"}, "wrong")).status_code == 401
    rev = 0

    def submit(*rows):
        nonlocal rev
        response = host.post("/api.php?action=save", json={
            "exam_id": eid, "syllabus_id": cid, "catalog_version": version, "expected_revision": rev,
            "submission_id": str(uuid4()), "questions": rows,
        })
        assert response.status_code == 200, response.text
        rev = response.json()["revision"]

    requests = []
    def transport(unused, config, payload):
        requests.append(payload["action"])
        return publish(payload)
    settings = {"url": "https://omr.jeeneetprep.in/publish.php", "publish_secret": secret}
    test_settings = {"url": "https://omrtest.jeeneetprep.in/publish.php", "publish_secret": secret}
    monkeypatch.setattr(online_tagging, "read_config", lambda site="production": test_settings if site=="test" else settings)
    monkeypatch.setattr(online_tagging, "request_tags", transport)

    submit({"question_no": 1, "concept_ids": [c], "primary_concept_id": c},
           {"question_no": 2, "concept_ids": [a], "primary_concept_id": a})
    before_host = state_path.read_bytes()
    before_local = desktop.get(qmapping).json()
    before_status = desktop.get(pull + "/status").json()
    preview = desktop.post("/api/online-tagging/test/preview", json={})
    assert preview.status_code == 200, preview.text
    assert preview.json() == {"records": 1, "tagged": 2, "suggestions": 0}
    assert desktop.get(qmapping).json() == before_local
    assert state_path.read_bytes() == before_host
    assert desktop.get(pull + "/status").json() == before_status
    requests.clear()
    # This is the same entry point as the unattended two-minute check.
    assert online_tag_pull.pull_once()["applied"] == 1
    assert state_path.read_bytes() == before_host
    mapping = desktop.get(qmapping).json()
    assert mapping["revision"] == 2
    assert mapping["questions"][0]["concept_ids"] == [c] and mapping["questions"][0]["note"] == "Local note"
    assert mapping["questions"][0]["difficulty"] == "hard"
    assert mapping["questions"][1]["concept_ids"] == [b]
    assert desktop.get(qmapping + "/history").json()[0]["source"] == "online_auto"
    assert desktop.get(pull + "/status").json()["interval_seconds"] == 120
    assert desktop.post(pull, json={}).json()["applied"] == 0
    assert requests == ["tag_revision_index", "pull_tag_record", "tag_revision_index"]

    pending = desktop.get(review).json()["rows"]
    assert len(pending) == 1 and pending[0]["question_no"] == 2
    decision = {"decision": "apply", "expected_revision": 2, "fingerprint": pending[0]["fingerprint"]}
    assert desktop.post(f"{review}/{cid}/2", json={**decision, "expected_revision": 1}).status_code == 409
    assert desktop.post(f"{review}/{cid}/2", json=decision).status_code == 200
    assert desktop.get(qmapping).json()["questions"][1]["note"] == "Keep local metadata"
    assert desktop.get(qmapping + "/history").json()[0]["source"] == "online_review"

    submit({"question_no": 2, "concept_ids": [], "suggestion": "Motion > Average speed"})
    assert desktop.post(pull, json={}).json()["applied"] == 0
    pending = desktop.get(review).json()["rows"][0]
    assert pending["suggestion"] == "Motion > Average speed"
    assert desktop.post(f"{review}/{cid}/2", json={**decision, "expected_revision": 3}).status_code == 409
    decision.update(fingerprint=pending["fingerprint"], expected_revision=3)
    assert desktop.post(f"{review}/{cid}/2", json=decision).status_code == 409
    assert desktop.post(f"{review}/{cid}/2", json={**decision, "decision": "keep"}).status_code == 200
    assert desktop.post(pull, json={}).json()["applied"] == 0
    assert desktop.get(review).json()["rows"] == []

    # A later online edit never overwrites an earlier import.
    submit({"question_no": 1, "concept_ids": [b], "primary_concept_id": b})
    assert desktop.post(pull, json={}).json()["applied"] == 0
    assert desktop.get(review).json()["rows"][0]["question_no"] == 1
    assert desktop.get(qmapping).json()["questions"][0]["concept_ids"] == [c]

    # When paused, only the manual button contacts the site.
    from threading import Event
    settings["auto_pull"] = False
    count = len(requests)
    assert online_tag_pull.pull_once(stop=Event()) is None
    assert len(requests) == count
    assert desktop.post(pull, json={}).status_code == 200
    assert desktop.delete(f"/api/exams/{eid}").status_code == 200
