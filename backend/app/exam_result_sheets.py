"""Printable exam results and the compact Right / Wrong / Left worksheet."""
from __future__ import annotations

from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


_GRID = Side(style="thin", color="A8B9BF")
_BORDER = Border(top=_GRID, bottom=_GRID, left=_GRID, right=_GRID)
_HEADER = Font(bold=True, color="23465A")
_BOLD = Font(bold=True)
_ACCENT = PatternFill("solid", fgColor="E7F5F8")
_PUBLICATION_HEADER = Font(bold=True, color="FFFFFF")
_PUBLICATION_FILL = PatternFill("solid", fgColor="079BC5")
_WRONG_FONT = InlineFont(b=True)
_CENTER = Alignment(horizontal="center", vertical="center")


def _number_label(value):
    return str(value).removesuffix(".0")


def _rwl_cell(result):
    if result is None:
        return "—"
    wrong = result["wrong"] + result["invalid"]
    return CellRichText(f'{result["right"]:02d} / ', TextBlock(_WRONG_FONT, f"{wrong:02d}"), f' / {result["left"]:02d}')


def _write_text(cell, value):
    # Keep leading zeroes, and do not interpret imported names as formulas.
    cell.value = value
    cell.data_type = "s"


def _style_table(sheet, *, header_row, widths, text_columns, bold_columns, publication=False):
    for column, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(column)].width = width
    for cells in sheet.iter_rows(min_row=header_row, max_col=len(widths)):
        for cell in cells:
            cell.border = _BORDER
            cell.alignment = Alignment(horizontal="left", vertical="center") if cell.column in text_columns else _CENTER
            if cell.row == header_row:
                cell.font = _PUBLICATION_HEADER if publication else _HEADER
                cell.fill = _PUBLICATION_FILL if publication else _ACCENT
                if publication:
                    cell.alignment = Alignment(horizontal=cell.alignment.horizontal, vertical="center", wrap_text=True)
            elif cell.column in bold_columns:
                cell.font = _BOLD
    sheet.sheet_view.showGridLines = False


def add_formatted_result_sheets(workbook, exam, analytics, app_url):
    mappings = sorted(exam.subject_maps, key=lambda row: row.start_q)
    codes = [(mapping.subject.code or "").strip().upper() or mapping.subject.name for mapping in mappings]
    exam_max = round(exam.layout.total_questions * exam.correct_marks, 2)
    maxima = [round((mapping.end_q - mapping.start_q + 1) * exam.correct_marks, 2) for mapping in mappings]

    summary = workbook.create_sheet("Rank list summary")
    summary.append([
        "Rank", "Roll No", "Name", "Class", "Section", "Score", "R", "W", "L", "TOT",
        *[label for code in codes for label in (f"{code} - R/W/L", code)],
        "Student scorecard",
    ])
    for cell in summary[1]:
        cell.data_type = "s"
    scorecard_column = summary.max_column
    explanation = "W includes invalid responses. Both use the exam’s wrong-answer mark. The detailed tabs still show Invalid separately."
    for column in (8, *range(11, scorecard_column, 2)):
        summary.cell(1, column).comment = Comment(explanation, "OMR")

    results = workbook.create_sheet("Result sheet")
    result_headers = ["Roll No", "Name", *[f"{code}\n{_number_label(maximum)}" for code, maximum in zip(codes, maxima)],
                      f"TOTAL\n{_number_label(exam_max)}", "RANK"]
    results.append(["GYANA VIKASH ENTRANCE DIVISION"])
    results.append([f"{exam.name.upper()} : {exam.exam_date:%d.%m.%Y} RESULT"])
    results.append(result_headers)
    result_last_col = len(result_headers)
    for title_row, font in ((1, Font(bold=True, size=20, color="315733")), (2, Font(bold=True, size=15))):
        results.merge_cells(start_row=title_row, start_column=1, end_row=title_row, end_column=result_last_col)
        results.cell(title_row, 1).data_type = "s"
        results.cell(title_row, 1).font = font
        results.cell(title_row, 1).alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for cell in results[3]:
        cell.data_type = "s"
    results.row_dimensions[1].height = 30
    results.row_dimensions[2].height = 34
    results.row_dimensions[3].height = 32

    for row in analytics["results"]:
        subjects = {item["subject_id"]: item for item in row["subjects"]}
        subject_scores = [subjects.get(mapping.subject_id) for mapping in mappings]
        score = f'{_number_label(row["score"])}/{_number_label(row["max_score"])}'
        summary.append([
            row["rank"], row["roll_no"], row["name"], row["class_name"], row["section"],
            score, row["right"], row["wrong"] + row["invalid"], row["left"], row["score"],
            *[value for item in subject_scores for value in (_rwl_cell(item), item["score"] if item else None)],
            "Open" if analytics["published"] else "Not published",
        ])
        for column in (2, 3, 4, 5):
            cell = summary.cell(summary.max_row, column)
            _write_text(cell, cell.value)
        if analytics["published"]:
            link = summary.cell(summary.max_row, scorecard_column)
            link.hyperlink = f"{app_url}/exams/{exam.id}/scorecards/{row['sheet_id']}"
            link.style = "Hyperlink"

        results.append([
            row["roll_no"], row["name"], *[item["score"] if item else None for item in subject_scores],
            row["score"], row["rank"],
        ])
        for column in (1, 2):
            cell = results.cell(results.max_row, column)
            _write_text(cell, cell.value)

    widths = [9, 15, 30, 13, 12, 14, 7, 7, 7, 10,
              *[width for code in codes for width in (min(50, max(17, len(code) + 10)), min(24, max(9, len(code) + 3)))], 20]
    _style_table(summary, header_row=1, widths=widths, text_columns={3}, bold_columns={8, 10, *range(12, scorecard_column, 2)})
    summary.freeze_panes = "D2"
    summary.auto_filter.ref = summary.dimensions

    _style_table(results, header_row=3, widths=[15, 32, *[min(24, max(10, len(code) + 2)) for code in codes], 12, 10],
                 text_columns={2}, bold_columns={result_last_col - 1}, publication=True)
    results.freeze_panes = "C4"
    results.print_area = results.dimensions
    results.print_title_rows = "1:3"
    results.sheet_properties.pageSetUpPr.fitToPage = True
    results.page_setup.paperSize = results.PAPERSIZE_A4
    results.page_setup.orientation = results.ORIENTATION_LANDSCAPE
    results.page_setup.fitToWidth = 1
    results.page_setup.fitToHeight = 0
    workbook.active = summary
