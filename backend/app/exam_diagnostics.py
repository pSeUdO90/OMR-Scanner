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
    strengths = []
    outcomes = ("right", "wrong", "left", "invalid")
    if getattr(exam, "marking_scheme", None) == JEE_ADV:
        outcomes += ("partial",)
    for node_id, questions in grouped.items():
        if node_id not in nodes:
            continue
        totals = {outcome: sum(row.get(outcome, 0) for row in questions) for outcome in outcomes}
        responses = sum(totals.values())
        if not responses:
            continue
        subject, chapter_topic, path = labels(node_id)
        row = {
            "concept_id": node_id,
            "subject": subject,
            "chapter_topic": chapter_topic,
            "path": path,
            "responses": responses,
            "questions": sorted(item["question_no"] for item in questions),
            **totals,
        }
        right_share = totals["right"] / responses
        if totals["wrong"] or totals["left"] or totals.get("partial"):
            result.append(row)
        if right_share >= 0.8 and totals["right"] >= 3:
            strengths.append({**row, "accuracy": round(100 * right_share, 2)})
    difficulties = db.execute(
        select(QuestionMapping.question_no, QuestionMapping.difficulty)
        .where(QuestionMapping.exam_id == exam.id, QuestionMapping.difficulty.in_(("easy", "hard")))
    )
    difficulty_flags = []
    for question_no, difficulty in difficulties:
        item = items.get(question_no)
        if not item:
            continue
        if difficulty == "easy" and item.get("wrong"):
            difficulty_flags.append({
                "question_no": question_no, "difficulty": "easy", "flag": "easy_wrong",
                "wrong": item["wrong"], "left": item["left"], "right": item["right"],
            })
        elif difficulty == "hard" and item.get("left"):
            difficulty_flags.append({
                "question_no": question_no, "difficulty": "hard", "flag": "hard_left",
                "wrong": item["wrong"], "left": item["left"], "right": item["right"],
            })
    return {
        "topic_diagnostics": sorted(result, key=lambda row: (
            -(row["wrong"] + row["left"] + row.get("partial", 0)) / row["responses"],
            -len(row["questions"]),
            row["chapter_topic"].casefold(),
        )),
        "topic_strengths": sorted(strengths, key=lambda row: (-row["accuracy"], -row["right"], row["chapter_topic"].casefold()))[:12],
        "difficulty_flags": sorted(difficulty_flags, key=lambda row: (row["flag"], row["question_no"])),
    }
