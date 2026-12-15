import importlib.util,sqlite3
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.hosting_config import settings

@pytest.mark.parametrize('hosts,origins',[(None,None),('*','https://omr.example.com'),('omr.example.com','http://omr.example.com'),('omr.example.com','https://omr.example.com/path')])
def test_hosted_configuration_fails_closed(monkeypatch,hosts,origins):
    monkeypatch.setenv('OMR_HOSTING','true')
    for key,value in [('OMR_ALLOWED_HOSTS',hosts),('OMR_ALLOWED_ORIGINS',origins)]:
        if value is None:monkeypatch.delenv(key,raising=False)
        else:monkeypatch.setenv(key,value)
    with pytest.raises(RuntimeError):settings()

def test_explicit_hosted_domain_and_desktop_defaults(monkeypatch):
    monkeypatch.setenv('OMR_HOSTING','true');monkeypatch.setenv('OMR_ALLOWED_HOSTS','omr.example.com,localhost');monkeypatch.setenv('OMR_ALLOWED_ORIGINS','https://omr.example.com')
    assert settings()['hosts']==['omr.example.com','localhost']
    monkeypatch.delenv('OMR_HOSTING');assert settings()['origins']==['*']

def test_hosted_login_throttling_and_ready(monkeypatch):
    monkeypatch.setenv('OMR_HOSTING','true')
    from app.main import _login_attempts
    _login_attempts.clear()
    client=TestClient(app)
    for _ in range(10):assert client.post('/api/auth/login',json={'username':'not-a-user','password':'wrong'}).status_code==401
    response=client.post('/api/auth/login',json={'username':'not-a-user','password':'wrong'})
    assert response.status_code==429 and response.headers['Retry-After']=='60'
    assert client.get('/api/ready').json()['ok']
    assert client.get('/api/health').headers['Referrer-Policy']=='no-referrer'
    _login_attempts.clear()

def test_data_export_preserves_source_and_copies_external_assets(tmp_path):
    path=Path(__file__).resolve().parents[2]/'hosting/export_data.py'
    spec=importlib.util.spec_from_file_location('export_hosting_data',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    source=tmp_path/'original';(source/'database').mkdir(parents=True);(source/'uploads').mkdir()
    logo=tmp_path/'logo.png';logo.write_bytes(b'logo')
    database=source/'database/omr.db'
    with sqlite3.connect(database) as db:
        db.executescript('create table app_settings (logo_path text,processed_images_dir text);create table user_sessions (token text);create table students (name text);')
        db.execute('insert into app_settings values (?,?)',(str(logo),str(source/'uploads')));db.execute("insert into user_sessions values ('private-token')");db.execute("insert into students values ('Preserved student')")
    before=database.read_bytes()
    destination=module.export_data(source,tmp_path/'exported')
    assert database.read_bytes()==before
    with sqlite3.connect(destination/'database/omr.db') as db:
        assert db.execute('select count(*) from user_sessions').fetchone()[0]==0
        assert db.execute('select name from students').fetchone()[0]=='Preserved student'
        assert Path(db.execute('select logo_path from app_settings').fetchone()[0]).read_bytes()==b'logo'
    with pytest.raises(ValueError):module.export_data(source,destination)


def test_hosted_linux_identity_is_explicit_and_not_a_license_bypass(monkeypatch,tmp_path):
    import os
    from types import SimpleNamespace
    from app import machine_license
    interface=tmp_path/'eth0';interface.mkdir();(interface/'address').write_text('02:47:56:00:00:15')
    real_path=machine_license.Path
    monkeypatch.setattr(machine_license,'Path',lambda value:tmp_path if value=='/sys/class/net' else real_path(value))
    monkeypatch.setattr(machine_license,'os',SimpleNamespace(name='posix',environ=os.environ))
    monkeypatch.setattr(machine_license,'_hardware_cache',(0.0,frozenset()))
    monkeypatch.setenv('OMR_HOSTING','true')
    assert machine_license.physical_macs(force=True)==frozenset([machine_license.normalize('02:47:56:00:00:15')])
    monkeypatch.delenv('OMR_HOSTING')
    with pytest.raises(machine_license.LicenseError):machine_license.physical_macs(force=True)
