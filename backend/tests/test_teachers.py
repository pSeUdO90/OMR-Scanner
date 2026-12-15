import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient as RawClient

from app.database import SessionLocal
from app.main import app
from app.models import Exam
from app.permissions import default_permissions
from app.settings_store import get_settings
from app.teacher_models import assigned_teachers_for_exam, teacher_assignments_reference
from conftest import TestClient

TEACHERS = "/api/teachers"


@pytest.fixture
def admin():
    return TestClient(app)


@pytest.fixture
def classes(admin):
    def create_class():
        response = admin.post("/api/classes", json={"name": f"Faculty test {uuid4().hex[:8]}"})
        assert response.status_code == 200, response.text
        group = response.json()
        group["sections"] = {}
        for section in ("A", "B"):
            response = admin.post(f"/api/classes/{group['id']}/sections", json={"name": section})
            assert response.status_code == 200, response.text
            group["sections"][section] = response.json()["id"]
        return group

    return create_class(), create_class()


def create_teacher(admin, name, assignments=(), staff_code=None):
    response = admin.post(TEACHERS, json={"email":"staff@example.org","phone":"9876543210","name": name, "staff_code": staff_code, "assignments": list(assignments)})
    assert response.status_code == 201, response.text
    return response.json()


def assignment(group, section=None):
    return {"class_id": group["id"], "section_id": group["sections"][section] if section else None}


def test_teacher_directory_create_update_deactivate_and_reactivate(admin, classes):
    first, second = classes
    staff_code = f"STAFF-{uuid4().hex[:8]}"
    teacher = create_teacher(
        admin, "  Asha   Patel ", [assignment(first), assignment(first, "B"), assignment(second, "A")], f" {staff_code} ",
    )
    assert teacher == {
        "id": teacher["id"],
        "name": "Asha Patel",
        "staff_code": staff_code,
        "is_active": True,
        "subject_id":None,"subject_name":"","phone":"9876543210","email":"staff@example.org","user_id":None,"username":"","login_active":False,"must_change_password":False,
        "assignments": [
            {"class_id": first["id"], "class_name": first["name"], "section_id": None, "section_name": None},
            {"class_id": first["id"], "class_name": first["name"], "section_id": first["sections"]["B"], "section_name": "B"},
            {"class_id": second["id"], "class_name": second["name"], "section_id": second["sections"]["A"], "section_name": "A"},
        ],
    }

    path = f"{TEACHERS}/{teacher['id']}"
    deactivated = admin.put(f"{path}/status", json={"is_active": False})
    assert deactivated.status_code == 200, deactivated.text
    assert deactivated.json() == {**teacher, "is_active": False}
    assert deactivated.json() in admin.get(TEACHERS).json()
    assert admin.delete(path).status_code == 405

    updated = admin.put(path, json={
        "name": "Asha Rao", "email":"staff@example.org","phone":"9876543210",
        "staff_code": " ",
        "assignments": [assignment(first, "B"), assignment(second)],
    })
    assert updated.status_code == 200, updated.text
    teacher = updated.json()
    assert teacher["name"] == "Asha Rao"
    assert teacher["staff_code"] is None
    assert teacher["is_active"] is False
    assert {(item["class_id"], item["section_id"]) for item in teacher["assignments"]} == {
        (first["id"], first["sections"]["B"]), (second["id"], None),
    }

    reactivated = admin.put(f"{path}/status", json={"is_active": True})
    assert reactivated.status_code == 200, reactivated.text
    assert reactivated.json() == {**teacher, "is_active": True}


def test_teacher_input_validation_and_failed_edit_keeps_record(admin, classes):
    first, second = classes
    code = f"staff-{uuid4().hex[:8]}"
    teacher = create_teacher(admin, "Neha", [assignment(first, "A")], code)
    path = f"{TEACHERS}/{teacher['id']}"
    for fields, expected in [
        ({"name": "   "}, 422),
        ({"name": "a" * 161}, 422),
        ({"staff_code": "x" * 41}, 422),
        ({"staff_code": f"  {code.upper()}  "}, 409),
        ({"assignments": [{"class_id": 0}]}, 422),
        ({"assignments": [{"class_id": True}]}, 422),
        ({"assignments": [{"class_id": 1 << 64}]}, 422),
        ({"assignments": [{"class_id": 1 << 62}]}, 400),
        ({"assignments": [{"class_id": first["id"], "section_id": 1 << 62}]}, 400),
        ({"assignments": [{"class_id": first["id"], "section_id": second["sections"]["A"]}]}, 400),
        ({"assignments": [assignment(first), assignment(first)]}, 400),
        ({"assignments": [assignment(first, "A"), assignment(first, "A")]}, 400),
        ({"user_id": 1}, 422),
    ]:
        response = admin.post(TEACHERS, json={"email":"staff@example.org","phone":"9876543210","name": "Other Teacher", **fields})
        assert response.status_code == expected, response.text
    assert admin.put(f"{path}/status", json={"is_active": "false"}).status_code == 422
    assert admin.put(f"{TEACHERS}/{1 << 62}", json={"email":"staff@example.org","phone":"9876543210","name": "Missing"}).status_code == 404
    assert admin.put(f"{TEACHERS}/{1 << 62}/status", json={"is_active": False}).status_code == 404
    response = admin.put(path, json={"email":"staff@example.org","phone":"9876543210","name": "Changed", "assignments": [
        {"class_id": first["id"], "section_id": second["sections"]["B"]},
    ]})
    assert response.status_code == 400
    assert teacher in admin.get(TEACHERS).json()


def test_exam_teacher_matching_and_reference_helper(admin, classes):
    first, second = classes
    whole_class = create_teacher(admin, "Whole class", [assignment(first), assignment(first, "A"), assignment(second, "A")])
    section_a = create_teacher(admin, "A only", [assignment(first, "A")])
    section_b = create_teacher(admin, "B only", [assignment(first, "B")])
    other_a = create_teacher(admin, "Different class A", [assignment(second, "A")])
    inactive = create_teacher(admin, "Inactive section B", [assignment(second, "B"), assignment(first, "A")])
    assert admin.put(f"{TEACHERS}/{inactive['id']}/status", json={"is_active": False}).status_code == 200
    create_teacher(admin, "Unassigned teacher")

    with SessionLocal() as db:
        def ids(class_name, section, class_names=None):
            ids = [row.id for row in assigned_teachers_for_exam(
                db, Exam(class_name=class_name, class_names=class_names, section=section)
            )]
            assert len(ids) == len(set(ids))
            return set(ids)

        assert ids(f"  {first['name'].upper()} ", " a, A ") == {whole_class["id"], section_a["id"]}
        assert ids(first["name"], "B") == {whole_class["id"], section_b["id"]}
        assert ids(first["name"], "A, B") == ids(first["name"], "") == {
            whole_class["id"], section_a["id"], section_b["id"],
        }
        assert ids(first["name"], "Unregistered section") == {whole_class["id"]}
        assert ids("", "A") == ids("Unregistered class", "A") == set()
        assert ids("", "A", [first["name"], second["name"]]) == {whole_class["id"], section_a["id"], other_a["id"]}
        assert teacher_assignments_reference(db, first["id"])
        assert teacher_assignments_reference(db, second["id"], second["sections"]["B"])
        assert not teacher_assignments_reference(db, first["id"], second["sections"]["B"])


def test_academic_deletion_protects_inactive_teacher_assignments(admin, classes):
    first, _ = classes
    inactive = create_teacher(admin, "Inactive teacher", [assignment(first, "B")])
    teacher_path = f"{TEACHERS}/{inactive['id']}"
    assert admin.put(f"{teacher_path}/status", json={"is_active": False}).status_code == 200

    # Inactive teacher assignments must still survive academic record management.
    classes_api = f"/api/classes/{first['id']}"
    assert admin.delete(classes_api).status_code == 409
    assert admin.delete(f"{classes_api}/sections/{first['sections']['B']}").status_code == 409
    assert admin.delete(f"{classes_api}/sections/{first['sections']['A']}").status_code == 200
    assert admin.put(teacher_path, json={"email":"staff@example.org","phone":"9876543210","name": "Inactive teacher", "assignments": []}).status_code == 200
    assert admin.delete(classes_api).status_code == 200


def test_teacher_permissions_are_independent(admin):
    username = f"staff_{uuid4().hex[:8]}"
    password = "staff-test-password"
    response = admin.post("/api/users", json={"username": username, "password": password, "role": "user"})
    assert response.status_code == 200, response.text
    raw = RawClient(app)
    assert raw.get(TEACHERS).status_code == 401
    login = raw.post("/api/auth/login", json={"username": username, "password": password})
    assert login.status_code == 200, login.text
    raw.headers["Authorization"] = f"Bearer {login.json()['token']}"

    with SessionLocal() as db:
        previous = get_settings(db).role_permissions_json

    def set_grants(students, settings):
        grants = default_permissions()
        grants["user"]["students"] = students
        grants["user"]["settings"] = settings
        with SessionLocal() as db:
            row = get_settings(db)
            row.role_permissions_json = json.dumps(grants)
            db.commit()

    try:
        teacher = create_teacher(admin, "Teacher for permission test")
        path = f"{TEACHERS}/{teacher['id']}"
        set_grants(["view", "edit", "delete"], [])
        assert teacher in raw.get(TEACHERS).json()
        assert raw.post(TEACHERS, json={"name": "No write access"}).status_code == 403
        assert raw.put(path, json={"name": "No edit access"}).status_code == 403
        assert raw.put(f"{path}/status", json={"is_active": False}).status_code == 403

        set_grants([], ["view", "edit"])
        assert raw.get(TEACHERS).status_code == 403
        assert raw.post(TEACHERS, json={"email":"staff@example.org","phone":"9876543210","name": "Settings editor"}).status_code == 201
        assert raw.put(path, json={"email":"staff@example.org","phone":"9876543210","name": "Renamed by settings editor"}).status_code == 200
        assert raw.put(f"{path}/status", json={"is_active": False}).status_code == 200
    finally:
        with SessionLocal() as db:
            row = get_settings(db)
            row.role_permissions_json = previous
            db.commit()
