from uuid import uuid4

from conftest import TestClient
from test_exam_roster import build_case

from app.database import SessionLocal
from app.main import app
from app.models import Exam, SheetQuestionResult, Subject
from app.syllabus_models import Curriculum, ExamSyllabus, QuestionConcept, QuestionMapping, SyllabusNode


def test_class_diagnostics_use_primary_topics_and_exclude_grace_questions():
    exam_id, *_ = build_case()
    tag = uuid4().hex[:8]
    with SessionLocal() as db:
        exam = db.get(Exam, exam_id)
        exam.layout.total_questions = 3
        exam.answer_key_json = '{"1":"A","2":"A","3":"GG"}'
        subject = Subject(name=f"Diagnostic {tag}")
        syllabus = Curriculum(name=tag, version="1", identity_key=tag)
        db.add_all([subject, syllabus])
        db.flush()
        db.add(ExamSyllabus(exam_id=exam_id, curriculum_id=syllabus.id))

        def concept(level, name, parent=None):
            node = SyllabusNode(
                curriculum_id=syllabus.id, subject_id=subject.id, level=level,
                name=name, name_key=name.casefold(), parent_id=parent.id if parent else None,
                parent_key=parent.id if parent else 0,
            )
            db.add(node)
            db.flush()
            return node

        chapter = concept("chapter", "Chapter")
        topic = concept("topic", "Topic", chapter)
        subtopic = concept("subtopic", "Detail", topic)
        for number, outcome in enumerate(("W", "L", "R"), 1):
            mapping = QuestionMapping(exam_id=exam_id, question_no=number, primary_concept_id=subtopic.id)
            db.add(mapping)
            db.flush()
            db.add(QuestionConcept(mapping_id=mapping.id, node_id=topic.id))
            db.add(SheetQuestionResult(
                sheet_id=exam.sheets[0].id, question_no=number, subject_id=subject.id,
                marked="B" if number == 1 else "", correct="GG" if number == 3 else "A", rwl=outcome,
            ))
        db.commit()
    response = TestClient(app).get(f"/api/exams/{exam_id}/results")
    assert response.status_code == 200
    expected, = response.json()["topic_diagnostics"]
    assert expected["path"].endswith("Chapter → Topic → Detail")
    assert expected["chapter_topic"] == "Chapter › Topic › Detail"
    assert expected["subject"].startswith("Diagnostic ")
    assert expected["questions"] == [1, 2]
    assert (expected["wrong"], expected["left"], expected["responses"]) == (1, 1, 2)
