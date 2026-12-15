"""Staff-facing topic evidence for deciding what to teach again."""
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from .marking import JEE_ADV
from .models import Exam, Subject
from .scoring import grace_questions
from .syllabus_models import ExamSyllabus, QuestionMapping, SyllabusNode


def chapter_topic_label(names: list[str]) -> str:
    return " › ".join(name for name in names if name)


def build_topic_diagnostics(db: Session, exam: Exam, item_analysis: list[dict]) -> list[dict]:
    syllabus = db.get(ExamSyllabus, exam.id)
    if syllabus is None or not item_analysis:
        return []
    grace = grace_questions(exam)
    items = {item["question_no"]: item for item in item_analysis if item["question_no"] not in grace}
    grouped = defaultdict(list)
    for question_no, node_id in db.execute(
        select(QuestionMapping.question_no, QuestionMapping.primary_concept_id)
        .where(QuestionMapping.exam_id == exam.id, QuestionMapping.primary_concept_id.is_not(None))
    ):
        if question_no in items:
            grouped[node_id].append(items[question_no])
    if not grouped:
        return []
    nodes = {
        node.id: (node, subject)
        for node, subject in db.execute(
            select(SyllabusNode, Subject.name).join(Subject, SyllabusNode.subject_id == Subject.id)
            .where(SyllabusNode.curriculum_id == syllabus.curriculum_id)
        )
    }

    def labels(node_id):
        names, visited = [], set()
        subject = nodes[node_id][1]
        while node_id in nodes and node_id not in visited:
            visited.add(node_id)
            node = nodes[node_id][0]
            names.append(node.name)
            node_id = node.parent_id
        names.reverse()
        short = chapter_topic_label(names)
        return subject, short, " → ".join([subject, *names])

    result = []
    outcomes = ("right", "wrong", "left", "invalid")
    if getattr(exam, "marking_scheme", None) == JEE_ADV:
        outcomes += ("partial",)
    for node_id, questions in grouped.items():
        if node_id not in nodes:
            continue
        totals = {outcome: sum(row.get(outcome, 0) for row in questions) for outcome in outcomes}
        responses = sum(totals.values())
        if responses and (totals["wrong"] or totals["left"] or totals.get("partial")):
            subject, chapter_topic, path = labels(node_id)
            result.append({
                "concept_id": node_id,
                "subject": subject,
                "chapter_topic": chapter_topic,
                "path": path,
                "responses": responses,
                "questions": sorted(row["question_no"] for row in questions),
                **totals,
            })
    return sorted(result, key=lambda row: (
        -(row["wrong"] + row["left"] + row.get("partial", 0)) / row["responses"],
        -len(row["questions"]),
        row["chapter_topic"].casefold(),
    ))
