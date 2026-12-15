from __future__ import annotations
import csv
import hashlib
from io import BytesIO, StringIO
import json
import unicodedata
import zipfile
from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from sqlalchemy.orm import Session, selectinload
from .models import Exam, Subject
from .syllabus_models import Curriculum, SyllabusNode, ExamSyllabus, QuestionMapping


def norm(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).split()).casefold()


def clean_name(value):
    has_reserved_character=any(c in value for c in ('|','\x00','\x1f'))
    value=' '.join(value.split())
    if not value or len(value)>160 or has_reserved_character:
        raise HTTPException(400,'Use a name of 1–160 characters without vertical bars (|) or reserved control characters.')
    return value


def curriculum(db, curriculum_id):
    row=db.get(Curriculum,curriculum_id)
    if not row:raise HTTPException(404,'Syllabus not found')
    return row


def chapter_key(name, class_name='', branch='', unit=''):
    if not any((class_name, branch, unit)):
        return norm(name)
    context='\x1f'.join(map(norm,[class_name,branch,unit,name]))
    return norm(name)[:100]+'\x1f'+hashlib.sha256(context.encode()).hexdigest()


def path_parts(subject, class_name, branch, unit, names):
    return [subject]+([f'Class {class_name}'] if class_name else [])+([branch] if branch else [])+([unit] if unit else [])+names


def catalog(db:Session,curriculum_id:int, *, subject_id:int|None=None):
    c=curriculum(db,curriculum_id)
    subjects={s.id:s.name for s in db.query(Subject).all()}
    query=db.query(SyllabusNode).filter_by(curriculum_id=curriculum_id)
    if subject_id is not None:query=query.filter_by(subject_id=subject_id)
    nodes=query.order_by(SyllabusNode.id).all()
    by_id={n.id:n for n in nodes}
    result=[]
    for n in nodes:
        chain=[n];parent=n.parent_id
        while parent:
            p=by_id.get(parent)
            if p is None or len(chain)>3:raise HTTPException(409,'Syllabus hierarchy requires repair')
            chain.insert(0,p);parent=p.parent_id
        chapter=chain[0]
        parts=path_parts(subjects.get(n.subject_id,'Unknown subject'),chapter.class_name,chapter.branch,chapter.unit,[p.name for p in chain])
        result.append({'id':n.id,'curriculum_id':c.id,'subject_id':n.subject_id,'subject_name':parts[0],
                       'class_name':chapter.class_name,'branch':chapter.branch,'unit':chapter.unit,
                       'parent_id':n.parent_id,'level':n.level,'name':n.name,'description':n.description,
                       'archived':n.archived,'effective_archived':c.archived or any(p.archived for p in chain),
                       'path':' > '.join(parts),'ancestors':[p.id for p in chain[:-1]]})
    return sorted(result,key=lambda n:norm(n['path']))


def read_table(filename,data,required,max_rows=5000,*,sheet_name=None,aliases=None):
    if not data or len(data)>5_000_000:raise HTTPException(400,'Upload a CSV or XLSX file no larger than 5 MB.')
    try:
        if filename.lower().endswith('.xlsx'):
            with zipfile.ZipFile(BytesIO(data)) as archive:
                if sum(x.file_size for x in archive.infolist())>30_000_000:raise ValueError('Workbook is too large')
            wb=load_workbook(BytesIO(data),read_only=True,data_only=False)
            try:
                sheet=wb[sheet_name] if sheet_name and sheet_name in wb.sheetnames else wb.worksheets[0]
                rows=[]
                for cells in sheet.iter_rows():
                    if len(rows)>max_rows:raise ValueError('Too many rows')
                    if any(c.data_type=='f' for c in cells):raise ValueError('Use values rather than formulas')
                    rows.append([str(c.value).strip() if c.value is not None else '' for c in cells[:20]])
            finally:wb.close()
        elif filename.lower().endswith('.csv'):
            rows=list(csv.reader(StringIO(data.decode('utf-8-sig'))))
        else:raise ValueError('Use a .csv or .xlsx file')
        if not rows:raise ValueError('The file is empty')
        headers=[(aliases or {}).get(norm(h),norm(h)) for h in rows[0]]
        if len(set(headers))!=len(headers):raise ValueError('Column headings must be unique')
        if not set(required).issubset(headers):raise ValueError('Required columns: '+', '.join(required))
        if len(rows)>max_rows+1:raise ValueError(f'Maximum {max_rows} rows per import')
        output=[]
        for line,values in enumerate(rows[1:],2):
            if not any(values):continue
            if any(len(value)>2000 for value in values):raise ValueError(f'Row {line}: a cell is too long')
            output.append((line,{header:values[i] if i<len(values) else '' for i,header in enumerate(headers)}))
        if not output:raise ValueError('Include at least one data row')
        return output
    except HTTPException:raise
    except Exception as exc:raise HTTPException(400,f'Could not import file: {exc}') from exc


def workbook(headers,rows,catalog_rows=None,*,sheet_name="Data"):
    wb=Workbook();ws=wb.active;ws.title=sheet_name;ws.append(headers)
    def append(sheet,row):
        sheet.append(row)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value,str):cell.data_type='s'
    for row in rows:append(ws,row)
    if catalog_rows is not None:
        cat=wb.create_sheet('Concept catalogue');cat.append(['Concept','Level','Archived','Reference'])
        for n in catalog_rows:append(cat,[n['path'],n['level'],'Yes' if n['effective_archived'] else 'No',f'#{n["id"]}'])
    for sheet in wb:
        sheet.freeze_panes='A2';sheet.auto_filter.ref=sheet.dimensions
        for column in sheet.columns:sheet.column_dimensions[column[0].column_letter].width=25
    buf=BytesIO();wb.save(buf);wb.close();return buf.getvalue()


def mapping_dict(row):
    return {'question_no':row.question_no,'concept_ids':[link.node_id for link in row.concepts],
            'primary_concept_id':row.primary_concept_id,'difficulty':row.difficulty,'skill':row.skill,'note':row.note}


def mapping_rows(db,exam_id):
    return db.query(QuestionMapping).options(selectinload(QuestionMapping.concepts)).filter_by(exam_id=exam_id).order_by(QuestionMapping.question_no).all()


def question_mapping(db,exam_id):
    exam=db.get(Exam,exam_id)
    if not exam:raise HTTPException(404,'Exam not found')
    assignment=db.get(ExamSyllabus,exam_id)
    rows=[mapping_dict(r) for r in mapping_rows(db,exam_id)]
    from .scoring import grace_questions
    grace=grace_questions(exam);tagged={r['question_no'] for r in rows if r['concept_ids']}
    eligible=set(range(1,exam.layout.total_questions+1))-grace
    subjects=[]
    for m in sorted(exam.subject_maps,key=lambda m:m.start_q):
        numbers=set(range(m.start_q,m.end_q+1))&eligible
        subjects.append({'subject_id':m.subject_id,'name':m.subject.name,'start_q':m.start_q,'end_q':m.end_q,'eligible':len(numbers),'mapped':len(numbers&tagged)})
    return {'exam_id':exam_id,'total_questions':exam.layout.total_questions,'curriculum_id':assignment.curriculum_id if assignment else None,
            'eligible_questions':len(eligible),'mapped_eligible':len(eligible&tagged),'grace_questions':sorted(grace),'subjects':subjects,
            'revision':assignment.revision if assignment else 0,'questions':rows,
            'mapped':sum(bool(r['concept_ids']) for r in rows),'linked':sum(len(r['concept_ids'])>1 for r in rows)}
