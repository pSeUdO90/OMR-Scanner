"""Bounded, validated and previewable imports of summary-level historical evidence."""
import csv
import hashlib
import json
import zipfile
from datetime import date
from io import BytesIO, StringIO
from xml.etree.ElementTree import ParseError
from pydantic import BaseModel, ConfigDict, Field, model_validator
from openpyxl import load_workbook
from .report_models import HistoricalTest

HEADERS = ['Test ID', 'Test name', 'Date', 'Exam type', 'Score', 'Max score', 'Subject', 'Subject score', 'Subject max', 'Syllabus', 'Comparison group']
BULK_HEADERS = ['Roll No', 'Student name', 'Score', 'Subject', 'Subject score', 'Subject max', 'Syllabus']
MAX_ROWS = 500
MAX_BYTES = 2 * 1024 * 1024


class SubjectMark(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100)
    score: float = Field(ge=-1_000_000, le=1_000_000)
    max_score: float = Field(gt=0, le=1_000_000)
    syllabus: str = Field(default='', max_length=3000)

    @model_validator(mode='after')
    def valid_score(self):
        if self.score > self.max_score:
            raise ValueError('Subject score cannot exceed its maximum')
        return self


class HistoricalTestIn(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, str_strip_whitespace=True)
    external_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    exam_date: date
    exam_type: str = Field(default='Other', min_length=1, max_length=60)
    score: float = Field(ge=-1_000_000, le=1_000_000)
    max_score: float = Field(gt=0, le=1_000_000)
    syllabus: str = Field(default='', max_length=6000)
    comparison_group: str = Field(default='', max_length=150)
    subjects: list[SubjectMark] = Field(default_factory=list, max_length=30)

    @model_validator(mode='after')
    def valid_test(self):
        if self.exam_date > date.today() or self.exam_date.year < 1900:
            raise ValueError('Use an actual past test date, from 1900 through today')
        if self.score > self.max_score:
            raise ValueError('Score cannot exceed the test maximum')
        names = [s.name.casefold() for s in self.subjects]
        if len(names) != len(set(names)):
            raise ValueError('A test cannot repeat a subject')
        maximum = sum(s.max_score for s in self.subjects)
        if maximum > self.max_score + .001:
            raise ValueError('Subject maxima exceed the test maximum')
        if self.subjects and abs(maximum - self.max_score) < .001 and abs(sum(s.score for s in self.subjects) - self.score) > .001:
            raise ValueError('Complete subject marks must add up to the test total')
        return self


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def records(db, student_id):
    rows = db.query(HistoricalTest).filter_by(student_id=student_id).order_by(HistoricalTest.id).all()
    return rows, hashlib.sha256(canonical([(r.id, r.data_json) for r in rows]).encode()).hexdigest()


def parse_file(content: bytes, filename: str, *, exam_details=None):
    if not content or len(content) > MAX_BYTES:
        raise ValueError('Upload a nonempty CSV or XLSX file up to 2 MB')
    if filename.lower().endswith('.csv'):
        try:
            table = list(csv.reader(StringIO(content.decode('utf-8-sig'))))
        except csv.Error as exc:
            raise ValueError('Invalid CSV or a field exceeding the supported size') from exc
    elif filename.lower().endswith('.xlsx'):
        with zipfile.ZipFile(BytesIO(content)) as archive:
            if sum(i.file_size for i in archive.infolist()) > 20 * 1024 * 1024:
                raise ValueError('Expanded workbook is too large')
        try:
            wb = load_workbook(BytesIO(content), read_only=True, data_only=False, keep_links=False)
        except (ParseError, EOFError, TypeError) as exc:
            raise ValueError('Invalid XLSX workbook. Save a fresh copy using the template.') from exc
        try:
            if not wb.worksheets:
                raise ValueError('The workbook has no data worksheet')
            ws = wb['Data'] if 'Data' in wb.sheetnames else wb.active
            if not hasattr(ws, 'iter_rows') or (ws.max_column or 0) > len(HEADERS):
                raise ValueError('Use a data worksheet with only the template columns')
            if (ws.max_row or 0) > MAX_ROWS + 1:
                raise ValueError('Import at most 500 rows at a time')
            table = []
            for row in ws.iter_rows():
                if len(table) > MAX_ROWS:
                    raise ValueError('Import at most 500 rows at a time')
                if any(cell.data_type == 'f' for cell in row):
                    raise ValueError('Replace spreadsheet formulas with their values before importing')
                table.append([cell.value for cell in row])
        finally:
            wb.close()
    else:
        raise ValueError('Choose a .csv or .xlsx file')
    if not table or len(table) > MAX_ROWS + 1:
        raise ValueError('Use the template with at most 500 data rows')
    headers = [str(v or '').strip().casefold() for v in table[0]]
    if exam_details is not None:
        allowed={h.casefold() for h in BULK_HEADERS}
        if len(set(headers))!=len(headers) or any(h not in allowed for h in headers) or not {'roll no','score'}.issubset(headers):
            raise ValueError('Use the old-exam marks template: Roll No and Score are required')
        grouped={}
        def text(value):
            if value is None:return ''
            if isinstance(value,float) and value.is_integer():return str(int(value))
            return str(value).strip()
        for number,cells in enumerate(table[1:],2):
            if not any(v is not None and str(v).strip() for v in cells):continue
            if any(v is not None and str(v).strip() for v in cells[len(headers):]):raise ValueError(f'Row {number}: values extend beyond the template headers')
            row=dict(zip(headers,cells));roll=text(row.get('roll no'));name=text(row.get('student name'))
            if not roll:raise ValueError(f'Row {number}: Roll No is required')
            entry=grouped.setdefault(roll,{'name':name,'rows':[]})
            if entry['name']!=name:raise ValueError(f'Row {number}: repeated rolls must have the same student name')
            entry['rows'].append([exam_details['external_id'],exam_details['name'],exam_details['exam_date'],exam_details['exam_type'],text(row.get('score')),exam_details['max_score'],text(row.get('subject')),text(row.get('subject score')),text(row.get('subject max')),text(row.get('syllabus')) or exam_details.get('syllabus',''),exam_details.get('comparison_group','')])
        if not grouped:raise ValueError('The file contains no marks')
        result=[]
        for roll,entry in grouped.items():
            stream=StringIO();writer=csv.writer(stream);writer.writerow(HEADERS);writer.writerows(entry['rows'])
            try:test=parse_file(stream.getvalue().encode('utf-8'),'marks.csv')[0]
            except ValueError as exc:raise ValueError(f'Roll {roll}: {exc}') from exc
            result.append({'roll_no':roll,'student_name':entry['name'],'test':test})
        return result
    required = HEADERS[:6]
    if any(h not in {name.casefold() for name in HEADERS} for h in headers):
        raise ValueError('Unknown column header. Use the provided marks template.')
    if len(set(headers)) != len(headers) or any(h.casefold() not in headers for h in required):
        raise ValueError('Use the template headers: ' + ', '.join(required))
    grouped = {}
    for number, cells in enumerate(table[1:], 2):
        if not any(v is not None and str(v).strip() for v in cells):
            continue
        row = dict(zip(headers, cells))
        def value(key, default=''):
            v = row.get(key.casefold())
            return default if v is None else str(v).strip()
        try:
            day = row.get('date')
            if hasattr(day, 'date'):
                day = day.date()
            item = HistoricalTestIn(external_id=value('Test ID'), name=value('Test name'), exam_date=day,
                exam_type=value('Exam type', 'Other') or 'Other', score=value('Score'), max_score=value('Max score'),
                comparison_group=value('Comparison group'))
            key = item.external_id.casefold()
            base = item.model_dump(mode='json')
            if key in grouped:
                previous = {k: v for k, v in grouped[key].items() if k not in ('subjects', 'syllabus')}
                if previous != {k: v for k, v in base.items() if k not in ('subjects', 'syllabus')}:
                    raise ValueError('Repeated test IDs must have identical name, date, type, total marks and comparison group')
            else:
                grouped[key] = base
            target = grouped[key]
            if value('Subject'):
                target['subjects'].append(SubjectMark(name=value('Subject'), score=value('Subject score'),
                    max_score=value('Subject max'), syllabus=value('Syllabus')).model_dump())
            elif value('Subject score') or value('Subject max'):
                raise ValueError('Supply a subject name with subject marks')
            syllabus = value('Syllabus')
            if syllabus and syllabus not in target['syllabus'].split('\n'):
                target['syllabus'] += ('\n' if target['syllabus'] else '') + syllabus
        except (ValueError, TypeError) as exc:
            raise ValueError(f'Row {number}: {exc}') from exc
    if not grouped:
        raise ValueError('The file contains no test marks')
    return [HistoricalTestIn.model_validate(v) for v in grouped.values()]
