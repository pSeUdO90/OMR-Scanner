"""Set up delivery accounts and send explicitly reviewed notifications."""

import secrets
import time
from collections import deque
from threading import RLock
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator

from .. import notification_delivery as delivery
from ..database import STORAGE_ROOT
from ..hosting_config import hosted, settings
from ..models import AppUser
from ..security import require_admin


class PrivatePayloadRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def handle(request):
            try:
                response = await handler(request)
            except RequestValidationError:
                # FastAPI's default response can echo invalid secrets and message bodies.
                raise HTTPException(422, 'Check the notification settings or message fields.') from None
            response.headers['Cache-Control'] = 'private, no-store'
            return response
        return handle


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


EmailAddress = Annotated[str, StringConstraints(
    max_length=254,
    pattern=r"^[A-Za-z0-9.!#$%&'*+/=?^_{|}~-]+@[A-Za-z0-9-]+(?:[.][A-Za-z0-9-]+)+$",
)]
PhoneNumber = Annotated[str, StringConstraints(pattern=r'^[+][1-9][0-9]{6,14}$')]
Secret = Annotated[str, StringConstraints(min_length=1, max_length=4096, pattern=r'^[!-~]+$')]
PreviewId = Annotated[str, StringConstraints(pattern=r'^[a-zA-Z0-9_-]{32}$')]
TemplateValue = Annotated[str, StringConstraints(min_length=1, max_length=256, strip_whitespace=True)]
Channel = Literal['email', 'whatsapp', 'sms']
EMAIL_ADDRESS = TypeAdapter(EmailAddress)
PHONE_NUMBER = TypeAdapter(PhoneNumber)


class AccountUpdate(Input):
    revision: int = Field(ge=0)
    secret: Secret | None = None


class EmailAccount(AccountUpdate):
    channel: Literal['email']
    host: str = Field(min_length=1, max_length=253)
    port: Literal[465, 587]
    sender: EmailAddress
    username: str = Field(min_length=1, max_length=254, pattern=r'^[!-~]+$')


class WhatsAppAccount(AccountUpdate):
    channel: Literal['whatsapp']
    phone_number_id: str = Field(pattern=r'^[0-9]{5,32}$')


class SmsAccount(AccountUpdate):
    channel: Literal['sms']
    account_sid: str = Field(pattern=r'^AC[0-9a-fA-F]{32}$')
    sender: PhoneNumber


class Message(Input):
    channel: Channel
    recipient: str = Field(min_length=1, max_length=254)
    subject: str = Field(default='', max_length=160, pattern=r'^[^\r\n]*$')
    body: str = Field(default='', max_length=4000)
    template: str = Field(default='', pattern=r'^[a-z0-9_]{0,128}$')
    language: str = Field(default='', pattern=r'^(?:[a-z]{2,3}(?:_[A-Z]{2})?)?$')
    parameters: list[TemplateValue] = Field(default_factory=list, max_length=10)

    @model_validator(mode='after')
    def check_channel(self):
        self.recipient = self.recipient.strip()
        self.subject = self.subject.strip()
        self.body = self.body.strip()
        address = EMAIL_ADDRESS if self.channel == 'email' else PHONE_NUMBER
        address.validate_python(self.recipient)
        if self.channel != 'whatsapp' and (self.template or self.language or self.parameters):
            raise ValueError('Templates are only for WhatsApp.')
        if self.channel == 'whatsapp' and self.template:
            if not self.language or self.subject or self.body:
                raise ValueError('Use an approved template with a language and no text body.')
        elif self.language or self.parameters or not self.body:
            raise ValueError('Enter a message.')
        if self.channel == 'email' and not self.subject:
            raise ValueError('Enter an email subject.')
        if self.channel != 'email' and self.subject:
            raise ValueError('Subjects are only for email.')
        if self.channel == 'sms' and len(self.body) > 1600:
            raise ValueError('The message is too long for SMS.')
        return self


class Send(Input):
    preview_id: PreviewId


def verify_origin(request: Request):
    if hosted():
        permitted = settings()['origins']
    else:
        permitted = (f'{request.url.scheme}://{request.url.netloc}',)
    if request.headers.get('origin') not in permitted:
        raise HTTPException(403, 'Open notification settings in OMR to make changes.')


router = APIRouter(prefix='/api/notifications', tags=['notifications'], route_class=PrivatePayloadRoute,
                   dependencies=[Depends(require_admin)])
LOCK = RLock()
PREVIEW_TTL = 5 * 60
MAX_PREVIEWS = 50
SEND_WINDOW = 60
SEND_LIMIT = 5
PREVIEWS = {}
SEND_TIMES = deque()


def load():
    try:
        return delivery.load_config(STORAGE_ROOT)
    except (OSError, ValueError):
        raise HTTPException(503, 'Notification settings could not be read from private storage.') from None


def save(document):
    try:
        delivery.save_config(STORAGE_ROOT, document)
    except OSError:
        raise HTTPException(503, 'Notification settings could not be saved to private storage.') from None


@router.get('/settings')
def notification_settings():
    with LOCK:
        return delivery.public_config(load())


@router.put('/settings', dependencies=[Depends(verify_origin)])
def save_settings(account: Annotated[EmailAccount | WhatsAppAccount | SmsAccount, Field(discriminator='channel')]):
    with LOCK:
        document = load()
        if account.revision != document['revision']:
            raise HTTPException(409, 'Notification settings changed elsewhere. Reload before saving.')
        old = document['channels'].get(account.channel, {})
        secret = account.secret
        new = account.model_dump(exclude={'channel', 'revision', 'secret'})
        if account.channel == 'email':
            new['host'] = new['host'].strip().lower()
            if new['host'] not in delivery.smtp_hosts():
                raise HTTPException(422, 'Choose an email server approved for this installation.')
        # Changing a provider's identity requires entering its own credentials.
        if not secret and any(new.get(key) != old.get(key) for key in (
            'host', 'username', 'account_sid', 'phone_number_id',
        )):
            raise HTTPException(422, 'Enter the credential for the new account.')
        secret = secret or old.get('secret')
        if not secret:
            raise HTTPException(422, 'Enter the provider credential.')
        document['channels'][account.channel] = {**new, 'secret': secret}
        document['revision'] += 1
        save(document)
        return delivery.public_config(document)


@router.delete('/settings/{channel}', dependencies=[Depends(verify_origin)])
def remove_settings(channel: Channel, revision: int):
    with LOCK:
        document = load()
        if revision != document['revision']:
            raise HTTPException(409, 'Notification settings changed elsewhere. Reload before saving.')
        document['channels'].pop(channel, None)
        document['revision'] += 1
        save(document)
        return delivery.public_config(document)


@router.post('/preview', dependencies=[Depends(verify_origin)])
def preview(message: Message, user: AppUser = Depends(require_admin)):
    with LOCK:
        document = load()
        if message.channel not in document['channels']:
            raise HTTPException(409, 'Configure this notification channel first.')
        now = time.monotonic()
        for key, (deadline, owner, _, _) in tuple(PREVIEWS.items()):
            if deadline <= now or owner == user.id:
                del PREVIEWS[key]
        if len(PREVIEWS) >= MAX_PREVIEWS:
            raise HTTPException(429, 'There are too many open previews. Wait and try again.')
        preview_id = secrets.token_urlsafe(24)
        PREVIEWS[preview_id] = now + PREVIEW_TTL, user.id, document['revision'], message
        return {'preview_id': preview_id, 'message': message.model_dump(), 'expires_in': PREVIEW_TTL}


@router.post('/send', dependencies=[Depends(verify_origin)])
def send(payload: Send, user: AppUser = Depends(require_admin)):
    with LOCK:
        now = time.monotonic()
        entry = PREVIEWS.get(payload.preview_id)
        if entry is None or entry[0] <= now or entry[1] != user.id:
            raise HTTPException(409, 'Review the notification again before sending.')
        _, _, revision, message = entry
        document = load()
        if revision != document['revision']:
            del PREVIEWS[payload.preview_id]
            raise HTTPException(409, 'Notification settings changed. Review the notification again.')
        while SEND_TIMES and now - SEND_TIMES[0] >= SEND_WINDOW:
            SEND_TIMES.popleft()
        if len(SEND_TIMES) >= SEND_LIMIT:
            raise HTTPException(429, 'Too many notifications in the past minute. Wait before sending again.')
        del PREVIEWS[payload.preview_id]
        SEND_TIMES.append(now)
        config = document['channels'][message.channel]
    try:
        delivery.deliver(config, message)
    except delivery.DeliveryError as error:
        raise HTTPException(502, str(error)) from None
    return {'accepted': True}
