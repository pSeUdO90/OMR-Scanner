from types import SimpleNamespace

from app.analytics.service import _scenarios
from app.marking import Rule


def test_scenarios_use_available_outcomes_and_section_rules():
    exam = SimpleNamespace(correct_marks=4, wrong_marks=-1, unattempted_marks=0)
    questions = [
        SimpleNamespace(question_no=1, outcome="blank", marks=0),
        SimpleNamespace(question_no=2, outcome="wrong", marks=-1),
        SimpleNamespace(question_no=3, outcome="right", marks=4),
    ]
    rules = {
        1: Rule("single", 3, -1),
        2: Rule("multiple", 4, -1),
        3: Rule("single", 3, -1),
    }

    rows = _scenarios(3, 10, questions, exam=exam, rules=rules)

    assert rows[1].converted_skips == 1
    assert rows[1].converted_wrongs == 0
    assert rows[1].gain == 3
    assert rows[2].converted_skips == 0
    assert rows[2].converted_wrongs == 1
    assert rows[2].gain == 5
    assert rows[3].converted_skips == 1
    assert rows[3].converted_wrongs == 1
    assert rows[3].projected_score == 10


def test_scenarios_do_not_invent_five_conversions():
    exam = SimpleNamespace(correct_marks=4, wrong_marks=-1, unattempted_marks=0)
    questions = [SimpleNamespace(question_no=1, outcome="blank", marks=0)]

    rows = _scenarios(0, 4, questions, exam=exam, rules={})

    assert rows[1].converted_skips == 1
    assert rows[1].gain == 4
    assert rows[2].converted_wrongs == 0
    assert rows[3].converted_skips == 1
    assert rows[3].converted_wrongs == 0
