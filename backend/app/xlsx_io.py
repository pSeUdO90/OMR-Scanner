from __future__ import annotations

from io import BytesIO

from openpyxl import Workbook, load_workbook

HEADER_ALIASES = {
    "email": {"email", "recovery email", "student email", "parent email"},
    "roll_no": {"roll no", "roll", "rollno", "roll_no", "roll number"},
    "name": {"student name", "name", "candidate name"},
    "gender": {"gender", "sex"},
    "class_name": {"class", "class_name", "class name", "std"},
    "section": {"section", "sec"},
    "session": {"session", "academic session", "year"},
}


def _norm(value: object) -> str:
    return str(value or "").strip()


def parse_students_xlsx(content: bytes) -> list[dict[str, str]]:
    try:
        wb = load_workbook(BytesIO(content), data_only=True,read_only=True)
        try:rows=list(wb.active.iter_rows(values_only=True))
        finally:wb.close()
    except Exception as exc:
        raise ValueError('Could not read the XLSX file. Upload a valid Excel .xlsx workbook.') from exc
    if not rows:
        return []
    headers = [_norm(h).lower() for h in rows[0]]
    index: dict[str, int] = {}
    for i, header in enumerate(headers):
        for field, aliases in HEADER_ALIASES.items():
            if header in aliases:
                index[field] = i
    if "roll_no" not in index or "name" not in index:
        raise ValueError("XLSX must include Roll No and Student Name columns.")
    students = []
    seen={};duplicates={}
    for excel_row,row in enumerate(rows[1:],2):
        roll = _norm(row[index["roll_no"]] if index["roll_no"] < len(row) else "")
        name = _norm(row[index["name"]] if index["name"] < len(row) else "")
        if not roll or not name:
            continue
        if roll in seen:
            duplicates.setdefault(roll,[seen[roll]]).append(excel_row)
        else:seen[roll]=excel_row
        students.append(
            {
                "roll_no": roll,
                "name": name,
                "gender": _norm(row[index["gender"]]) if "gender" in index else "",
                "class_name": _norm(row[index["class_name"]]) if "class_name" in index else "",
                "section": _norm(row[index["section"]]) if "section" in index else "",
                "session": _norm(row[index["session"]]) if "session" in index else "",
            }
        )
    if "email" in index:
        import re
        usable=[row for row in rows[1:] if _norm(row[index["roll_no"]] if index["roll_no"]<len(row) else "") and _norm(row[index["name"]] if index["name"]<len(row) else "")]
        for student,row in zip(students,usable):
            email=_norm(row[index["email"]] if index["email"]<len(row) else "").lower()
            if email and (len(email)>254 or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+",email)):
                raise ValueError("Invalid recovery email for Roll No "+student["roll_no"]+". No students were imported.")
            student["email"]=email
    if duplicates:
        details='; '.join(f'{roll} (Excel rows '+', '.join(map(str,lines))+')' for roll,lines in list(duplicates.items())[:20])
        raise ValueError('Duplicate Roll No in the uploaded file: '+details+'. Each student must have a unique roll number. Correct these rows and upload again. No students were imported.')
    return students


def students_template_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Students"
    ws.append(["Roll No", "Student Name", "Gender", "Class", "Section", "Session", "Recovery Email"])
    ws.append(["2400100001", "Aarav Mishra", "M", "12", "A", "2025-26"])
    ws.append(["2400100002", "Diya Patnaik", "F", "12", "A", "2025-26"])
    ws.append(["2400100003", "Rohan Das", "M", "12", "B", "2025-26"])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
