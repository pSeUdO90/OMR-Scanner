from datetime import date
from io import BytesIO
from types import SimpleNamespace

from openpyxl import Workbook, load_workbook

from app.exam_result_sheets import add_formatted_result_sheets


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
