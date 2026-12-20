from datetime import date
import json
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from app import academic_sync as sync
from app.database import Base
from test_academic_sync import copies,sql

def seed_exam(root,*,roster=False,teacher=False):
 engine=create_engine('sqlite:///'+str(root/'database/omr.db'))
 with engine.begin() as db:
  db.execute(Base.metadata.tables['omr_layouts'].insert(),{'id':1,'slug':'scope-layout','name':'Scope layout','total_questions':1,'options':'ABCD','config_json':'{}'})
  db.execute(Base.metadata.tables['exams'].insert(),{'id':1,'name':'New exam','exam_date':date(2026,12,20),'exam_type':'Mock','layout_id':1,'teacher_ids':[1] if teacher else []})
  if roster:
   db.execute(Base.metadata.tables['exam_rosters'].insert(),{'exam_id':1,'scope_json':'[]','captured_at':'2026-12-20'})
   db.execute(Base.metadata.tables['exam_roster_members'].insert(),{'exam_id':1,'student_id':1,'roll_no':'02680108','name':'Office roster student','class_name':'','section':''})
  if teacher:db.execute(Base.metadata.tables['teachers'].insert(),{'id':1,'name':'Teacher','email':'test@example.test','phone':'9000000000','user_id':1})
 engine.dispose()

def student(roll):sql("INSERT INTO students (id,roll_no,name,gender,class_name,section,session) VALUES (1,?,'Student','M','','','2026')",(roll,))

def test_unreferenced_student_id_conflict_does_not_block_exam_catalog(copies):
 with copies('website') as root:
  student('02680108');seed_exam(root);document,_=sync.snapshot('exams')
 with copies('local'):
  student('2582029');before=sync.manifest(['masters'])['masters']['digest']
  sync.apply_documents([document],{'exams':sync.manifest(['exams'])['exams']['digest']})
  assert sync.manifest(['masters'])['masters']['digest']==before
  with sync.connect_db() as db:assert db.execute('SELECT name FROM exams').fetchone()[0]=='New exam'

def test_referenced_roster_student_conflict_still_blocks(copies):
 with copies('website') as root:
  student('02680108');seed_exam(root,roster=True);document,_=sync.snapshot('exams')
 with copies('local'):
  student('2582029')
  with pytest.raises(HTTPException) as error:sync.apply_documents([document],{'exams':sync.manifest(['exams'])['exams']['digest']},dry_run=True)
  assert 'students' in error.value.detail
  with sync.connect_db() as db:assert db.execute('SELECT COUNT(*) FROM exams').fetchone()[0]==0

def test_roll_number_zeroes_are_not_stripped_to_force_a_match(copies):
 with copies('website') as root:
  student('02680108');seed_exam(root,roster=True);document,_=sync.snapshot('exams')
 with copies('local'):
  student('2680108')
  with pytest.raises(HTTPException):sync.apply_documents([document],{'exams':sync.manifest(['exams'])['exams']['digest']},dry_run=True)

def test_json_teacher_reference_checks_linked_account_identity(copies):
 with copies('website') as root:
  seed_exam(root,teacher=True);document,_=sync.snapshot('exams')
 with copies('local') as root:
  sql("UPDATE app_users SET username='different-owner' WHERE id=1")
  engine=create_engine('sqlite:///'+str(root/'database/omr.db'))
  with engine.begin() as db:db.execute(Base.metadata.tables['teachers'].insert(),{'id':1,'name':'Teacher','email':'test@example.test','phone':'9000000000','user_id':1})
  engine.dispose()
  with pytest.raises(HTTPException) as error:sync.apply_documents([document],{'exams':sync.manifest(['exams'])['exams']['digest']},dry_run=True)
  assert 'app_users' in error.value.detail

def test_template_subject_reference_is_not_ignored(copies):
 with copies('website') as root:
  seed_exam(root)
  sql('INSERT INTO exam_templates (id,name,description,config_json) VALUES (1,?,?,?)',('Template','',json.dumps({'layout_id':1,'subject_maps':[{'subject_id':1}]})))
  document,_=sync.snapshot('exams')
 with copies('local'):
  sql("UPDATE subjects SET name='Chemistry' WHERE id=1")
  with pytest.raises(HTTPException) as error:sync.apply_documents([document],{'exams':sync.manifest(['exams'])['exams']['digest']},dry_run=True)
  assert 'subjects' in error.value.detail

def test_catalog_keeps_website_only_exams_and_layouts(copies):
 with copies('website') as root:
  seed_exam(root);document,_=sync.snapshot('exams')
 with copies('local') as root:
  seed_exam(root);sql("UPDATE exams SET id=9,name='Website only exam'")
  engine=create_engine('sqlite:///'+str(root/'database/omr.db'))
  with engine.begin() as db:db.execute(Base.metadata.tables['omr_layouts'].insert(),{'id':2,'slug':'retained-layout','name':'Retained layout','total_questions':1,'options':'ABCD','config_json':'{}'})
  engine.dispose()
  result=sync.apply_documents([document],{'exams':sync.manifest(['exams'])['exams']['digest']})
  assert result['retained_catalog']['exams']==1 and result['retained_catalog']['omr_layouts']==1
  with sync.connect_db() as db:
   assert db.execute('SELECT COUNT(*) FROM exams').fetchone()[0]==2
   assert db.execute('SELECT COUNT(*) FROM omr_layouts').fetchone()[0]==2
