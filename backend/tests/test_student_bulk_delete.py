from uuid import uuid4
from app.database import SessionLocal
from app.models import AppUser,Student,UserSession
from app.academic_models import StudentAccount
from app.main import app
from conftest import TestClient

def test_bulk_delete_preserves_required_logins_and_profiles():
 client=TestClient(app);prefix=uuid4().hex
 with SessionLocal() as db:
  student=Student(roll_no=prefix[:20],name='Retained student');db.add(student);db.flush()
  users=[AppUser(username=prefix+str(i),password_hash='private test hash',role='student',is_active=True) for i in range(2)]
  db.add_all(users);db.flush();ids=[u.id for u in users];student_id=student.id
  db.add(StudentAccount(user_id=ids[0],student_id=student_id));db.add(UserSession(token=prefix,user_id=ids[0]));db.commit()
 result=client.post('/api/users/bulk-delete-students',json={'user_ids':[ids[0]]})
 assert result.status_code==409,result.text
 with SessionLocal() as db:
  assert all(db.get(AppUser,identity) is not None for identity in ids)
  assert db.get(Student,student_id) is not None
  assert db.get(UserSession,prefix) is not None
  assert db.get(StudentAccount,ids[0]) is not None
  db.delete(db.get(UserSession,prefix));db.delete(db.get(StudentAccount,ids[0]));db.flush()
  for identity in ids:db.delete(db.get(AppUser,identity))
  db.delete(db.get(Student,student_id));db.commit()

def test_bulk_delete_rejects_mixed_roles_duplicates_and_stale_ids():
 client=TestClient(app)
 with SessionLocal() as db:
  owner=db.query(AppUser).filter_by(username='admin').one();owner_id=owner.id
  user=AppUser(username='bulk-'+uuid4().hex,password_hash='test only',role='student',is_active=True);db.add(user);db.commit();identity=user.id
 for ids in [[identity,owner_id],[identity,identity],[identity,2**62]]:
  result=client.post('/api/users/bulk-delete-students',json={'user_ids':ids})
  assert result.status_code in (400,409),result.text
  with SessionLocal() as db:assert db.get(AppUser,identity) is not None
 with SessionLocal() as db:db.delete(db.get(AppUser,identity));db.commit()
