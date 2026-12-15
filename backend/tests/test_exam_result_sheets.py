from datetime import date
from io import BytesIO
from types import SimpleNamespace

from openpyxl import Workbook, load_workbook

from app.exam_result_sheets import add_formatted_result_sheets
from app.marking import JEE_ADV


def test_result_sheet_uses_exam_subject_codes_and_maxima_even_without_results():
    codes = ("PHY", "CHE", "BOT", "ZOO")
    mappings = [SimpleNamespace(
        subject_id=index, start_q=(index - 1) * 45 + 1, end_q=index * 45,
        subject=SimpleNamespace(name=name, code=code),
    ) for index, (name, code) in enumerate(zip(("Physics", "Chemistry", "Botany", "Zoology"), codes), 1)]
    exam = SimpleNamespace(
        name="Repeaters Test - 16", exam_date=date(2026, 12, 13), subject_maps=mappings[::-1],
        correct_marks=4, layout=SimpleNamespace(total_questions=180),
    )
    workbook = Workbook()
    add_formatted_result_sheets(workbook, exam, {"results": [], "published": False}, "")
    data = BytesIO()
    workbook.save(data)
    loaded = load_workbook(data)
    summary = loaded["Rank list summary"]
    assert tuple(summary.values)[0][10:-1] == tuple(label for code in codes for label in (f"{code} - R/W/L", code))
    result = loaded["Result sheet"]
    assert tuple(result.values)[2] == ("Roll No", "Name", "PHY\n180", "CHE\n180", "BOT\n180", "ZOO\n180", "TOTAL\n720", "RANK")
    assert result.max_row == 3 and result.freeze_panes == "C4"
    assert result.print_title_rows == "$1:$3"


def test_jee_printable_sheet_has_section_maxima_before_any_attempts():
    exam = SimpleNamespace(
        name="JEE Advanced mock", exam_date=date(2026, 12, 14),
        correct_marks=4, layout=SimpleNamespace(total_questions=5, options="ABCD"),
        marking_scheme=JEE_ADV,
        marking_sections=[
            {"start_q": 1, "end_q": 2, "kind": "single"},
            {"start_q": 3, "end_q": 4, "kind": "multiple"},
            {"start_q": 5, "end_q": 5, "kind": "numeric", "correct_marks": 2.5},
        ],
        subject_maps=[
            SimpleNamespace(subject_id=2, start_q=4, end_q=5, subject=SimpleNamespace(name="Maths", code="MAT")),
            SimpleNamespace(subject_id=1, start_q=1, end_q=3, subject=SimpleNamespace(name="Physics", code="PHY")),
        ],
    )
    workbook = Workbook()
    add_formatted_result_sheets(workbook, exam, {"results": [], "published": False}, "")
    summary = workbook["Rank list summary"]
    assert tuple(summary.values)[0][9:] == (
        "Partial", "TOT", "PHY - R/W/L", "PHY - Partial", "PHY", "MAT - R/W/L", "MAT - Partial", "MAT", "Student scorecard",
    )
    result = workbook["Result sheet"]
    assert tuple(result.values)[2] == ("Roll No", "Name", "PHY\n10", "MAT\n6.5", "TOTAL\n16.5", "RANK")
