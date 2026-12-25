import json
import os
import stat
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import notification_delivery as delivery
from app.routers import notifications as routes
from app.security import get_current_user


ORIGIN = 'https://academic.example.test'
SECRET = 'test-provider-credential'
EMAIL_ACCOUNT = {
    'channel': 'email', 'revision': 0, 'host': 'smtp.hostinger.com', 'port': 587,
    'username': 'school@example.test', 'sender': 'school@example.test', 'secret': SECRET,
}
NOTICE = {'channel': 'email', 'recipient': 'guardian@example.test', 'subject': 'Schedule', 'body': 'School opens Monday.'}


@pytest.fixture
def notifications(tmp_path, monkeypatch):
    app = FastAPI()
    app.include_router(routes.router)
    monkeypatch.setattr(routes, 'STORAGE_ROOT', tmp_path)
    monkeypatch.setattr(routes, 'hosted', lambda: True)
    monkeypatch.setattr(routes, 'settings', lambda: {'origins': [ORIGIN]})
    monkeypatch.delenv('OMR_NOTIFICATION_SMTP_HOSTS', raising=False)
    monkeypatch.setattr(routes, 'PREVIEWS', {})
    monkeypatch.setattr(routes, 'SEND_TIMES', routes.deque())

    def current_user():
        if current_user.value is None:
            raise HTTPException(401, 'No login')
        return current_user.value

    current_user.value = SimpleNamespace(id=1, role='admin')
    app.dependency_overrides[get_current_user] = current_user
    sent = []
    monkeypatch.setattr(delivery, 'deliver', lambda account, message: sent.append((account, message)))
    with TestClient(app, base_url=ORIGIN, headers={'Origin': ORIGIN}) as client:
        yield client, current_user, sent, tmp_path


def test_admin_only_and_origin_checks(notifications):
    client, user, _sent, root = notifications
    read = '/api/notifications/settings'
    for role in ('user', 'teacher', 'student'):
        user.value.role = role
        assert client.get(read).status_code == 403
        assert client.put(read, json=EMAIL_ACCOUNT).status_code == 403
        assert client.post('/api/notifications/send', json={'preview_id': 'A' * 32}).status_code == 403
    user.value.role = 'admin'
    assert client.put(read, headers={'Origin': 'https://other.example.test'}, json=EMAIL_ACCOUNT).status_code == 403
    user.value = None
    assert client.get(read).status_code == 401
    assert not (root / 'private').exists()


def test_private_config_reuses_credentials_only_for_same_account(notifications):
    client, _user, _sent, root = notifications
    path = '/api/notifications/settings'
    response = client.put(path, json=EMAIL_ACCOUNT)
    assert response.status_code == 200, response.text
    assert SECRET not in response.text
    assert response.headers['cache-control'] == 'private, no-store'
    assert SECRET not in client.get(path).text
    credential_file = delivery.config_path(root)
    if os.name != 'nt':
        assert stat.S_IMODE(credential_file.stat().st_mode) == 0o600
    assert json.loads(credential_file.read_text())['channels']['email']['secret'] == SECRET
    update = {key: value for key, value in EMAIL_ACCOUNT.items() if key != 'secret'}
    update.update(revision=1, port=465)
    assert client.put(path, json=update).status_code == 200
    assert client.put(path, json=update).status_code == 409
    assert client.put(path, json={**update, 'revision': 2, 'host': 'smtp.gmail.com'}).status_code == 422
    rejected = client.put(path, json={**EMAIL_ACCOUNT, 'revision': 2, 'host': '127.0.0.1'})
    assert rejected.status_code == 422
    assert SECRET not in rejected.text
    invalid = client.put(path, json={**EMAIL_ACCOUNT, 'revision': 2, 'secret': SECRET + ' invalid'})
    assert invalid.status_code == 422
    assert SECRET not in invalid.text
    assert client.delete(path + '/email?revision=2').json()['channels']['email'] is None


def test_send_requires_owner_and_consumes_review_once(notifications):
    client, user, sent, _root = notifications
    assert client.put('/api/notifications/settings', json=EMAIL_ACCOUNT).status_code == 200
    preview = client.post('/api/notifications/preview', json=NOTICE)
    assert preview.status_code == 200, preview.text
    assert not sent
    payload = {'preview_id': preview.json()['preview_id']}
    user.value.id = 2
    assert client.post('/api/notifications/send', json=payload).status_code == 409
    user.value.id = 1
    assert client.post('/api/notifications/send', json=payload).json() == {'accepted': True}
    assert client.post('/api/notifications/send', json=payload).status_code == 409
    assert len(sent) == 1
    assert sent[0][1].recipient == NOTICE['recipient']


def test_review_stales_on_provider_change_and_sends_are_limited(notifications, monkeypatch):
    client, _user, sent, _root = notifications
    monkeypatch.setattr(routes, 'SEND_LIMIT', 1)
    assert client.put('/api/notifications/settings', json=EMAIL_ACCOUNT).status_code == 200

    def prepare():
        return {'preview_id': client.post('/api/notifications/preview', json=NOTICE).json()['preview_id']}

    stale = prepare()
    assert client.put('/api/notifications/settings', json={**EMAIL_ACCOUNT, 'revision': 1, 'port': 465}).status_code == 200
    assert client.post('/api/notifications/send', json=stale).status_code == 409
    assert client.post('/api/notifications/send', json=prepare()).status_code == 200
    assert client.post('/api/notifications/send', json=prepare()).status_code == 429
    assert len(sent) == 1


def test_mobile_providers_receive_only_reviewed_payload():
    requests = []
    transport = httpx.MockTransport(lambda req: requests.append(req) or httpx.Response(201))
    recipient = '+12025550101'
    with httpx.Client(transport=transport) as client:
        delivery.send_whatsapp(client, {'phone_number_id': '1234567', 'secret': SECRET}, routes.Message(
            channel='whatsapp', recipient=recipient, template='schedule_update', language='en', parameters=['Monday'],
        ))
        delivery.send_sms(client, {'account_sid': 'AC' + 'a' * 32, 'sender': '+12025550102', 'secret': SECRET}, routes.Message(
            channel='sms', recipient=recipient, body='School opens Monday.',
        ))
    whatsapp, sms = requests
    assert whatsapp.url.host == 'graph.facebook.com'
    assert whatsapp.headers['authorization'] == 'Bearer ' + SECRET
    assert json.loads(whatsapp.content)['template']['components'][0]['parameters'] == [{'type': 'text', 'text': 'Monday'}]
    assert sms.url.host == 'api.twilio.com'
    assert sms.headers['authorization'].startswith('Basic ')
    assert b'To=%2B12025550101' in sms.content


def test_smtp_starts_tls_before_authenticating(monkeypatch):
    events = []

    class SMTP:
        def __init__(self, *args, **kwargs):
            events.append('connect')

        def starttls(self, *, context):
            assert context.check_hostname
            events.append('tls')

        def login(self, username, secret):
            assert secret == SECRET
            events.append('login')

        def send_message(self, mail):
            assert mail['To'] == NOTICE['recipient']
            assert mail['Subject'] == NOTICE['subject']
            events.append('send')

        def close(self):
            events.append('close')

    monkeypatch.setattr(delivery.smtplib, 'SMTP', SMTP)
    monkeypatch.delenv('OMR_NOTIFICATION_SMTP_HOSTS', raising=False)
    delivery.send_email(EMAIL_ACCOUNT, routes.Message(**NOTICE))
    assert events == ['connect', 'tls', 'login', 'send', 'close']
