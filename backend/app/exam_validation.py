"""Validation shared by draft editing, evaluation, and rescoring."""
from __future__ import annotations

import csv
import math
from io import StringIO

from .marking import canonical_key

def validate_marking(correct: float, wrong: float, blank: float) -> None:
    if not all(math.isfinite(v) for v in (correct, wrong, blank)):
        raise ValueError("Marks must be finite numbers")
    if correct <= 0 or wrong > correct or blank > correct:
        raise ValueError("Correct marks must be positive and at least as large as wrong and unattempted marks")


def validate_key(key: dict, layout, grace=(), *, complete: bool = False, rules=None) -> dict[str, str]:
    total = layout.total_questions
    if total < 1:
        raise ValueError("Layout must contain at least one question")
    options = set(layout.options.upper())
    clean = {}
    for number, answer in key.items():
        if not str(number).isascii() or not str(number).isdigit() or str(int(number)) != str(number):
            raise ValueError(f"Invalid question number: {number}")
        if not 1 <= int(number) <= total:
            raise ValueError(f"Question {number} is outside 1–{total}")
        answer = str(answer).strip().upper()
        if answer != "GG":
            if rules:
                try:
                    answer = canonical_key(rules[int(number)], answer)
                except ValueError as exc:
                    raise ValueError(f"Question {number}: {exc}") from exc
            elif len(answer) != 1 or answer not in options:
                raise ValueError(f"Question {number}: choose one of {layout.options}, or GG for grace")
        clean[str(number)] = answer
    grace = set(grace)
    if any(not 1 <= q <= total for q in grace):
        raise ValueError(f"Grace questions must be within 1–{total}")
    missing = [q for q in range(1, total + 1) if str(q) not in clean and q not in grace]
    if complete and missing:
        raise ValueError("Complete the answer key or assign grace for questions: " + ", ".join(map(str, missing)))
    return clean


def parse_key_text(text: str, options: str, *, structured_only: bool = False) -> dict[str, str]:
    text = text.lstrip("\ufeff").strip()
    if "," in text or "\t" in text:
        rows = csv.reader(StringIO(text), delimiter="\t" if "\t" in text else ",")
        key = {}
        for index, row in enumerate(rows):
            if not row or not any(part.strip() for part in row):
                continue
            if index == 0 and [p.strip().lower() for p in row] in (["question", "answer"], ["question_no", "answer"]):
                continue
            if len(row) != 2 or not row[0].strip().isascii() or not row[0].strip().isdigit():
                raise ValueError("Use CSV rows in question,answer format")
            q, answer = str(int(row[0].strip())), row[1].strip().upper()
            if q in key:
                raise ValueError(f"Duplicate answer for question {q}")
            key[q] = answer
        return key
    if structured_only:
        raise ValueError("For IIT-JEE ADV, use one question,answer CSV row per question so combinations and numbers are read correctly.")
    letters = "".join(text.upper().split());answers=[];position=0
    while position<len(letters):
        if letters[position:position+2]=='GG':answers.append('GG');position+=2
        elif letters[position] in options.upper():answers.append(letters[position]);position+=1
        else:raise ValueError(f"Answer key must contain only {options}, GG for grace, and whitespace")
    return {str(i + 1): answer for i, answer in enumerate(answers)}


def validate_subject_maps(maps: list[dict], total: int, subject_ids: set[int]) -> None:
    covered = set()
    seen = set()
    for m in maps:
        sid, start, end = m["subject_id"], m["start_q"], m["end_q"]
        if sid not in subject_ids:
            raise ValueError(f"Subject {sid} does not exist")
        if sid in seen:
            raise ValueError("Each subject can have only one question range")
        if not 1 <= start <= end <= total:
            raise ValueError(f"Subject question ranges must be within 1–{total}")
        questions = set(range(start, end + 1))
        if covered & questions:
            raise ValueError("Subject question ranges must not overlap")
        seen.add(sid)
        covered.update(questions)
