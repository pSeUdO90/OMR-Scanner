from uuid import uuid4

import pytest
from fastapi.testclient import TestClient as AnonymousClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import AppUser, Subject
from app.permissions import default_permissions, save_role_permissions
from app.question_bank_models import BankQuestion
from app.security import create_session, hash_password
from app.settings_store import get_settings
from app.syllabus_models import Curriculum
from conftest import TestClient

BANK = "/api/question-bank"
SYLLABUS = "/api/syllabus"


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
            ids = [curriculum["id"], other_curriculum["id"]]
            nodes = db.query(SyllabusNode.id).filter(SyllabusNode.curriculum_id.in_(ids)).subquery()
            db.query(BankQuestion).filter(BankQuestion.node_id.in_(nodes.select())).delete(synchronize_session=False)
            db.query(SyllabusNode).filter(SyllabusNode.curriculum_id.in_(ids)).delete(synchronize_session=False)
            db.query(Curriculum).filter(Curriculum.id.in_(ids)).delete(synchronize_session=False)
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
    assert client.delete(url).status_code == 405
    assert client.get(f"{BANK}/9999999").status_code == 404

    reopened = create_engine(engine.url)
    try:
        with Session(reopened) as db:
            row = db.get(BankQuestion, question["id"])
            assert row.node_id == sibling["id"] and row.options == ["One", "Two"]
            assert not row.archived
    finally:
        reopened.dispose()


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
