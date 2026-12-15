"""Section-based JEE Advanced marking, shared by evaluation and reports."""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from math import isfinite
from typing import Literal

from pydantic import BaseModel, ConfigDict

JEE_ADV = "iit_jee_adv"
MarkingScheme = Literal["standard", "iit_jee_adv"]
QuestionKind = Literal["single", "multiple", "numeric", "match"]
_DEFAULTS = {"single": (3, -1), "multiple": (4, -1), "numeric": (4, 0), "match": (4, -1)}
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)")


class MarkingSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_q: int
    end_q: int
    kind: QuestionKind
    correct_marks: float | None = None
    wrong_marks: float | None = None


@dataclass(frozen=True)
class Rule:
    kind: str
    correct_marks: float
    wrong_marks: float
    blank_marks: float = 0


def section_rules(scheme, sections, layout) -> dict[int, Rule]:
    if scheme != JEE_ADV:
        if sections:
            raise ValueError("Select IIT-JEE ADV before adding marking sections.")
        return {}
    if len(layout.options) != 4 or set(layout.options.upper()) != set("ABCD"):
        raise ValueError("IIT-JEE ADV requires a four-option A–D layout.")
    rules = {}
    expected = 1
    total = layout.total_questions
    for section in sorted(sections, key=lambda row: row.start_q):
        if section.start_q != expected or not expected <= section.end_q <= total:
            raise ValueError(f"Marking sections must cover questions 1–{total} exactly once; check question {expected}.")
        full_default, wrong_default = _DEFAULTS[section.kind]
        full = full_default if section.correct_marks is None else section.correct_marks
        wrong = wrong_default if section.wrong_marks is None else section.wrong_marks
        if not (isfinite(full) and isfinite(wrong) and 0 < full <= 100 and -100 <= wrong <= 0):
            raise ValueError("Full marks must be between 0 (exclusive) and 100; wrong marks between −100 and 0.")
        if section.kind == "multiple" and full != 4:
            raise ValueError("JEE Advanced multiple-correct questions must award +4 for full credit.")
        rule = Rule(section.kind, full, wrong)
        rules.update((q, rule) for q in range(expected, section.end_q + 1))
        expected = section.end_q + 1
    if expected != total + 1 or not rules:
        raise ValueError(f"Marking sections must cover questions 1–{total} exactly once; check question {expected}.")
    return rules


def rules_for(exam) -> dict[int, Rule]:
    if getattr(exam, "marking_scheme", None) != JEE_ADV:
        return {}
    sections = [MarkingSection.model_validate(row) for row in exam.marking_sections]
    return section_rules(JEE_ADV, sections, exam.layout)


def max_marks(exam, start=1, end=None, *, rules=None) -> float:
    if end is None:
        end = exam.layout.total_questions
    rules = rules_for(exam) if rules is None else rules
    if not rules:
        return (end - start + 1) * exam.correct_marks
    return sum(rules[q].correct_marks for q in range(start, end + 1))


def numeric_value(value: str) -> Decimal:
    if len(value) > 40 or not _NUMBER.fullmatch(value):
        raise ValueError("Enter a number such as -12, 0, or 2.50.")
    return Decimal(value)


def numeric_bounds(answer: str) -> tuple[Decimal, Decimal]:
    parts = answer.split(":")
    if not 1 <= len(parts) <= 2:
        raise ValueError("Use a number or an inclusive range such as 2.49:2.51.")
    lo, hi = numeric_value(parts[0]), numeric_value(parts[-1])
    if lo > hi:
        raise ValueError("The first value in a numerical range cannot exceed the last.")
    return lo, hi


def canonical_key(rule: Rule, answer: str) -> str:
    if rule.kind == "numeric":
        answer = ":".join(part.strip() for part in answer.split(":"))
        numeric_bounds(answer)
        return answer
    if rule.kind == "multiple":
        if not answer or len(set(answer)) != len(answer) or not set(answer) <= set("ABCD"):
            raise ValueError("Enter each correct option once (for example ABD).")
        return "".join(sorted(answer))
    if len(answer) != 1 or answer not in "ABCD":
        raise ValueError("Choose one option A–D.")
    return answer


def question_award(rule: Rule, marked: str, correct: str, *, grace=False) -> tuple[str, float]:
    if grace or correct == "GG":
        return "R", rule.correct_marks
    if not marked:
        return "L", rule.blank_marks
    if rule.kind == "numeric":
        try:
            value = numeric_value(marked)
        except ValueError:
            return "I", rule.wrong_marks
        lo, hi = numeric_bounds(correct)
        return ("R", rule.correct_marks) if lo <= value <= hi else ("W", rule.wrong_marks)
    if marked == "MULTI" or not set(marked) <= set("ABCD"):
        return "I", rule.wrong_marks
    if rule.kind == "multiple":
        selected, key = set(marked), set(correct)
        if len(selected) != len(marked):
            return "I", rule.wrong_marks
        if selected == key:
            return "R", rule.correct_marks
        if selected < key:
            return "P", float(len(selected))
        return "W", rule.wrong_marks
    if len(marked) != 1:
        return "I", rule.wrong_marks
    return ("R", rule.correct_marks) if marked == correct else ("W", rule.wrong_marks)


def required_numeric(rules, grace=()) -> set[str]:
    return {str(q) for q, rule in rules.items() if rule.kind == "numeric" and q not in grace}
