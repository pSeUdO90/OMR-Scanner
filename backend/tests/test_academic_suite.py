import uuid
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import AppUser,Student,Subject
from app.academic_models import StudentAccount
from app.security import hash_password


@pytest.fixture(scope="module",autouse=True)
def cleanup_shared_academic_fixtures():
 from app.teacher_models import Teacher,TeacherAssignment
 from app.models import UserSession
 from app.academic_models import AcademicReceipt,AcademicDocument
 models=[TeacherAssignment,Teacher,StudentAccount,AcademicReceipt,AcademicDocument,UserSession,AppUser,Student,Subject]
 with SessionLocal() as db:
  initial={model:{tuple(getattr(row,c.name) for c in model.__table__.primary_key.columns) for row in db.query(model)} for model in models}
 yield
 with SessionLocal() as db:
  for model in models:
   for row in db.query(model).all():
    identity=tuple(getattr(row,c.name) for c in model.__table__.primary_key.columns)
    if identity not in initial[model]:db.delete(row)
   db.flush()
  db.commit()

def test_student_accounts_are_private_and_linked_to_shared_students():
 with SessionLocal() as db:
  a=Student(roll_no='ACA-'+uuid.uuid4().hex[:8],name='Academic Student A',class_name='12',section='A',session='2026-2027')
  b=Student(roll_no='ACA-'+uuid.uuid4().hex[:8],name='Academic Student B',class_name='12',section='B',session='2026-2027')
  db.add_all([a,b]);db.commit();aid,bid=a.id,b.id
 with TestClient(app) as admin:
  login=admin.post('/api/auth/login',json={'username':'admin','password':'admin'});assert login.status_code==200
  admin.headers['Authorization']='Bearer '+login.json()['token']
  username='academic-'+uuid.uuid4().hex[:8]
  created=admin.post('/api/users',json={'username':username,'password':'fixture-student-password','role':'student','student_id':aid})
  assert created.status_code==200,created.text
  assert created.json()['student_id']==aid
  duplicate=admin.post('/api/users',json={'username':username+'2','password':'fixture-student-password','role':'student','student_id':aid})
  assert duplicate.status_code==409
 with TestClient(app) as student:
  login=student.post('/api/auth/login',json={'username':username,'password':'fixture-student-password'});assert login.status_code==200
  student.headers['Authorization']='Bearer '+login.json()['token']
  assert student.get('/api/student-portal').status_code==403
  change=student.put('/api/auth/password',json={'current_password':'fixture-student-password','new_password':'new-fixture-student-password'})
  assert change.status_code==200
  own=student.get('/api/student-portal');assert own.status_code==200,own.text
  assert own.json()['student']['id']==aid
  assert 'Academic Student B' not in own.text
  for path in ['/api/students','/api/users','/api/exams','/api/subjects','/api/question-bank']:
   assert student.get(path).status_code==403,path
  assert student.get('/api/student-portal/exams/999999/reports/999999').status_code==404
  assert student.get('/api/academic-studio?action=state').status_code==403
 with TestClient(app) as admin:
  login=admin.post('/api/auth/login',json={'username':'admin','password':'admin'})
  admin.headers['Authorization']='Bearer '+login.json()['token']
  assert admin.delete('/api/students/'+str(aid)).status_code==200
 with SessionLocal() as db:
  assert db.get(Student,aid) is None
  assert db.query(AppUser).filter_by(username=username).first() is None

def test_student_role_has_no_staff_permission_fallback():
 from app.permissions import permissions_for_user
 with SessionLocal() as db:
  user=AppUser(username='not-persisted',password_hash=hash_password('fixture'),role='student')
  assert permissions_for_user(user,db)=={'student_portal':['view']}

def test_invalid_student_link_is_rejected():
 with TestClient(app) as client:
  login=client.post('/api/auth/login',json={'username':'admin','password':'admin'});client.headers['Authorization']='Bearer '+login.json()['token']
  r=client.post('/api/users',json={'username':'invalid-'+uuid.uuid4().hex,'password':'fixture-student-password','role':'student','student_id':999999999})
  assert r.status_code==400

def test_studio_uses_shared_teacher_assignments_and_progress():
 from datetime import datetime
 from zoneinfo import ZoneInfo
 from app.teacher_models import Teacher,TeacherAssignment
 from app.academic import AcademicClass,AcademicSection
 name='shared-'+uuid.uuid4().hex[:8]+'@example.test'
 with SessionLocal() as db:
  subject=Subject(name=name,code='Shared');db.add(subject);db.flush()
  user=AppUser(username=name,password_hash=hash_password('fixture-teacher-password'),display_name='Shared Teacher',role='teacher',teacher_subject_id=subject.id,is_active=True,must_change_password=False);db.add(user);db.flush()
  teacher=Teacher(name='Shared Teacher',email=name,phone='9999999999',subject_id=subject.id,user_id=user.id,is_active=True);db.add(teacher);db.flush()
  cls=db.query(AcademicClass).filter_by(name='12').one();sec=db.query(AcademicSection).filter_by(class_id=cls.id,name='A').one();db.add(TeacherAssignment(teacher_id=teacher.id,class_id=cls.id,section_id=sec.id));db.commit();tid=teacher.id
 with TestClient(app) as admin:
  logged=admin.post('/api/auth/login',json={'username':'admin','password':'admin'}).json();admin.headers['Authorization']='Bearer '+logged['token']
  boot=admin.get('/api/academic-studio?action=bootstrap');assert boot.status_code==200
  csrf=boot.json()['csrf'];assert any(x['username']==name for x in boot.json()['catalog']['teachers'])
  state=admin.get('/api/academic-studio?action=state').json();s=state['state'];s['rows']=[{'id':'shared-topic','section':'12-A','subject':name,'chapter':'Chapter','topic':'Topic','subtopic':'Subtopic','status':'Pending'}];s['entries']=[];s['master']['allocations']={'12-A':[{'subject':name,'teacherIds':[tid]}]}
  assert admin.post('/api/academic-studio?action=save-state',json={'revision':state['revision'],'state':s},headers={'Origin':'https://academic.jeeneetprep.in'}).status_code==403
  saved=admin.post('/api/academic-studio?action=save-state',json={'revision':state['revision'],'state':s},headers={'Origin':'https://academic.jeeneetprep.in','X-CSRF-Token':csrf});assert saved.status_code==200,saved.text
  assert admin.post('/api/academic-studio?action=save-state',json={'revision':state['revision'],'state':s},headers={'Origin':'https://academic.jeeneetprep.in','X-CSRF-Token':csrf}).status_code==409
 with TestClient(app) as teacher:
  logged=teacher.post('/api/auth/login',json={'username':name,'password':'fixture-teacher-password'}).json();teacher.headers['Authorization']='Bearer '+logged['token']
  bootstrap=teacher.get('/api/academic-studio?action=bootstrap');assert bootstrap.status_code==200,bootstrap.text
  csrf=bootstrap.json()['csrf'];headers={'Origin':'https://academic.jeeneetprep.in','X-CSRF-Token':csrf}
  state=teacher.get('/api/academic-studio?action=state');assert state.status_code==200;assert len(state.json()['state']['rows'])==1
  progress={'row_id':'shared-topic','submission_id':str(uuid.uuid4()),'date':datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat(),'period':1,'durationHours':1,'status':'Running','remarks':'Fixture'}
  saved=teacher.post('/api/academic-studio?action=submit-progress',json=progress,headers=headers);assert saved.status_code==200,saved.text
  assert teacher.post('/api/academic-studio?action=submit-progress',json=progress,headers=headers).json()['duplicate']
  assert teacher.post('/api/academic-studio?action=save-state',json={},headers=headers).status_code==403
  assert teacher.get('/api/academic-studio/collector?action=bootstrap').status_code==200


def test_legacy_php_empty_maps_are_normalized():
 from app.routers.academic_studio import canonical_state
 with SessionLocal() as db:
  result=canonical_state(db,{'rows':[],'entries':[],'teachers':[],'master':{'allocations':[]},'sectionBoards':[],'sectionCampuses':[],'sharedSections':[],'sharedSubjects':[]})
  for key in ('sectionBoards','sectionCampuses','sharedSections','sharedSubjects'):assert isinstance(result[key],dict)
  assert isinstance(result['master']['allocations'],dict)
  assert result['campusTimings']['GOV']['start']=='08:00'
