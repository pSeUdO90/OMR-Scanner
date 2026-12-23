import uuid
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app.models import AppUser, UserSession
from app.academic_models import AcademicDocument
from app.security import hash_password
from app.navigation_access import DOCUMENT

@pytest.fixture
def clients():
    ids=[]; result={}
    with TestClient(app) as client:
        with SessionLocal() as db:
            original=db.get(AcademicDocument,DOCUMENT)
            snapshot=(original.body,original.revision) if original else None
            for role in ('admin','user','teacher','student'):
                row=AppUser(username='nav-'+uuid.uuid4().hex,role=role,password_hash=hash_password('navigation-fixture-password'),is_active=True,must_change_password=False)
                db.add(row);db.flush();ids.append(row.id);result[role]=row.username
            db.commit()
        tokens={role:client.post('/api/auth/login',json={'username':name,'password':'navigation-fixture-password'}).json()['token'] for role,name in result.items()}
        yield client,{role:{'Authorization':'Bearer '+token} for role,token in tokens.items()}
        with SessionLocal() as db:
            row=db.get(AcademicDocument,DOCUMENT)
            if row:
                if snapshot:row.body,row.revision=snapshot
                else:db.delete(row)
            db.query(UserSession).filter(UserSession.user_id.in_(ids)).delete(synchronize_session=False)
            db.query(AppUser).filter(AppUser.id.in_(ids)).delete(synchronize_session=False)
            db.commit()

def test_visibility_is_persisted_without_changing_permissions(clients):
    client,h=clients
    current=client.get('/api/role-navigation',headers=h['admin']).json()
    current['hidden']['user']=['/analytics']
    before=client.get('/api/auth/me',headers=h['user']).json()['permissions']
    saved=client.put('/api/role-navigation',json=current,headers=h['admin'])
    assert saved.status_code==200,saved.text
    assert saved.json()['revision']==current['revision']+1
    me=client.get('/api/auth/me',headers=h['user']).json()
    assert me['hidden_menus']==['/analytics']
    assert me['permissions']==before
    assert client.put('/api/role-navigation',json=current,headers=h['admin']).status_code==409

@pytest.mark.parametrize('role',['user','teacher','student'])
def test_only_administrators_manage_role_visibility(clients,role):
    client,h=clients
    assert client.get('/api/role-navigation',headers=h[role]).status_code==403
    assert client.put('/api/role-navigation',json={'revision':0,'hidden':{}},headers=h[role]).status_code==403

@pytest.mark.parametrize('path',['/settings','/settings/user-roles','/users','/not-a-menu'])
def test_admin_recovery_and_unknown_paths_rejected(clients,path):
    client,h=clients
    current=client.get('/api/role-navigation',headers=h['admin']).json()
    current['hidden']['admin']=[path]
    assert client.put('/api/role-navigation',json=current,headers=h['admin']).status_code==400

def test_visibility_never_expands_student_or_teacher_scope(clients):
    client,h=clients
    for role in ('teacher','student'):
        assert client.get('/api/students',headers=h[role]).status_code==403
        me=client.get('/api/auth/me',headers=h[role]).json()
        assert 'students' not in me['permissions']
