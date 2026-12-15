from __future__ import annotations

import json
from collections import defaultdict

from sqlalchemy import insert
from sqlalchemy.orm import Session

from .academic import exam_classes
from .models import Exam, ExamSheet, SheetQuestionResult, Student
from .exam_validation import validate_key, validate_marking
from .marking import max_marks, question_award, required_numeric, rules_for
from .omr.processor import UNREADABLE_DIGIT


def parse_question_numbers(value, *, max_question: int | None = None) -> list[int]:
    if value is None:
        return []
    if isinstance(value, list):
        nums = []
        for item in value:
            if isinstance(item, bool) or not isinstance(item, int):
                raise ValueError("Grace questions must be whole question numbers")
            nums.append(item)
        if any(n < 1 or (max_question is not None and n > max_question) for n in nums):
            raise ValueError("Grace question is outside the exam's question range")
        return sorted(set(nums))
    text = str(value).replace(";", ",")
    nums: set[int] = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            left, right = part.split("-", 1)
            if left.strip().isdigit() and right.strip().isdigit():
                lo, hi = int(left), int(right)
                if min(lo, hi) < 1 or max(lo, hi) > (max_question or 100000):
                    raise ValueError("Grace question is outside the exam's question range")
                nums.update(range(min(lo, hi), max(lo, hi) + 1))
            else:
                raise ValueError(f"Invalid grace question range: {part}")
        elif part.isdigit():
            n = int(part)
            if n < 1 or (max_question is not None and n > max_question):
                raise ValueError("Grace question is outside the exam's question range")
            nums.add(n)
        else:
            raise ValueError(f"Invalid grace question: {part}")
    return sorted(n for n in nums if n > 0)


def grace_questions(exam: Exam) -> set[int]:
    explicit=set(parse_question_numbers(json.loads(getattr(exam, "grace_questions_json", None) or "[]")))
    key=json.loads(exam.answer_key_json or '{}')
    return explicit|{int(q) for q,answer in key.items() if str(answer).strip().upper()=='GG'}


def parse_csv_values(value: str | None) -> list[str]:
    return [part.strip() for part in (value or "").replace(";", ",").split(",") if part.strip()]


def assigned_students(db: Session, exam: Exam) -> list[Student]:
    query = db.query(Student)
    classes = exam_classes(exam)
    if classes:
        query = query.filter(Student.class_name.in_(classes))
    sections = parse_csv_values(exam.section)
    if sections:
        query = query.filter(Student.section.in_(sections))
    if exam.batch:
        query = query.filter(Student.session == exam.batch)
    return query.order_by(Student.roll_no).all()


def roll_is_complete(detected_roll: str) -> bool:
    """False when the reader could not resolve every column of the roll grid."""
    return bool(detected_roll) and UNREADABLE_DIGIT not in detected_roll


def find_student_by_roll(db: Session, detected_roll: str) -> Student | None:
    roll = (detected_roll or "").strip()
    if not roll or not roll_is_complete(roll):
        return None
    # Never infer identity by suffix, stripped letters, or discarded zeros.
    return db.query(Student).filter(Student.roll_no == roll).one_or_none()


def bind_sheet_student(db: Session, exam: Exam, sheet: ExamSheet, detected_roll: str, *, scored: bool = False) -> bool:
    roll = (detected_roll or "").strip()
    sheet.detected_roll = roll
    if getattr(sheet, "assigned_manually", False) and sheet.student_id:
        student=db.get(Student,sheet.student_id)
        meta=json.loads(sheet.alignment_json or '{}')
        confirmed=meta.get('manual_roll_confirmation')=={'student_id':sheet.student_id,'detected_roll':roll}
        meta.pop('roll_review',None)
        if student and roll_is_complete(roll) and roll!=student.roll_no and not confirmed:
            meta['roll_review']={'status':'pending','detected_roll':roll,'assigned_roll':student.roll_no,'student_id':sheet.student_id}
            sheet.alignment_json=json.dumps(meta)
            sheet.status='unmatched'
            sheet.error_message=f'Roll mismatch: detected {roll}, but the assigned student has roll {student.roll_no}. Review the green bubble overlay and explicitly confirm the student assignment.'
            return False
        sheet.alignment_json=json.dumps(meta)
        if scored:
            sheet.status = "evaluated"
            sheet.error_message = ""
        return True
    student = find_student_by_roll(db, roll)
    if student:
        sheet.student_id = student.id
        if scored:
            sheet.status = "evaluated"
            sheet.error_message = ""
        return True
    sheet.student_id = None
    if not roll:
        message = "Could not read roll number from the OMR sheet"
    elif not roll_is_complete(roll):
        unreadable = [str(i + 1) for i, ch in enumerate(roll) if ch == UNREADABLE_DIGIT]
        message = (
            f"Roll number is incomplete or ambiguous ({roll}): column {', '.join(unreadable)} "
            "could not be read. Assign this sheet manually."
        )
    else:
        message = "Roll number not found in student list"
    if scored or not student:
        sheet.status = "unmatched"
        sheet.error_message = message
    return False


def subject_for_question(exam: Exam, question_no: int):
    for mapping in exam.subject_maps:
        if mapping.start_q <= question_no <= mapping.end_q:
            return mapping
    return None


def alignment_warning(alignment: dict | None) -> str:
    """Operator-facing warning when a page was read without being straightened."""
    if not alignment or alignment.get("reliable", True):
        return ""
    note = str(alignment.get("note") or "the sheet could not be straightened")
    return f"{note[0].upper()}{note[1:]}, so these answers may be read from the wrong bubbles."


def score_sheet(
    db: Session,
    exam: Exam,
    sheet: ExamSheet,
    answers: dict[str, str],
    detected_roll: str,
    *,
    alignment: dict | None = None,
) -> None:
    rules = rules_for(exam)
    if not rules:
        validate_marking(exam.correct_marks, exam.wrong_marks, exam.unattempted_marks)
    grace = grace_questions(exam)
    key = validate_key(json.loads(exam.answer_key_json or "{}"), exam.layout, grace, complete=True, rules=rules)
    numeric = sheet.numeric_responses or {}
    if required_numeric(rules, grace) - numeric.keys():
        raise ValueError("Enter or confirm blank for every numerical response before evaluating this sheet.")
    if rules:
        answers = {**answers, **{str(q): numeric.get(str(q), "") for q, rule in rules.items() if rule.kind == "numeric"}}
    sheet.answers_json = json.dumps(answers)

    db.query(SheetQuestionResult).filter(SheetQuestionResult.sheet_id == sheet.id).delete()
    counts = dict.fromkeys("RWLIP", 0)
    score = 0.0
    max_score = max_marks(exam, rules=rules)

    total_q = exam.layout.total_questions
    options = set(exam.layout.options.upper())
    rows: list[dict] = []
    for q in range(1, total_q + 1):
        marked = (answers.get(str(q)) or "").strip().upper()
        correct = (key.get(str(q)) or "").strip().upper()
        mapping = subject_for_question(exam, q)
        if rules:
            rwl, awarded = question_award(rules[q], marked, correct, grace=q in grace)
        elif q in grace or (marked in options and marked == correct):
            rwl, awarded = "R", exam.correct_marks
        elif not marked:
            rwl, awarded = "L", exam.unattempted_marks
        elif marked not in options:
            rwl, awarded = "I", exam.wrong_marks
        else:
            rwl, awarded = "W", exam.wrong_marks
        counts[rwl] += 1
        score += awarded
        rows.append(
            {
                "sheet_id": sheet.id,
                "question_no": q,
                "subject_id": mapping.subject_id if mapping else None,
                "marked": marked,
                "correct": correct,
                "rwl": rwl,
            }
        )
    # One statement for the whole sheet: the ORM needs the generated primary key
    # of every row, so add() emits an INSERT per question instead.
    if rows:
        db.execute(insert(SheetQuestionResult), rows)

    sheet.right_count = counts["R"]
    sheet.wrong_count = counts["W"]
    sheet.left_count = counts["L"]
    sheet.invalid_count = counts["I"]
    sheet.partial_count = counts["P"]
    sheet.raw_score = round(score, 2)
    sheet.max_score = round(max_score, 2)
    if alignment is not None:
        previous=json.loads(sheet.alignment_json or '{}')
        current=dict(alignment)
        if previous.get('manual_roll_confirmation'):
            current['manual_roll_confirmation']=previous['manual_roll_confirmation']
        sheet.alignment_json = json.dumps(current)
    bind_sheet_student(db, exam, sheet, detected_roll, scored=True)

    warning = alignment_warning(alignment)
    if warning:
        # Answers off a page that is still tilted may come from neighbouring
        # bubbles, so the sheet goes to the review queue instead of reporting a
        # score nobody can check.
        sheet.status = "unmatched"
        existing = (sheet.error_message or "").strip()
        sheet.error_message = f"{existing} {warning}".strip() if existing else warning

    from .profile_models import record_cohort
    record_cohort(db,sheet)


def rescore_stored_sheets(db: Session, exam: Exam) -> None:
    rules = rules_for(exam)
    required = required_numeric(rules, grace_questions(exam))
    for sheet in exam.sheets:
        if sheet.status not in ("evaluated", "unmatched"):
            continue
        answers = json.loads(sheet.answers_json or "{}")
        if rules and not answers:
            continue
        if required - (sheet.numeric_responses or {}).keys():
            # Removing numerical grace can make a previously scored scan incomplete.
            db.query(SheetQuestionResult).filter_by(sheet_id=sheet.id).delete()
            sheet.raw_score = sheet.max_score = 0
            sheet.right_count = sheet.wrong_count = sheet.left_count = sheet.invalid_count = sheet.partial_count = 0
            sheet.answers_json = "{}"
            sheet.status = "uploaded"
            sheet.error_message = "Confirm the newly required numerical responses and evaluate this scan again."
            continue
        try:
            alignment = json.loads(sheet.alignment_json or "{}") or None
        except ValueError:
            alignment = None
        score_sheet(db, exam, sheet, answers, sheet.detected_roll, alignment=alignment)


def rwl_bucket(rows: list[SheetQuestionResult], exam: Exam, name: str, subject_id, start_q: int, end_q: int, *, rules=None, grace=None) -> dict:
    tally = dict.fromkeys("RWLIP", 0)
    for row in rows:
        if row.rwl in tally:
            tally[row.rwl] += 1
    right, wrong, left, invalid = tally["R"], tally["W"], tally["L"], tally["I"]
    total = len(rows)
    attempted = right + wrong + invalid + tally["P"]
    rules = rules_for(exam) if rules is None else rules
    if rules:
        grace = grace_questions(exam) if grace is None else grace
        score = sum(question_award(rules[row.question_no], row.marked, row.correct, grace=row.question_no in grace)[1] for row in rows)
        max_score = sum(rules[row.question_no].correct_marks for row in rows)
    else:
        score = right * exam.correct_marks + wrong * exam.wrong_marks + left * exam.unattempted_marks + invalid * exam.wrong_marks
        max_score = total * exam.correct_marks
    accuracy = (right / attempted * 100) if attempted else 0.0
    return {
        "subject_id": subject_id,
        "subject_name": name,
        "start_q": start_q,
        "end_q": end_q,
        "right": right,
        "wrong": wrong,
        "left": left,
        "invalid": invalid,
        "partial": tally["P"],
        "attempted": attempted,
        "total": total,
        "accuracy": round(accuracy, 2),
        "score": round(score, 2),
        "max_score": round(max_score, 2),
    }


def _mapping_slots(mappings: list) -> dict[int, list[int]]:
    """Map a question number to the mappings that cover it, built once."""
    slots: dict[int, list[int]] = {}
    for index, mapping in enumerate(mappings):
        for q in range(mapping.start_q, mapping.end_q + 1):
            slots.setdefault(q, []).append(index)
    return slots


def _split_by_mapping(rows: list[SheetQuestionResult], mappings: list, slots: dict[int, list[int]]) -> list[list]:
    subsets: list[list] = [[] for _ in mappings]
    for row in rows:
        for index in slots.get(row.question_no, ()):
            subsets[index].append(row)
    return subsets


def build_analytics(exam: Exam) -> dict:
    candidates = [s for s in exam.sheets if s.status == "evaluated" and s.student_id is not None]
    counts = defaultdict(int)
    for sheet in candidates:
        counts[sheet.student_id] += 1
    # Duplicates need an explicit decision; do not silently choose a score.
    sheets = [s for s in candidates if counts[s.student_id] == 1]
    results = []
    mappings = sorted(exam.subject_maps, key=lambda m: m.start_q)
    slots = _mapping_slots(mappings)
    rules = rules_for(exam)
    grace = grace_questions(exam) if rules else set()
    for sheet in sheets:
        student = sheet.student
        subjects = []
        qrows = sheet.question_results
        for mapping, subset in zip(mappings, _split_by_mapping(qrows, mappings, slots)):
            subjects.append(
                rwl_bucket(
                    subset,
                    exam,
                    mapping.subject.name,
                    mapping.subject_id,
                    mapping.start_q,
                    mapping.end_q,
                    rules=rules, grace=grace,
                )
            )
        overall = rwl_bucket(qrows, exam, "Overall", None, 1, exam.layout.total_questions, rules=rules, grace=grace)
        pct = (sheet.raw_score / sheet.max_score * 100) if sheet.max_score else 0
        results.append(
            {
                "sheet_id": sheet.id,
                "roll_no": student.roll_no if student else sheet.detected_roll,
                "name": student.name if student else "Unmatched sheet",
                "class_name": student.class_name if student else "",
                "section": student.section if student else "",
                "right": sheet.right_count,
                "wrong": sheet.wrong_count,
                "left": sheet.left_count,
                "invalid": sheet.invalid_count,
                "partial": sheet.partial_count or 0,
                "score": sheet.raw_score,
                "max_score": sheet.max_score,
                "percentage": round(pct, 2),
                "rank": None,
                "subjects": subjects,
                "_overall": overall,
            }
        )
    results.sort(key=lambda r: (-r["score"], r["roll_no"]))
    for i, row in enumerate(results, start=1):
        row["rank"] = i

    appeared = len(results)
    scores = [r["score"] for r in results]
    all_rows = [q for s in sheets for q in s.question_results]
    overall = rwl_bucket(all_rows, exam, "Overall", None, 1, exam.layout.total_questions if exam.layout else 0, rules=rules, grace=grace)
    subject_stats = []
    for mapping, subset in zip(mappings, _split_by_mapping(all_rows, mappings, slots)):
        subject_stats.append(
            rwl_bucket(subset, exam, mapping.subject.name, mapping.subject_id, mapping.start_q, mapping.end_q, rules=rules, grace=grace)
        )

    item = defaultdict(lambda: {"R": 0, "W": 0, "L": 0, "I": 0, "P": 0, "correct": ""})
    for row in all_rows:
        item[row.question_no][row.rwl] += 1
        item[row.question_no]["correct"] = row.correct
    item_analysis = [
        {
            "question_no": q,
            "correct": data["correct"],
            "right": data["R"],
            "wrong": data["W"],
            "left": data["L"],
            "invalid": data["I"],
            "partial": data["P"],
            "difficulty": round(1 - (data["R"] / max(appeared, 1)), 3),
        }
        for q, data in sorted(item.items())
    ]

    for row in results:
        row.pop("_overall", None)

    return {
        "exam_id": exam.id,
        "exam_name": exam.name,
        "marking_scheme": getattr(exam, "marking_scheme", None) or "standard",
        "published": exam.status == "published",
        "excluded_sheets": len(exam.sheets) - len(sheets),
        "appeared": appeared,
        "average_score": round(sum(scores) / appeared, 2) if appeared else 0,
        "highest_score": max(scores) if scores else 0,
        "lowest_score": min(scores) if scores else 0,
        "overall_rwl": overall,
        "subjects": subject_stats,
        "results": results,
        "item_analysis": item_analysis,
    }
