import csv
import json
from io import BytesIO, StringIO
from itertools import combinations
from types import SimpleNamespace
from uuid import uuid4

import cv2
import numpy as np
import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine

from app.database import Base, SessionLocal
from app.main import app
from app.marking import JEE_ADV, MarkingSection, Rule, question_award, section_rules
from app.models import OmrLayout
from app.omr.processor import evaluate_image, parse_layout
from conftest import TestClient
from test_full_workflow import scanned_sheet


@pytest.mark.parametrize("penalty", [-1, -2])
def test_official_multiple_response_rules_cover_every_answer_combination(penalty):
    choices = [set(selection) for size in range(5) for selection in combinations("ABCD", size)]
    rule = Rule("multiple", 4, penalty)
    for correct in filter(bool, choices):
        for selected in choices:
            if not selected:
                expected = ("L", 0)
            elif selected == correct:
                expected = ("R", 4)
            elif (selected <= correct and (len(correct), len(selected)) in
                  {(4, 3), (4, 2), (3, 2), (4, 1), (3, 1), (2, 1)}):
                expected = ("P", len(selected))
            else:
                expected = ("W", penalty)
            assert question_award(rule, "".join(sorted(selected)), "".join(sorted(correct))) == expected


def test_numeric_matching_and_grace():
    rule = Rule("numeric", 2, 0)
    assert question_award(rule, "-2.5000", "-2.5") == ("R", 2)
    assert question_award(rule, "-2.51", "-2.51:-2.49") == ("R", 2)
    assert question_award(rule, "-2.52", "-2.51:-2.49") == ("W", 0)
    assert question_award(rule, "", "-2.5") == ("L", 0)
    assert question_award(rule, "", "", grace=True) == ("R", 2)
    assert question_award(Rule("match", 4, -1), "AD", "A") == ("I", -1)


@pytest.mark.parametrize("ranges", [[(1, 2), (2, 4)], [(1, 2), (4, 4)], [(2, 4)], [(1, 3)], []])
def test_sections_reject_overlap_gaps_and_uncovered_questions(ranges):
    sections = [MarkingSection(start_q=start, end_q=end, kind="single") for start, end in ranges]
    with pytest.raises(ValueError, match="exactly once"):
        section_rules(JEE_ADV, sections, SimpleNamespace(options="ABCD", total_questions=4))


def test_existing_database_gains_standard_defaults_on_upgrade(monkeypatch, tmp_path):
    from app import main

    engine = create_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}")
    try:
        Base.metadata.create_all(engine)
        with engine.begin() as conn:
            for table, columns in (("exams", ("marking_sections", "marking_scheme", "teacher_ids")),
                                   ("exam_sheets", ("numeric_responses", "partial_count"))):
                for column in columns:
                    conn.exec_driver_sql(f"ALTER TABLE {table} DROP COLUMN {column}")
            conn.exec_driver_sql(
                "INSERT INTO exams (id, name, exam_date, exam_type, duration_minutes, correct_marks, wrong_marks, "
                "unattempted_marks, layout_id, answer_key_json, sample_path, test_id, test_no, class_name, section, "
                "batch, field_map_json, grace_marks, grace_questions_json, status, created_at) "
                "VALUES (1, 'Existing', '2026-01-01', 'Mock', 180, 4, -1, 0, 1, '{}', '', '', '', '', '', '', "
                "'{}', 0, '[]', 'draft', '2026-01-01')"
            )
        monkeypatch.setattr(main, "engine", engine)
        main._ensure_columns()
        main._ensure_columns()
        with engine.connect() as conn:
            assert tuple(conn.exec_driver_sql("SELECT name, marking_scheme, marking_sections, teacher_ids FROM exams").one()) == (
                "Existing", "standard", "[]", "[]",
            )
            cols = {row[1]: row[4] for row in conn.exec_driver_sql("PRAGMA table_info(exam_sheets)")}
            assert cols["partial_count"] == "0" and cols["numeric_responses"] == "'{}'"
    finally:
        engine.dispose()


def test_mixed_jee_exam_scans_scores_exports_and_rescores():
    client = TestClient(app)
    label = uuid4().hex
    layout = client.post("/api/layouts/studio", json={
        "name": label, "description": "Hybrid JEE mock", "total_questions": 8, "options": "ABCD",
        "config": {"optionSet": "ABCD"},
        "blocks": [
            {"id": "roll", "blockId": "roll", "label": "Roll", "dbColumnBinding": "candidates.roll_number",
             "blockType": "GRID_DIGIT", "col0": 3, "row0": 3, "cols": 8, "rows": 10},
            {"id": "q1", "blockId": "q1", "label": "Questions 1–8", "dbColumnBinding": "responses.q1",
             "blockType": "GRID_MCQ", "col0": 3, "row0": 15, "cols": 5, "rows": 8,
             "options": "ABCD", "startQ": 1, "endQ": 8},
        ],
    })
    assert layout.status_code == 200, layout.text
    layout_id = layout.json()["id"]
    student = client.post("/api/students", json={"roll_no": str(int(label[:12], 16) % 10**8).zfill(8), "name": "JEE workflow"}).json()
    prefix = None
    template = None
    try:
        sections = [
            {"start_q": 1, "end_q": 1, "kind": "single"},
            {"start_q": 2, "end_q": 4, "kind": "multiple"},
            {"start_q": 5, "end_q": 5, "kind": "multiple", "wrong_marks": -2},
            {"start_q": 6, "end_q": 6, "kind": "numeric", "correct_marks": 2},
            {"start_q": 7, "end_q": 7, "kind": "match"},
            {"start_q": 8, "end_q": 8, "kind": "numeric"},
        ]
        physics = next(s["id"] for s in client.get("/api/subjects").json() if s["name"] == "Physics")
        scheme = {"layout_id": layout_id, "exam_type": "IIT-JEE ADV", "marking_scheme": JEE_ADV, "marking_sections": sections,
                  "subject_maps": [{"subject_id": physics, "start_q": 1, "end_q": 5}]}
        created = client.post("/api/exam-templates", json={"name": label, "config": scheme})
        assert created.status_code == 200, created.text
        template = created.json()["id"]
        response = client.post_exam(json={"name": label, "exam_date": "2026-12-14", **created.json()["config"]})
        assert response.status_code == 200, response.text
        prefix = f"/api/exams/{response.json()['id']}"
        assert response.json()["marking_scheme"] == JEE_ADV
        assert response.json()["marking_sections"][2]["wrong_marks"] == -2
        bad_key = client.put(prefix + "/answer-key", json={"answer_key": {"5": "AAB", "6": "-2.49:-2.51"}})
        assert bad_key.status_code == 400
        key = b"question,answer\n1,A\n2,ABCD\n3,DBA\n4,ABCD\n5,ABD\n6,-2.51:-2.49\n7,GG\n8,0"
        result = client.post(prefix + "/answer-key/upload", files={"file": ("key.csv", key, "text/csv")})
        assert result.status_code == 200, result.text
        assert result.json()["answer_key"]["3"] == "ABD"

        with SessionLocal() as db:
            config = json.loads(db.get(OmrLayout, layout_id).config_json)
        image = client.get(f"/api/layouts/{layout_id}/blank-sheet")
        blank = cv2.imdecode(np.frombuffer(image.content, dtype=np.uint8), cv2.IMREAD_COLOR)
        scan = scanned_sheet(blank, config, student["roll_no"], {"1": "A", "2": "A", "3": "AB", "4": "ABD", "5": "AC"}, 2)
        upload = client.post(prefix + "/sheets", files={"files": ("attempt.jpg", scan, "image/jpeg")})
        assert upload.status_code == 200, upload.text
        sheet = upload.json()[0]
        assert sheet["needs_numeric"] and sheet["status"] != "evaluated"
        sheet_id = sheet["id"]
        evaluate = lambda: client.post(prefix + "/evaluate", json={"ids": [sheet_id]})
        assert evaluate().json()["evaluated"] == 0
        numeric_url = prefix + f"/sheets/{sheet_id}/numeric-responses"
        assert client.put(numeric_url, json={"responses": {"6": "-2.50"}}).status_code == 400
        saved = client.put(numeric_url, json={"responses": {"6": "-2.50", "8": ""}})
        assert saved.status_code == 200, saved.text
        assert saved.json()["numeric_responses"] == {"6": "-2.50", "8": ""}
        assert not saved.json()["needs_numeric"]
        evaluated = evaluate()
        assert evaluated.json() == {"evaluated": 1, "errors": []}, evaluated.text
        assessed = client.get(prefix + "/sheets").json()[0]
        assert assessed["status"] == "evaluated", assessed
        report = client.get(prefix + "/results").json()
        assert report["marking_scheme"] == JEE_ADV
        row = report["results"][0]
        assert (row["score"], row["max_score"], row["right"], row["wrong"], row["left"], row["partial"]) == (13, 29, 3, 1, 1, 3)
        assert (row["subjects"][0]["score"], row["subjects"][0]["max_score"], row["subjects"][0]["partial"]) == (7, 19, 3)
        assert client.post(prefix + "/publish").status_code == 200
        scorecard = client.get(prefix + f"/scorecards/{sheet_id}")
        assert scorecard.status_code == 200, scorecard.text
        assert [q["marks"] for q in scorecard.json()["questions"]] == [3, 1, 2, 3, -2, 2, 4, 0]
        assert scorecard.json()["questions"][3]["outcome"] == "partial"
        performance = client.get(f"/api/students/{student['id']}/performance")
        assert performance.status_code == 200, performance.text
        assert performance.json()["overall"]["partial"] == 3
        assert performance.json()["history"][0]["marking_scheme"] == JEE_ADV
        csv_row = next(csv.DictReader(StringIO(client.get(prefix + "/results.csv").text)))
        assert csv_row["Partial"] == "3" and csv_row["Physics P"] == "3"
        wb = load_workbook(BytesIO(client.get(prefix + "/results.xlsx").content))
        assert "Partial" in list(wb["Overall RWL"].values)[6]
        assert wb["Result sheet"]["D3"].value == "TOTAL\n29"
        assert client.put(numeric_url, json={"responses": {"6": "-1", "8": ""}}).status_code == 200
        report = client.get(prefix + "/results").json()
        assert not report["published"] and report["results"][0]["score"] == 11

        sample = client.post(prefix + "/sample-sheet", data={"roll": student["roll_no"]})
        assert sample.status_code == 200, sample.text
        image = client.get(prefix + f"/sheets/{sample.json()['id']}/image?original=true")
        assert image.status_code == 200, image.text
        generated = cv2.imdecode(np.frombuffer(image.content, dtype=np.uint8), cv2.IMREAD_COLOR)
        detected = evaluate_image(generated, parse_layout(json.dumps(config)), multiple_questions={2, 3, 4, 5})
        assert detected["answers"]["2"] == "ABCD" and detected["answers"]["3"] == "ABD"
        assert detected["answers"]["6"] == ""
    finally:
        if prefix:
            client.delete(prefix)
        if template:
            client.delete(f"/api/exam-templates/{template}")
        client.delete(f"/api/students/{student['id']}")
        client.delete(f"/api/layouts/{layout_id}")
