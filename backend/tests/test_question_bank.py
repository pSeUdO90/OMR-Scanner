from uuid import uuid4

import pytest
from fastapi.testclient import TestClient as AnonymousClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import AppUser, Subject
from app.permissions import default_permissions, save_role_permissions
from app.question_bank_models import BankQuestion, QuestionTagRequest
from app.security import create_session, hash_password
from app.settings_store import get_settings
from app.syllabus_models import Curriculum
from conftest import TestClient

BANK = "/api/question-bank"
SYLLABUS = "/api/syllabus"
TAGGING = "/api/question-tagging"


def succeeded(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def add_node(client, curriculum, subject, name, parent=None):
    return succeeded(client.post(f"{SYLLABUS}/curricula/{curriculum['id']}/nodes", json={
        "subject_id": subject["id"], "name": name, "parent_id": parent["id"] if parent else None,
    }))


@pytest.fixture
def library():
    client = TestClient(app)
    name = "Bank QA " + uuid4().hex[:8]
    curriculum = succeeded(client.post(f"{SYLLABUS}/curricula", json={"name": name, "version": "2026"}))
    other_curriculum = succeeded(client.post(f"{SYLLABUS}/curricula", json={"name": name, "version": "2027"}))
    subject = succeeded(client.post("/api/subjects", json={"name": f"{name} Physics", "code": "PHY"}))
    other_subject = succeeded(client.post("/api/subjects", json={"name": f"{name} Biology", "code": "BIO"}))
    chapter = add_node(client, curriculum, subject, "Mechanics")
    topic = add_node(client, curriculum, subject, "Force", chapter)
    subtopic = add_node(client, curriculum, subject, "Inertia", topic)
    sibling = add_node(client, curriculum, subject, "Momentum", topic)
    leaf_topic = add_node(client, curriculum, subject, "Work", chapter)
    other_chapter = add_node(client, curriculum, other_subject, "Plants")
    other_version_chapter = add_node(client, other_curriculum, subject, "Mechanics")
    try:
        yield (client, curriculum, other_curriculum, subject, other_subject, chapter, topic,
               subtopic, sibling, leaf_topic, other_chapter, other_version_chapter)
    finally:
        from app.syllabus_models import SyllabusNode

        with SessionLocal() as db:
            from app.models import UserSession
            ids = [curriculum["id"], other_curriculum["id"]]
            db.query(QuestionTagRequest).filter(QuestionTagRequest.curriculum_id.in_(ids)).delete(synchronize_session=False)
            nodes = db.query(SyllabusNode.id).filter(SyllabusNode.curriculum_id.in_(ids)).subquery()
            db.query(BankQuestion).filter(BankQuestion.node_id.in_(nodes.select())).delete(synchronize_session=False)
            db.query(SyllabusNode).filter(SyllabusNode.curriculum_id.in_(ids)).delete(synchronize_session=False)
            db.query(Curriculum).filter(Curriculum.id.in_(ids)).delete(synchronize_session=False)
            db.query(AppUser).filter(AppUser.teacher_subject_id.in_([subject["id"], other_subject["id"]])).update(
                {AppUser.teacher_subject_id: None}, synchronize_session=False
            )
            db.query(Subject).filter(Subject.id.in_([subject["id"], other_subject["id"]])).delete(synchronize_session=False)
            db.commit()


def payload(node, **overrides):
    return {
        "node_id": node["id"],
        "prompt": "  Quel est l'effet sur l'ÉNERGIE ?  ",
        "options": ["  Hausse  ", "Baisse", "Ni l'un ni l'autre", "Aucun changement"],
        "correct_option": 1,
        "explanation": "Le résultat contient les symboles 100% et _.",
        "difficulty": "medium",
        **overrides,
    }


def create(client, node, **overrides):
    return succeeded(client.post(BANK, json=payload(node, **overrides)), 201)


def list_bank(client, **params):
    return succeeded(client.get(BANK, params=params))


def test_bank_lifecycle_keeps_one_durable_row_and_parent_path(library):
    client, curriculum, _, subject, _, chapter, topic, subtopic, sibling, *_ = library
    question = create(client, subtopic)
    url = f"{BANK}/{question['id']}"
    assert question["prompt"] == "Quel est l'effet sur l'ÉNERGIE ?"
    assert question["options"][0] == "Hausse"
    assert question["correct_option"] == 1
    assert question["taxonomy"] == {
        "curriculum": {"id": curriculum["id"], "name": curriculum["name"]},
        "class_name": "",
        "version": "2026",
        "subject": {"id": subject["id"], "name": subject["name"]},
        "chapter": {"id": chapter["id"], "name": chapter["name"]},
        "topic": {"id": topic["id"], "name": topic["name"]},
        "subtopic": {"id": subtopic["id"], "name": subtopic["name"]},
        "archived": False,
    }
    assert succeeded(client.get(url)) == question
    updated = succeeded(client.put(url, json=payload(sibling, options=["One", "Two"], correct_option=0,
                                                      explanation="", difficulty=None)))
    assert updated["taxonomy"]["subtopic"]["id"] == sibling["id"]
    assert updated["explanation"] is None and updated["difficulty"] is None
    assert updated["created_at"] == question["created_at"]
    assert updated["updated_at"] >= question["updated_at"]
    assert succeeded(client.put(f"{url}/archive", json={"archived": True}))["archived"]
    assert list_bank(client, curriculum_id=curriculum["id"])["total"] == 0
    assert list_bank(client, curriculum_id=curriculum["id"], status="archived")["items"][0]["id"] == question["id"]
    assert list_bank(client, curriculum_id=curriculum["id"], status="all")["total"] == 1
    assert succeeded(client.get(url))["archived"]
    assert not succeeded(client.put(f"{url}/archive", json={"archived": False}))["archived"]
    assert client.get(f"{BANK}/9999999").status_code == 404

    reopened = create_engine(engine.url)
    try:
        with Session(reopened) as db:
            row = db.get(BankQuestion, question["id"])
            assert row.node_id == sibling["id"] and row.options == ["One", "Two"]
            assert not row.archived
    finally:
        reopened.dispose()
    assert client.delete(url).status_code == 204
    assert client.get(url).status_code == 404


def test_filters_roll_up_actual_lineage_and_search_literal_unicode(library):
    client, c, other_version, subject, other_subject, chapter, topic, subtopic, sibling, leaf_topic, other_chapter, other_version_chapter = library
    first = create(client, subtopic)
    second = create(client, sibling, prompt="A different concept", options=["Same", "Différent"],
                    explanation="télescope", difficulty="hard")
    at_topic = create(client, leaf_topic, difficulty=None)
    at_chapter = create(client, other_chapter)
    other = create(client, other_version_chapter)

    def ids(**params):
        return {q["id"] for q in list_bank(client, **params)["items"]}

    assert ids(curriculum_id=c["id"]) == {first["id"], second["id"], at_topic["id"], at_chapter["id"]}
    assert ids(curriculum_id=other_version["id"]) == {other["id"]}
    assert ids(curriculum_id=c["id"], subject_id=subject["id"]) == {first["id"], second["id"], at_topic["id"]}
    assert ids(curriculum_id=c["id"], subject_id=other_subject["id"]) == {at_chapter["id"]}
    assert ids(chapter_id=chapter["id"]) == {first["id"], second["id"], at_topic["id"]}
    assert ids(topic_id=topic["id"]) == {first["id"], second["id"]}
    assert ids(chapter_id=other_chapter["id"]) == {at_chapter["id"]}
    assert ids(topic_id=leaf_topic["id"]) == {at_topic["id"]}
    assert ids(subtopic_id=subtopic["id"]) == {first["id"]}
    assert not ids(chapter_id=other_chapter["id"], subtopic_id=subtopic["id"])
    assert not ids(subtopic_id=chapter["id"])
    assert ids(curriculum_id=c["id"], q="énergie 100% _") == {first["id"], at_topic["id"], at_chapter["id"]}
    assert ids(curriculum_id=c["id"], q="TÉLESCOPE DIFFÉRENT") == {second["id"]}
    assert not ids(curriculum_id=c["id"], q="eleph%nt")
    assert ids(curriculum_id=c["id"], difficulty="unspecified") == {at_topic["id"]}
    assert ids(curriculum_id=c["id"], difficulty="hard") == {second["id"]}
    page = list_bank(client, curriculum_id=c["id"], limit=1, offset=1)
    assert page["total"] == 4 and [q["id"] for q in page["items"]] == [at_topic["id"]]


@pytest.mark.parametrize("overrides", [
    {"node_id": True}, {"node_id": 9999999}, {"node_id": 2**63}, {"prompt": " \n "}, {"prompt": "x" * 8001},
    {"options": ["one"]}, {"options": list("1234567")},
    {"options": ["one", " "]}, {"options": ["Baisse", " baisse "]},
    {"options": ["one", "two"], "correct_option": 2}, {"correct_option": True},
    {"difficulty": "advanced"}, {"archived": True},
])
def test_validation_rejects_bad_writes_atomically(library, overrides):
    client, curriculum, *_, subtopic, sibling, leaf_topic, other_chapter, other_version_chapter = library
    question = create(client, subtopic)
    url = f"{BANK}/{question['id']}"
    for result in (client.post(BANK, json=payload(subtopic, **overrides)),
                   client.put(url, json=payload(subtopic, **overrides))):
        assert result.status_code in (400, 422), result.text
    assert succeeded(client.get(url)) == question
    assert list_bank(client, curriculum_id=curriculum["id"])["total"] == 1


def test_taxonomy_changes_preserve_existing_questions_and_block_deletion(library):
    client, curriculum, other_curriculum, subject, _, chapter, topic, subtopic, sibling, leaf_topic, *_ = library
    for parent in (chapter, topic):
        assert client.post(BANK, json=payload(parent)).status_code == 400
    existing = create(client, leaf_topic)
    descendant = add_node(client, curriculum, subject, "Energy", leaf_topic)
    assert client.post(BANK, json=payload(leaf_topic)).status_code == 400
    url = f"{BANK}/{existing['id']}"
    succeeded(client.put(url, json=payload(leaf_topic, prompt="Retain existing filing")))
    sub_question = create(client, subtopic)
    succeeded(client.put(f"{SYLLABUS}/nodes/{topic['id']}", json={
        "name": topic["name"], "description": "", "archived": True,
    }))
    assert client.post(BANK, json=payload(sibling)).status_code == 409
    assert client.put(url, json=payload(sibling)).status_code == 409
    assert succeeded(client.get(f"{BANK}/{sub_question['id']}"))["taxonomy"]["archived"]
    assert list_bank(client, chapter_id=chapter["id"])["total"] == 2
    assert create(client, descendant)["taxonomy"]["subtopic"]["id"] == descendant["id"]

    syllabus_url = f"{SYLLABUS}/curricula/{curriculum['id']}"
    succeeded(client.put(syllabus_url, json={k: v for k, v in {**curriculum, "archived": True}.items() if k != "id"}))
    assert client.post(BANK, json=payload(descendant)).status_code == 409
    assert succeeded(client.put(url, json=payload(leaf_topic)))["taxonomy"]["archived"]
    for question in list_bank(client, curriculum_id=curriculum["id"])["items"]:
        succeeded(client.put(f"{BANK}/{question['id']}/archive", json={"archived": True}))
    usage = succeeded(client.get(f"{syllabus_url}/usage"))
    assert not usage["can_delete"] and "Question Bank" in usage["reason"]
    assert client.delete(syllabus_url).status_code == 409
    assert client.delete(f"/api/subjects/{subject['id']}").status_code == 409
    assert succeeded(client.delete(f"{SYLLABUS}/curricula/{other_curriculum['id']}"))["ok"]


def test_archived_children_do_not_prevent_filing_at_a_leaf_in_active_syllabus(library):
    client, _, _, _, _, _, topic, subtopic, sibling, *_ = library
    for child in (subtopic, sibling):
        succeeded(client.put(f"{SYLLABUS}/nodes/{child['id']}", json={
            "name": child["name"], "description": "", "archived": True,
        }))
    filed = create(client, topic)
    assert filed["taxonomy"]["topic"]["id"] == topic["id"]
    assert filed["taxonomy"]["subtopic"] is None
    assert not filed["taxonomy"]["archived"]


def test_bank_uses_exams_view_and_edit_not_subjects_permissions(library):
    client, *_, subtopic, sibling, leaf_topic, other_chapter, other_version_chapter = library
    question = create(client, subtopic)
    url = f"{BANK}/{question['id']}"
    with AnonymousClient(app) as anon:
        assert anon.get(BANK).status_code == 401
        assert anon.get(url).status_code == 401
        assert anon.post(BANK, json=payload(subtopic)).status_code == 401
    with SessionLocal() as db:
        original_permissions = get_settings(db).role_permissions_json
        user = AppUser(username="bank-" + uuid4().hex, password_hash=hash_password("test123"),
                       display_name="Bank QA", role="user", is_active=True)
        db.add(user)
        db.commit()
        token = create_session(db, user)
        uid = user.id

    def configure(exams, subjects):
        permissions = default_permissions()
        permissions["user"].update(exams=exams, subjects=subjects)
        with SessionLocal() as db:
            save_role_permissions(db, permissions)

    try:
        with AnonymousClient(app, headers={"Authorization": f"Bearer {token}"}) as staff:
            configure([], ["view", "edit", "delete"])
            assert staff.get(BANK).status_code == 403
            assert staff.get(url).status_code == 403
            assert staff.post(BANK, json=payload(subtopic)).status_code == 403
            configure(["view", "delete"], [])
            assert staff.get(BANK).status_code == 200 and staff.get(url).status_code == 200
            assert staff.get(f"{SYLLABUS}/curricula").status_code == 200
            assert staff.get("/api/subjects").status_code == 200
            assert staff.post(BANK, json=payload(subtopic)).status_code == 403
            assert staff.put(url, json=payload(sibling)).status_code == 403
            assert staff.put(f"{url}/archive", json={"archived": True}).status_code == 403
            configure(["view", "edit"], [])
            create(staff, subtopic)
            succeeded(staff.put(url, json=payload(sibling)))
            assert succeeded(staff.put(f"{url}/archive", json={"archived": True}))["archived"]
    finally:
        with SessionLocal() as db:
            from app.models import UserSession

            get_settings(db).role_permissions_json = original_permissions
            db.query(UserSession).filter_by(user_id=uid).delete()
            db.delete(db.get(AppUser, uid))
            db.commit()


def test_bank_table_adds_to_existing_schema_without_rewriting_syllabus(tmp_path):
    existing = create_engine(f"sqlite:///{tmp_path / 'existing.db'}")
    try:
        Base.metadata.create_all(existing, tables=[
            table for table in Base.metadata.sorted_tables if table is not BankQuestion.__table__
        ])
        with Session(existing) as db:
            c = Curriculum(name="Existing syllabus", class_name="12", version="2025", identity_key="existing")
            db.add(c)
            db.commit()
            cid = c.id
        assert not inspect(existing).has_table(BankQuestion.__tablename__)
        Base.metadata.create_all(existing, checkfirst=True)
        assert inspect(existing).has_table(BankQuestion.__tablename__)
        with Session(existing) as db:
            assert db.get(Curriculum, cid).name == "Existing syllabus"
            assert db.query(BankQuestion).count() == 0
    finally:
        existing.dispose()


@pytest.fixture
def teacher_account(library):
    admin, *_, = library
    accounts = []

    def create_account(subject, role="teacher"):
        details = {"username": "tagger-" + uuid4().hex, "password": "start1234", "role": role}
        if role == "teacher":
            details["teacher_subject_id"] = subject["id"]
        row = succeeded(admin.post("/api/users", json=details))
        accounts.append(row["id"])
        client = AnonymousClient(app)
        login = succeeded(client.post("/api/auth/login", json={"username": row["username"], "password": details["password"]}))
        client.headers.update({"Authorization": f"Bearer {login['token']}"})
        if role == "teacher":
            assert login["user"]["teacher_subject_name"] == subject["name"]
            assert login["user"]["permissions"] == {"question_bank": ["view", "tag"]}
            assert login["user"]["must_change_password"]
            assert client.get(BANK).status_code == 403
            succeeded(client.put("/api/auth/password", json={
                "current_password": details["password"], "new_password": "updated1234",
            }))
        return client, row

    yield create_account
    for user_id in accounts:
        with SessionLocal() as db:
            from app.models import UserSession
            db.query(UserSession).filter_by(user_id=user_id).delete(synchronize_session=False)
            db.commit()
        succeeded(admin.delete(f"/api/users/{user_id}"))


def test_teacher_assignment_limits_access_and_can_be_changed(library, teacher_account):
    admin, curriculum, _, subject, other_subject, *_, subtopic, sibling, _, other_chapter, other_version_chapter = library
    teacher, row = teacher_account(subject)
    invalid = {"username": "invalid-" + uuid4().hex, "password": "teacher123", "role": "teacher"}
    assert admin.post("/api/users", json=invalid).status_code == 400
    assert admin.post("/api/users", json={**invalid, "teacher_subject_id": 2**63 - 1}).status_code == 400
    assert teacher.get("/api/users").status_code == 403
    assert teacher.get("/api/students").status_code == 403
    assert teacher.get("/api/settings").status_code == 403
    assert teacher.get("/api/exams").status_code == 403
    assert teacher.get("/api/subjects").status_code == 403
    assert teacher.get(f"{SYLLABUS}/curricula").status_code == 403
    assert teacher.post(f"{SYLLABUS}/curricula/{curriculum['id']}/nodes", json={
        "subject_id": subject["id"], "name": "Direct write",
    }).status_code == 403
    assert teacher.post(BANK, json=payload(subtopic)).status_code == 403
    question = create(admin, subtopic)
    other_question = create(admin, other_chapter)
    assert [item["id"] for item in list_bank(teacher)["items"]] == [question["id"]]
    assert list_bank(teacher, subject_id=other_subject["id"])["total"] == 0
    assert teacher.get(f"{BANK}/{other_question['id']}").status_code == 404
    assert teacher.put(f"{BANK}/{question['id']}", json=payload(sibling)).status_code == 403
    assert teacher.put(f"{BANK}/{question['id']}/archive", json={"archived": True}).status_code == 403
    assert succeeded(teacher.get(f"{TAGGING}/catalog"))["subjects"] == [{"id": subject["id"], "name": subject["name"]}]
    nodes = succeeded(teacher.get(f"{TAGGING}/catalog/{curriculum['id']}"))
    assert nodes and {node["subject_id"] for node in nodes} == {subject["id"]}

    tag_url = f"{TAGGING}/questions/{question['id']}"
    for bad in (other_chapter, other_version_chapter):
        assert teacher.put(tag_url, json={"expected_node_id": subtopic["id"], "node_id": bad["id"]}).status_code == 400
    tagged = succeeded(teacher.put(tag_url, json={"expected_node_id": subtopic["id"], "node_id": sibling["id"]}))
    assert tagged["taxonomy"]["subtopic"]["id"] == sibling["id"]
    assert tagged["prompt"] == question["prompt"] and tagged["options"] == question["options"]
    assert teacher.put(tag_url, json={"expected_node_id": subtopic["id"], "node_id": sibling["id"]}).status_code == 409

    updated = succeeded(admin.put(f"/api/users/{row['id']}", json={
        "username": row["username"], "role": "teacher", "teacher_subject_id": other_subject["id"],
    }))
    assert updated["teacher_subject_name"] == other_subject["name"]
    assert teacher.get(BANK).status_code == 401
    login = succeeded(teacher.post("/api/auth/login", json={"username": row["username"], "password": "updated1234"}))
    teacher.headers.update({"Authorization": f"Bearer {login['token']}"})
    assert [item["id"] for item in list_bank(teacher)["items"]] == [other_question["id"]]


@pytest.mark.parametrize("level", ["chapter", "topic", "subtopic"])
def test_syllabus_request_applies_only_after_admin_approval(library, teacher_account, level):
    admin, curriculum, _, subject, _, chapter, topic, subtopic, *_ = library
    teacher, _ = teacher_account(subject)
    another, _ = teacher_account(subject)
    staff, _ = teacher_account(subject, role="user")
    question = create(admin, subtopic)
    name = f"New {level}"
    parent = {"chapter": None, "topic": chapter["id"], "subtopic": topic["id"]}[level]
    body = {"expected_node_id": subtopic["id"], "level": level, "parent_id": parent, "name": name}
    request_route = f"{TAGGING}/questions/{question['id']}/requests"
    requested = succeeded(teacher.post(request_route, json=body), 201)
    assert requested["status"] == "pending" and requested["approved_node_id"] is None
    assert teacher.post(request_route, json=body).status_code == 409
    assert not any(n["name"] == name for n in succeeded(admin.get(f"{SYLLABUS}/curricula/{curriculum['id']}/nodes")))
    assert succeeded(teacher.get(f"{BANK}/{question['id']}"))["node_id"] == subtopic["id"]
    assert succeeded(another.get(f"{TAGGING}/requests"))["total"] == 0
    assert staff.get(f"{TAGGING}/requests").status_code == 403
    review_url = f"{TAGGING}/requests/{requested['id']}"
    assert teacher.put(review_url, json={"decision": "approved"}).status_code == 403
    assert staff.put(review_url, json={"decision": "approved"}).status_code == 403

    approved = succeeded(admin.put(review_url, json={"decision": "approved", "note": "Matches our syllabus."}))
    assert approved["status"] == "approved"
    assert approved["review_note"] == "Matches our syllabus."
    current = succeeded(teacher.get(f"{BANK}/{question['id']}"))
    assert current["node_id"] == approved["approved_node_id"]
    assert current["taxonomy"][level]["name"] == name
    assert current["correct_option"] == question["correct_option"]
    assert succeeded(teacher.get(f"{TAGGING}/requests", params={"status": "approved"}))["items"] == [approved]
    assert admin.put(review_url, json={"decision": "rejected"}).status_code == 409


def test_stale_proposals_are_not_applied_and_can_be_rejected(library, teacher_account):
    admin, curriculum, _, subject, _, _, topic, subtopic, sibling, _, other_chapter, _ = library
    teacher, _ = teacher_account(subject)
    question = create(admin, subtopic)
    tag_url = f"{TAGGING}/questions/{question['id']}"
    body = {"expected_node_id": subtopic["id"], "level": "subtopic", "name": "Stale request"}
    assert teacher.post(f"{tag_url}/requests", json={**body, "parent_id": other_chapter["id"]}).status_code == 400
    proposal = succeeded(teacher.post(f"{tag_url}/requests", json={**body, "parent_id": topic["id"]}), 201)
    succeeded(teacher.put(tag_url, json={"expected_node_id": subtopic["id"], "node_id": sibling["id"]}))
    review_url = f"{TAGGING}/requests/{proposal['id']}"
    assert admin.put(review_url, json={"decision": "approved"}).status_code == 409
    rejected = succeeded(admin.put(review_url, json={"decision": "rejected", "note": "Already refiled."}))
    assert rejected["status"] == "rejected"
    assert succeeded(teacher.get(f"{BANK}/{question['id']}"))["node_id"] == sibling["id"]
    assert not any(n["name"] == body["name"] for n in succeeded(admin.get(f"{SYLLABUS}/curricula/{curriculum['id']}/nodes")))


def test_teacher_scope_migrates_existing_accounts_without_rewriting(tmp_path, monkeypatch):
    from app import main

    existing = create_engine(f"sqlite:///{tmp_path / 'old-accounts.db'}")
    try:
        with existing.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE app_users (id INTEGER PRIMARY KEY, username TEXT, role TEXT)")
            conn.exec_driver_sql("INSERT INTO app_users VALUES (1, 'old-admin', 'admin'), (2, 'old-user', 'user')")
        monkeypatch.setattr(main, "engine", existing)
        main._ensure_columns()
        main._ensure_columns()  # repeat startup
        with existing.connect() as conn:
            accounts = conn.exec_driver_sql("SELECT id, username, role, teacher_subject_id FROM app_users ORDER BY id").all()
        assert accounts == [(1, "old-admin", "admin", None), (2, "old-user", "user", None)]
    finally:
        existing.dispose()
