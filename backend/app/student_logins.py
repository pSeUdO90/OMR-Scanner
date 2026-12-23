"""Required one-to-one student logins. Existing passwords are never regenerated."""
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from contextlib import closing
from io import BytesIO
import sqlite3
from sqlalchemy import func
from fastapi import HTTPException
from openpyxl import Workbook
from .database import DATA_DIR,Base
from .models import AppUser,Student,UserSession
from .academic_models import StudentAccount
from .security import hash_password

def temporary_password(name):
 letters=''.join(c for c in name if c.isalpha())
 return (letters[:4].capitalize() if letters else 'Stud')+'123'

def ensure_login(db,student):
 db.flush();link=db.query(StudentAccount).filter_by(student_id=student.id).first()
 if link:
  user=db.get(AppUser,link.user_id)
  if not user or user.role!='student':raise HTTPException(409,'Review this student account link before continuing.')
  return user,None
 base=student.roll_no.strip();candidate=base;number=1
 while db.query(AppUser.id).filter(func.lower(AppUser.username)==candidate.lower()).first():
  candidate=base+'-student'+('' if number==1 else str(number));number+=1
 password=temporary_password(student.name);user=AppUser(username=candidate,password_hash=hash_password(password),display_name=student.name,role='student',is_active=True,must_change_password=True);db.add(user);db.flush();db.add(StudentAccount(user_id=user.id,student_id=student.id));db.flush()
 return user,password

def verified_backup():
 folder=DATA_DIR/'account-backups';folder.mkdir(parents=True,exist_ok=True);path=folder/('before-student-logins-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+uuid4().hex[:8]+'.db')
 with closing(sqlite3.connect((DATA_DIR/'omr.db').resolve().as_uri()+'?mode=ro',uri=True)) as source,closing(sqlite3.connect(path)) as target:
  source.backup(target)
  if target.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise HTTPException(503,'Account backup verification failed. Nothing was changed.')
 return path

def workbook(records):
 book=Workbook();sheet=book.active;sheet.title='New student logins';sheet.append(['Roll number','Student name','Username','Temporary password','Change required'])
 for student,user,password in records:
  sheet.append([student.roll_no,student.name,user.username,password,'Yes'])
  for cell in sheet[sheet.max_row]:cell.data_type='s';cell.number_format='@'
 for column,width in [('A',20),('B',32),('C',24),('D',24),('E',20)]:sheet.column_dimensions[column].width=width
 sheet.freeze_panes='A2';output=BytesIO();book.save(output);book.close();return output.getvalue()

def remove_login_for_deleted_profile(db,student):
 link=db.query(StudentAccount).filter_by(student_id=student.id).first()
 if not link:return
 user=db.get(AppUser,link.user_id)
 if not user or user.role!='student':raise HTTPException(409,'The student login link needs review; nothing was deleted.')
 owned={'user_sessions','academic_student_accounts','academic_receipts'}
 for table in Base.metadata.tables.values():
  for column in table.columns:
   if not any(fk.target_fullname=='app_users.id' for fk in column.foreign_keys):continue
   if table.name in owned:db.execute(table.delete().where(column==user.id))
   elif column.nullable:db.execute(table.update().where(column==user.id).values({column.name:None}))
   elif db.execute(table.select().where(column==user.id).limit(1)).first():raise HTTPException(409,'The login owns retained history and cannot be deleted.')
 db.delete(user)
