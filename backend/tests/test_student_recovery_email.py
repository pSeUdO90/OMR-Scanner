from io import BytesIO
from openpyxl import Workbook
import pytest
from pydantic import ValidationError
from app.schemas import StudentIn
from app.xlsx_io import parse_students_xlsx
from app import academic_sync as sync
from app.database import SessionLocal
from app.models import Student

def test_student_email_validation():
 assert StudentIn(roll_no='email-fixture',name='Email',email=' Parent@Example.test ').email=='parent@example.test'
 with pytest.raises(ValidationError):StudentIn(roll_no='email-fixture',name='Email',email='bad\r\nheader')

def workbook(headers,row):
 w=Workbook();w.active.append(headers);w.active.append(row);b=BytesIO();w.save(b);return b.getvalue()

def test_email_import_and_legacy_omission():
 assert parse_students_xlsx(workbook(['Roll No','Student Name'],['email-legacy','Legacy']))[0].get('email') is None
 assert parse_students_xlsx(workbook(['Roll No','Student Name','Recovery Email'],['email-1','Email','PARENT@example.test']))[0]['email']=='parent@example.test'
 with pytest.raises(ValueError):parse_students_xlsx(workbook(['Roll No','Student Name','Recovery Email'],['email-bad','Email','invalid']))

def test_sync_retains_website_email_without_changing_desktop_schema():
 with SessionLocal() as db:
  student=Student(roll_no='email-sync-fixture',name='Email Sync',email='parent@example.test');db.add(student);db.commit();uid=student.id
 try:
  document,_=sync.snapshot('masters');record=next(r for r in document['tables']['students'] if r['id']==uid)
  assert 'email' not in record
  sync.validate_document(document)
  assert sync.apply_documents([document],{'masters':sync.fingerprint(document)},dry_run=True)['ok']
  with SessionLocal() as db:assert db.get(Student,uid).email=='parent@example.test'
 finally:
  with SessionLocal() as db:db.query(Student).filter_by(id=uid).delete();db.commit()
