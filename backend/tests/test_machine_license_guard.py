import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from app.main import app,check_machine_license
from app import machine_license

def test_unlicensed_requests_including_health_login_and_frontend_are_denied(monkeypatch):
    def denied(*args,**kwargs):raise machine_license.LicenseError('This computer is not authorised in MAC.md.')
    monkeypatch.setattr(machine_license,'require_licensed_machine',denied)
    with pytest.raises(machine_license.LicenseError):check_machine_license()
    client=TestClient(app)
    for path in ['/api/health','/api/auth/login','/api/exams','/']:
        response=client.get(path)
        assert response.status_code==403
        assert 'MAC.md' in response.json()['detail']

def test_licensed_health_still_requires_login_for_records():
    client=TestClient(app)
    assert client.get('/api/health').status_code==200
    assert client.get('/api/exams').status_code==401


@pytest.fixture
def mock_adapter(monkeypatch):
    monkeypatch.setattr(machine_license, 'os', SimpleNamespace(name='nt'))
    monkeypatch.setattr(machine_license, '_hardware_cache', (0.0, frozenset()))

    def set_addresses(permanent, current):
        response = SimpleNamespace(returncode=0, stdout=json.dumps({
            'PermanentAddress': permanent,
            'MacAddress': current,
        }))
        monkeypatch.setattr(machine_license.subprocess, 'run', lambda *args, **kwargs: response)

    return set_addresses


@pytest.mark.parametrize('permanent', [None, '', '   ', '00-00-00-00-00-00', 'FF-FF-FF-FF-FF-FF'])
def test_uses_current_mac_when_permanent_mac_is_unusable(mock_adapter, permanent):
    mock_adapter(permanent, '02-11-22-33-44-55')
    assert machine_license.physical_macs(force=True) == {'02:11:22:33:44:55'}


def test_prefers_valid_permanent_mac(mock_adapter):
    mock_adapter('02-11-22-33-44-66', '02-11-22-33-44-55')
    assert machine_license.physical_macs(force=True) == {'02:11:22:33:44:66'}


def test_rejects_adapter_with_no_valid_mac(mock_adapter):
    mock_adapter('00-00-00-00-00-00', 'invalid')
    with pytest.raises(machine_license.LicenseError, match='Cannot read'):
        machine_license.physical_macs(force=True)
