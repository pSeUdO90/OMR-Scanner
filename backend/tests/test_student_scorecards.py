import json
from datetime import date
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient as AnonymousClient
from openpyxl import load_workbook

from app.database import SessionLocal
from app.main import app
from app.marking import JEE_ADV
from app.models import AppUser, Exam, ExamSheet, ExamSubjectMap, OmrLayout, SheetQuestionResult, Student, Subject
from app.permissions import save_role_permissions
from app.scoring import score_sheet
from app.security import create_session
from app.settings_store import get_settings
from app.syllabus_models import Curriculum, ExamSyllabus, QuestionConcept, QuestionMapping, SyllabusNode
from conftest import TestClient


@pytest.fixture
def scorecard_exam():
    unique = uuid4().hex[:12]
    with SessionLocal() as db:
        pupil = Student(roll_no=unique, name="Scorecard Pupil", class_name="12", section="A", session="2026–27")
        peer = Student(roll_no=f"peer{unique}", name="Peer Must Not Appear")
        layout = OmrLayout(
            slug=f"scorecard-{unique}", name="Scorecard Test", total_questions=9, options="ABCD",
            config_json="{}", is_builtin=False,
        )
        physics = Subject(name=f"Physics {unique}")
        maths = Subject(name=f"Mathematics {unique}")
        db.add_all([pupil, peer, layout, physics, maths])
        db.flush()
        key = {str(q): "A" for q in range(1, 10) if q != 5}
        key["6"] = "GG"
        exam_fields = dict(
            exam_date=date(2026, 12, 8), exam_type="Mock", layout=layout, status="evaluated",
            correct_marks=4, wrong_marks=-1, unattempted_marks=0.5,
            answer_key_json=json.dumps(key), grace_questions_json="[5]",
        )
        exam = Exam(name="Scorecard Practice", **exam_fields)
        other_exam = Exam(name="Different Exam Must Not Appear", **exam_fields)
        db.add_all([exam, other_exam])
        exam.subject_maps = [
            ExamSubjectMap(subject=physics, start_q=1, end_q=6),
            ExamSubjectMap(subject=maths, start_q=8, end_q=9),
        ]
        sheets = [
            ExamSheet(exam=exam, filename="private-pupil.png", stored_path="private-pupil.png"),
            ExamSheet(exam=exam, filename="private-peer.png", stored_path="private-peer.png"),
            ExamSheet(exam=other_exam, filename="other-exam.png", stored_path="other-exam.png"),
        ]
        db.add_all(sheets)
        db.flush()
        score_sheet(db, exam, sheets[0], {"1": "A", "2": "B", "4": "MULTI", "5": "D", "8": "B", "9": "MULTI"}, pupil.roll_no)
        score_sheet(db, exam, sheets[1], {str(q): "D" for q in range(1, 10)}, peer.roll_no)
        score_sheet(db, other_exam, sheets[2], {}, pupil.roll_no)

        curriculum = Curriculum(name="Scope test", version=unique, identity_key=unique)
        db.add(curriculum)
        db.flush()
        db.add(ExamSyllabus(exam_id=exam.id, curriculum_id=curriculum.id))

        def concept(name, subject, parent=None):
            node = SyllabusNode(
                curriculum_id=curriculum.id, subject_id=subject.id, name=name, name_key=name.lower(),
                level="topic" if parent else "chapter", parent_id=parent.id if parent else None,
                parent_key=parent.id if parent else 0,
            )
            db.add(node)
            db.flush()
            return node

        mechanics = concept("Mechanics", physics)
        forces = concept("Forces", physics, mechanics)
        motion = concept("Motion", physics, mechanics)
        vectors = concept("Vectors", maths)
        algebra = concept("Algebra", maths)
        grace_only = concept("Not assessed", physics)
        for q, ids in (
            (1, [forces.id]), (2, [forces.id]), (3, [motion.id]), (5, [grace_only.id]),
            (6, [grace_only.id]), (8, [forces.id, vectors.id]), (9, [algebra.id]),
        ):
            db.add(QuestionMapping(
                exam_id=exam.id, question_no=q, note="Internal teacher note",
                concepts=[QuestionConcept(node_id=node_id) for node_id in ids],
            ))
        db.add(QuestionMapping(
            exam_id=other_exam.id, question_no=7, concepts=[QuestionConcept(node_id=grace_only.id)],
        ))
        db.commit()
        exam_id, other_exam_id = exam.id, other_exam.id
        pupil_id, peer_id = pupil.id, peer.id
        sheet_id, peer_sheet, other_sheet = (s.id for s in sheets)
        layout_id, curriculum_id = layout.id, curriculum.id
        subject_ids = [physics.id, maths.id]
        force_id, motion_id, vector_id, algebra_id = forces.id, motion.id, vectors.id, algebra.id

    client = TestClient(app)
    yield {
        "client": client, "exam": exam_id, "other_exam": other_exam_id, "pupil": pupil_id, "peer": peer_id,
        "sheet": sheet_id, "peer_sheet": peer_sheet, "other_sheet": other_sheet,
        "forces": force_id, "motion": motion_id, "vectors": vector_id, "algebra": algebra_id,
        "path": f"/api/exams/{exam_id}/scorecards/{sheet_id}",
    }

    with SessionLocal() as db:
        from app.exam_audit import ExamAuditEvent
        db.query(ExamAuditEvent).filter(ExamAuditEvent.exam_id.in_([exam_id,other_exam_id])).delete()
        for mapping in db.query(QuestionMapping).filter(QuestionMapping.exam_id.in_([exam_id, other_exam_id])):
            db.delete(mapping)
        assignment = db.get(ExamSyllabus, exam_id)
        if assignment:
            db.delete(assignment)
        db.flush()
        db.delete(db.get(Exam, exam_id))
        db.delete(db.get(Exam, other_exam_id))
        db.flush()
        db.query(SyllabusNode).filter_by(curriculum_id=curriculum_id).delete()
        db.delete(db.get(Curriculum, curriculum_id))
        db.query(Student).filter(Student.id.in_([pupil_id, peer_id])).delete()
        db.query(Subject).filter(Subject.id.in_(subject_ids)).delete()
        db.delete(db.get(OmrLayout, layout_id))
        db.commit()


def publish(fixture):
    response = fixture["client"].post(f"/api/exams/{fixture['exam']}/publish")
    assert response.status_code == 200, response.text


def test_published_scorecard_contains_only_its_sheet_and_separates_grace_from_evidence(scorecard_exam):
    f = scorecard_exam
    publish(f)
    # Reporting the original class must still work when a student is promoted.
    with SessionLocal() as db:
        db.get(Student, f["pupil"]).class_name = "13"
        db.commit()
    response = f["client"].get(f["path"])
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    data = response.json()
    assert set(data) == {
        "exam", "student", "sheet_id", "overall", "percentage", "subjects", "questions",
        "mapped_questions", "topics", "topics_left", "topics_wrong", "topics_strength",
        "difficulty_flags", "topics_carryover", "skip_wrong_comparison", "revision_priorities",
    }
    assert data["exam"] == {"id": f["exam"], "name": "Scorecard Practice", "exam_date": "2026-12-08", "exam_type": "Mock"}
    assert data["student"]["name"] == "Scorecard Pupil"
    assert data["student"]["class_name"] == "12"
    assert data["sheet_id"] == f["sheet"]
    assert data["overall"] == {
        "right": 1, "wrong": 2, "blank": 2, "invalid": 2, "grace": 2,
        "total": 9, "valid_accuracy": 33.33, "score": 9.0, "max_score": 36.0,
    }
    assert data["percentage"] == 25
    assert [(s["subject_name"].split()[0], s["total"], s["grace"], s["score"]) for s in data["subjects"]] == [
        ("Physics", 6, 2, 10.5), ("Unassigned", 1, 0, 0.5), ("Mathematics", 2, 0, -2.0),
    ]

    assert [q["question_no"] for q in data["questions"]] == list(range(1, 10))
    right, wrong, blank, invalid, grace, gg, _, linked, _ = data["questions"]
    assert (right["marked"], right["correct"], right["outcome"]) == ("A", "A", "right")
    assert (wrong["marked"], wrong["correct"], wrong["marks"]) == ("B", "A", -1)
    assert (blank["marked"], blank["outcome"], blank["marks"]) == (None, "blank", 0.5)
    assert (invalid["marked"], invalid["outcome"]) == ("MULTI", "invalid")
    assert (grace["marked"], grace["correct"], grace["outcome"], grace["marks"]) == ("D", None, "grace", 4)
    assert (gg["marked"], gg["correct"], gg["outcome"], gg["marks"]) == (None, None, "grace", 4)
    assert grace["concepts"] == gg["concepts"] == []
    assert linked["evidence_type"] == "linked"
    assert data["mapped_questions"] == 5

    topics = {t["id"]: t for t in data["topics"]}
    assert set(topics) == {f["forces"], f["motion"], f["vectors"], f["algebra"]}
    assert topics[f["forces"]]["path"].endswith("Mechanics > Forces")
    assert topics[f["forces"]]["direct"]["valid_accuracy"] == 50
    assert topics[f["forces"]]["linked"]["wrong"] == 1
    assert topics[f["vectors"]]["direct"]["valid_accuracy"] is None
    assert topics[f["vectors"]]["linked"]["total"] == 1
    assert topics[f["algebra"]]["direct"]["invalid"] == 1
    priorities = data["revision_priorities"]
    assert [(p["id"], p["wrong_questions"], p["blank_questions"], p["direct_questions"]) for p in priorities] == [
        (f["forces"], [2], [], 2), (f["motion"], [], [3], 1),
    ]
    assert topics[f["forces"]]["subject_name"] and topics[f["forces"]]["chapter_topic"]
    assert data["topics_wrong"] == [{
        "id": f["forces"], "path": topics[f["forces"]]["path"],
        "subject_name": topics[f["forces"]]["subject_name"],
        "chapter_topic": topics[f["forces"]]["chapter_topic"],
        "questions": [2], "count": 1,
    }]
    assert data["topics_left"] == [{
        "id": f["motion"], "path": topics[f["motion"]]["path"],
        "subject_name": topics[f["motion"]]["subject_name"],
        "chapter_topic": topics[f["motion"]]["chapter_topic"],
        "questions": [3], "count": 1,
    }]
    compare = data["skip_wrong_comparison"]
    assert compare["common"] == []
    assert [row["id"] for row in compare["skip_only"]] == [f["motion"]]
    assert [row["id"] for row in compare["wrong_only"]] == [f["forces"]]
    motion = compare["skip_only"][0]
    assert motion["skip_questions"] == [3] and motion["wrong_questions"] == []
    assert "peers" in motion["peers"]
    for private in ("Peer Must Not Appear", "Different Exam Must Not Appear", "Internal teacher note", "private-pupil.png"):
        assert private not in response.text


def test_only_published_requested_exam_and_sheet_are_eligible(scorecard_exam):
    f = scorecard_exam
    client = f["client"]
    assert client.get(f["path"]).status_code == 409
    publish(f)
    assert client.get(f["path"]).status_code == 200
    assert client.get(f"/api/exams/{f['exam']}/scorecards/{f['other_sheet']}").status_code == 404
    assert client.get(f"/api/exams/{f['other_exam']}/scorecards/{f['sheet']}").status_code == 404
    assert client.get(f"/api/exams/{f['exam']}/scorecards/999999").status_code == 404
    with SessionLocal() as db:
        exam = db.get(Exam, f["exam"])
        exam.status = "evaluated"
        db.commit()
    assert client.get(f["path"]).status_code == 409


def test_scorecard_rejects_duplicate_unmatched_and_partial_results(scorecard_exam):
    f = scorecard_exam
    client = f["client"]
    publish(f)
    with SessionLocal() as db:
        peer_sheet = db.get(ExamSheet, f["peer_sheet"])
        peer_sheet.student_id = f["pupil"]
        db.commit()
    assert client.get(f["path"]).status_code == 409
    assert client.get(f"/api/exams/{f['exam']}/scorecards/{f['peer_sheet']}").status_code == 409
    with SessionLocal() as db:
        peer_sheet = db.get(ExamSheet, f["peer_sheet"])
        peer_sheet.student_id = None
        peer_sheet.status = "unmatched"
        db.commit()
    assert client.get(f"/api/exams/{f['exam']}/scorecards/{f['peer_sheet']}").status_code == 409
    assert client.get(f["path"]).status_code == 200
    with SessionLocal() as db:
        db.query(SheetQuestionResult).filter_by(sheet_id=f["sheet"], question_no=3).delete()
        db.commit()
    assert client.get(f["path"]).status_code == 409


def test_authentication_and_reports_view_are_required(scorecard_exam):
    f = scorecard_exam
    publish(f)
    staff = AnonymousClient(app)
    assert staff.get(f["path"]).status_code == 401
    with SessionLocal() as db:
        current = get_settings(db).role_permissions_json
        user = AppUser(username=f"scorecard-{uuid4().hex}", password_hash="unused", role="user")
        db.add(user)
        db.flush()
        uid = user.id
        token = create_session(db, user)
    staff.headers["Authorization"] = f"Bearer {token}"
    try:
        with SessionLocal() as db:
            save_role_permissions(db, {"user": {"exams": ["view"], "reports": [], "evaluation": ["view"]}})
        assert staff.get(f["path"]).status_code == 403
        with SessionLocal() as db:
            save_role_permissions(db, {"user": {"exams": [], "reports": ["view"], "evaluation": []}})
        assert staff.get(f["path"]).status_code == 200
    finally:
        with SessionLocal() as db:
            get_settings(db).role_permissions_json = current
            db.delete(db.get(AppUser, uid))
            db.commit()


def test_legacy_unmapped_exam_still_has_complete_printable_scores(scorecard_exam):
    f = scorecard_exam
    with SessionLocal() as db:
        db.delete(db.get(ExamSyllabus, f["exam"]))
        snapshot = db.get(ExamSheet, f["sheet"]).cohort_snapshot
        db.delete(snapshot)
        db.commit()
    publish(f)
    response = f["client"].get(f["path"])
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["student"]["class_name"] == "12"
    assert len(data["questions"]) == 9
    assert data["mapped_questions"] == 0
    assert data["topics"] == data["revision_priorities"] == []
    assert all(not q["concepts"] and q["evidence_type"] is None for q in data["questions"])


def test_jee_partial_credit_is_visible_from_scorecard_to_excel_and_student_reports(scorecard_exam):
    f = scorecard_exam
    with SessionLocal() as db:
        exam = db.get(Exam, f["exam"])
        exam.marking_scheme = JEE_ADV
        exam.marking_sections = [
            {"start_q": q, "end_q": q, "kind": kind, **overrides}
            for q, (kind, overrides) in enumerate([
                ("single", {}), ("multiple", {}), ("numeric", {"correct_marks": 5}),
                ("single", {"wrong_marks": -2}), ("single", {"correct_marks": 7}), ("multiple", {}),
                ("numeric", {}), ("match", {"correct_marks": 6, "wrong_marks": -3}), ("multiple", {}),
            ], start=1)
        ]
        exam.answer_key_json = json.dumps({
            "1": "A", "2": "ABC", "3": "2.49:2.51", "4": "A", "6": "GG", "7": "0", "8": "A", "9": "AC",
        })
        sheet = db.get(ExamSheet, f["sheet"])
        sheet.numeric_responses = {"3": "2.50", "7": ""}
        score_sheet(db, exam, sheet, {"1": "A", "2": "AB", "4": "MULTI", "5": "D", "8": "B", "9": "AC"}, sheet.student.roll_no)
        peer = db.get(ExamSheet, f["peer_sheet"])
        peer.numeric_responses = {"3": "", "7": ""}
        score_sheet(db, exam, peer, {"2": "ABC"}, peer.student.roll_no)
        db.query(QuestionMapping).filter_by(exam_id=exam.id, question_no=2).one().primary_concept_id = f["forces"]
        db.commit()
    publish(f)
    client = f["client"]
    response = client.get(f["path"])
    assert response.status_code == 200, response.text
    card = response.json()
    assert (card["overall"]["score"], card["overall"]["max_score"], card["percentage"]) == (20, 40, 50)
    assert (card["overall"]["partial"], card["overall"]["valid_accuracy"], card["overall"]["grace"]) == (1, 60, 2)
    assert [(q["outcome"], q["marks"]) for q in card["questions"]] == [
        ("right", 3), ("partial", 2), ("right", 5), ("invalid", -2), ("grace", 7),
        ("grace", 4), ("blank", 0), ("wrong", -3), ("right", 4),
    ]
    assert [(s["score"], s["max_score"], s["partial"]) for s in card["subjects"]] == [(19, 26, 1), (0, 4, 0), (1, 10, 0)]
    forces = next(t for t in card["topics"] if t["id"] == f["forces"])
    assert (forces["direct"]["right"], forces["direct"]["partial"], forces["direct"]["valid_accuracy"]) == (1, 1, 50)
    assert next(t for t in card["revision_priorities"] if t["id"] == f["forces"])["partial_questions"] == [2]

    url = f"/api/exams/{f['exam']}"
    results = client.get(url + "/results").json()
    diagnostic, = results["topic_diagnostics"]
    assert (diagnostic["responses"], diagnostic["partial"], diagnostic["questions"]) == (2, 1, [2])
    assert next(item for item in results["item_analysis"] if item["question_no"] == 2)["partial"] == 1
    response = client.get(url + "/results.xlsx")
    assert response.status_code == 200, response.text
    with BytesIO(response.content) as data:
        workbook = load_workbook(data)
        summary = workbook["Rank list summary"]
        assert summary["J1"].value == "Partial" and "excludes" in summary["H1"].comment.text
        assert (summary["J2"].value, summary["M2"].value, summary["P2"].value) == (1, 1, 0)
        result = workbook["Result sheet"]
        assert [result.cell(3, col).value.split("\n")[-1] for col in (3, 4, 5)] == ["26", "10", "40"]
        assert (result["C4"].value, result["D4"].value, result["E4"].value) == (19, 1, 20)
        workbook.close()

    student_url = f"/api/students/{f['pupil']}"
    individual = next(row for row in client.get(student_url + "/results").json()["exams"] if row["exam_id"] == f["exam"])
    assert individual["partial"] == individual["overall_rwl"]["partial"] == 1
    profile = client.get(student_url + "/performance?exam_type=Mock").json()
    history = next(row for row in profile["history"] if row["exam_id"] == f["exam"])
    assert (history["learning"]["partial"], history["learning"]["attempted"], history["valid_accuracy"]) == (1, 6, 60)
    recovery = next(row for row in profile["analytics"]["marks_recovery"] if row["exam_id"] == f["exam"])
    assert recovery["gain_by_response"] == {"wrong": [9], "blank": [4], "partial": [2]}
    response = client.get(student_url + f"/performance/questions?outcome=P&exam_id={f['exam']}")
    assert response.status_code == 200, response.text
    assert [(q["question_no"], q["outcome"]) for q in response.json()["questions"]] == [(2, "P")]
    response = client.get(student_url + "/performance.xlsx")
    assert response.status_code == 200, response.text
    with BytesIO(response.content) as data:
        workbook = load_workbook(data)
        assert ("Partial responses", 1) in tuple(workbook["Summary"].values)
        history_rows = tuple(workbook["Exam history"].values)
        assert history_rows[0][-1] == "Partial"
        assert next(row for row in history_rows if row[0] == card["exam"]["name"])[-1] == 1
        workbook.close()
