"""Private notification accounts and one-recipient deliveries."""

import json
import os
import smtplib
import ssl
import tempfile
from email.message import EmailMessage
from pathlib import Path

import httpx


CHANNELS = ('email', 'whatsapp', 'sms')
DEFAULT_SMTP_HOSTS = (
    'smtp.hostinger.com', 'smtp.gmail.com', 'smtp.office365.com',
    'smtp-mail.outlook.com', 'smtp.zoho.com', 'smtp.zoho.in', 'smtp.mail.yahoo.com',
)
DELIVERY_TIMEOUT = 12


class DeliveryError(Exception):
    """The provider did not confirm submission."""


def smtp_hosts():
    permitted = os.environ.get('OMR_NOTIFICATION_SMTP_HOSTS')
    if permitted is None:
        return DEFAULT_SMTP_HOSTS
    return tuple(dict.fromkeys(host.strip().lower() for host in permitted.split(',') if host.strip()))


def config_path(root: Path) -> Path:
    path = root / 'private' / 'notifications' / 'providers.json'
    if path.resolve() != path.absolute():
        raise OSError('Notification configuration must use private local storage.')
    return path


def load_config(root: Path):
    try:
        with config_path(root).open(encoding='utf-8') as stream:
            return json.load(stream)
    except FileNotFoundError:
        return {'revision': 0, 'channels': {}}


def save_config(root: Path, document):
    path = config_path(root)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix='.providers-', dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump(document, stream, separators=(',', ':'))
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def public_config(document):
    channels = document['channels']
    return {
        'revision': document['revision'],
        'smtp_hosts': smtp_hosts(),
        'channels': {
            channel: {key: value for key, value in channels[channel].items() if key != 'secret'}
            if channel in channels else None for channel in CHANNELS
        },
    }


def send_email(config, message):
    host, port = config['host'], config['port']
    if host not in smtp_hosts() or port not in (465, 587):
        raise DeliveryError('The configured email server is no longer permitted.')
    mail = EmailMessage()
    mail['From'] = config['sender']
    mail['To'] = message.recipient
    mail['Subject'] = message.subject
    mail.set_content(message.body)
    tls = ssl.create_default_context()
    connection = (smtplib.SMTP_SSL(host, port, context=tls, timeout=DELIVERY_TIMEOUT)
                  if port == 465 else smtplib.SMTP(host, port, timeout=DELIVERY_TIMEOUT))
    try:
        if port == 587:
            connection.starttls(context=tls)
        connection.login(config['username'], config['secret'])
        connection.send_message(mail)
    finally:
        connection.close()


def send_whatsapp(client, config, message):
    payload = {
        'messaging_product': 'whatsapp',
        'recipient_type': 'individual',
        'to': message.recipient[1:],
    }
    if message.template:
        template = {'name': message.template, 'language': {'code': message.language}}
        if message.parameters:
            template['components'] = [{'type': 'body', 'parameters': [
                {'type': 'text', 'text': value} for value in message.parameters
            ]}]
        payload.update(type='template', template=template)
    else:
        payload.update(type='text', text={'body': message.body, 'preview_url': False})
    response = client.post(
        f"https://graph.facebook.com/v23.0/{config['phone_number_id']}/messages",
        headers={'Authorization': 'Bearer ' + config['secret']}, json=payload,
    )
    response.raise_for_status()


def send_sms(client, config, message):
    account = config['account_sid']
    response = client.post(
        f'https://api.twilio.com/2010-04-01/Accounts/{account}/Messages.json',
        auth=(account, config['secret']),
        data={'From': config['sender'], 'To': message.recipient, 'Body': message.body},
    )
    response.raise_for_status()


def deliver(config, message):
    try:
        if message.channel == 'email':
            send_email(config, message)
            return
        with httpx.Client(timeout=DELIVERY_TIMEOUT, follow_redirects=False, trust_env=False) as client:
            send = send_sms if message.channel == 'sms' else send_whatsapp
            send(client, config, message)
    except (httpx.HTTPError, smtplib.SMTPException, OSError, ValueError):
        # Server replies may include addresses, credentials, or message text.
        raise DeliveryError(
            'The provider did not confirm the send. Check its message history before trying again.'
        ) from None
