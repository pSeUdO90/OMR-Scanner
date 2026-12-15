"""Versioned, offline device approval protocol. Only public keys are deployed."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlencode

CONFIG_NAME = "OMR Activation.json"
APPROVAL_NAME = "device.omrapproval"
PRODUCT = "gyanavikash-omr-windows"
MAX_FILE_BYTES = 16_384
MAX_MACS = 16
_DOMAIN = b"GyanaVikash OMR device approval v1\x00"
_SUBJECT = "OMR device approval request"
_EMAIL = re.compile(
    r"[A-Za-z0-9_+-]+(?:\.[A-Za-z0-9_+-]+)*@"
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
)


class ApprovalError(ValueError):
    pass


def normalize_mac(value: str) -> str:
    value = value.replace(":", "").replace("-", "").strip().upper()
    if not re.fullmatch(r"[0-9A-F]{12}", value) or int(value, 16) == 0 or int(value[:2], 16) & 1:
        raise ValueError("Invalid unicast MAC address")
    return ":".join(value[i:i + 2] for i in range(0, 12, 2))


def _unique_pairs(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("Duplicate JSON field")
        obj[key] = value
    return obj


def _document(raw: bytes, fields: set[str], error: str) -> dict:
    try:
        if len(raw) > MAX_FILE_BYTES:
            raise ValueError("JSON too large")
        obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_pairs)
        if not isinstance(obj, dict) or set(obj) != fields:
            raise ValueError("Unexpected JSON fields")
    except (ValueError, RecursionError):
        raise ApprovalError(error) from None
    return obj


def read_document(path: Path) -> bytes:
    with path.open("rb") as stream:
        return stream.read(MAX_FILE_BYTES + 1)


def _json(obj: dict) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _base64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _decode(value: object, size: int) -> bytes:
    if not isinstance(value, str) or len(value) != 4 * ((size + 2) // 3):
        raise ValueError("Invalid base64 length")
    raw = base64.b64decode(value, validate=True)
    if len(raw) != size or _base64(raw) != value:
        raise ValueError("Invalid base64 value")
    return raw


@dataclass(frozen=True)
class ActivationConfig:
    owner_email: str
    public_key: bytes

    @property
    def deployment(self) -> str:
        return hashlib.sha256(self.public_key).hexdigest()


def config_bytes(owner_email: str, public_key: bytes) -> bytes:
    raw = _json({"version": 1, "owner_email": owner_email, "public_key": _base64(public_key)})
    parse_config(raw)
    return raw + b"\n"


def parse_config(raw: bytes) -> ActivationConfig:
    error = f"{CONFIG_NAME} is invalid. Ask the software owner to repair the activation configuration."
    obj = _document(raw, {"version", "owner_email", "public_key"}, error)
    email = obj["owner_email"]
    if (type(obj["version"]) is not int or obj["version"] != 1
            or not isinstance(email, str) or len(email) > 254 or not _EMAIL.fullmatch(email)):
        raise ApprovalError(error)
    try:
        key = _decode(obj["public_key"], 32)
    except ValueError:
        raise ApprovalError(error) from None
    return ActivationConfig(email, key)


def load_config(program_root: Path) -> ActivationConfig | None:
    path = program_root / CONFIG_NAME
    try:
        info = path.lstat()  # A dangling link or unreadable configured file must not enable legacy mode.
    except FileNotFoundError:
        return None
    except OSError:
        raise ApprovalError(f"{CONFIG_NAME} is unreadable. Ask the software owner to repair it.") from None
    if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ApprovalError(f"{CONFIG_NAME} must be a regular file in the installed OMR program folder.")
    try:
        return parse_config(read_document(path))
    except OSError:
        raise ApprovalError(f"{CONFIG_NAME} is unreadable. Ask the software owner to repair it.") from None


def local_app_data() -> Path:
    value = os.environ.get("LOCALAPPDATA")
    if not value or not (path := Path(value)).is_absolute():
        raise ApprovalError("Windows LocalAppData is unavailable. Sign in to your Windows account and retry.")
    return path / "GyanaVikash" / "OMR"


def approval_path(config: ActivationConfig) -> Path:
    return local_app_data() / "activation" / config.deployment / APPROVAL_NAME


@dataclass(frozen=True)
class DeviceRequest:
    deployment: str
    device_id: str
    macs: tuple[str, ...]

    def payload(self) -> dict:
        return {"version": 1, "product": PRODUCT, "deployment": self.deployment,
                "device_id": self.device_id, "macs": list(self.macs)}


_REQUEST_FIELDS = {"version", "product", "deployment", "device_id", "macs"}


def _parse_payload(obj: object) -> DeviceRequest:
    error = "This is not a valid OMR device request."
    if not isinstance(obj, dict) or set(obj) != _REQUEST_FIELDS or type(obj["version"]) is not int:
        raise ApprovalError(error)
    if obj["version"] != 1 or obj["product"] != PRODUCT:
        raise ApprovalError(error)
    for key in ("deployment", "device_id"):
        if not isinstance(obj[key], str) or not re.fullmatch(r"[0-9a-f]{64}", obj[key]):
            raise ApprovalError(error)
    macs = obj["macs"]
    if not isinstance(macs, list) or not 1 <= len(macs) <= MAX_MACS or not all(isinstance(mac, str) for mac in macs):
        raise ApprovalError(error)
    try:
        canonical = sorted({normalize_mac(mac) for mac in macs})
    except ValueError:
        raise ApprovalError(error) from None
    if macs != canonical:
        raise ApprovalError(error)
    return DeviceRequest(obj["deployment"], obj["device_id"], tuple(macs))


def parse_request(raw: bytes) -> DeviceRequest:
    return _parse_payload(_document(raw, _REQUEST_FIELDS, "This is not a valid OMR device request."))


def make_request(config: ActivationConfig, device_id: str, macs: frozenset[str]) -> DeviceRequest:
    # Keep the draft small even on systems with many physical interfaces.
    return _parse_payload(DeviceRequest(config.deployment, device_id, tuple(sorted(macs)[:MAX_MACS])).payload())


def request_body(request: DeviceRequest) -> str:
    return (
        "Please approve this Windows device for OMR and reply with the signed .omrapproval file.\r\n\r\n"
        + _json(request.payload()).decode("ascii") + "\r\n"
    )


def request_mailto(config: ActivationConfig, request: DeviceRequest) -> str:
    return "mailto:" + quote(config.owner_email, safe="@") + "?" + urlencode(
        {"subject": _SUBJECT, "body": request_body(request)}, quote_via=quote
    )


def sign_request(private_key, request: DeviceRequest) -> bytes:
    if hashlib.sha256(private_key.public_key().public_bytes_raw()).hexdigest() != request.deployment:
        raise ApprovalError("This device request belongs to a different owner key.")
    payload = request.payload()
    _parse_payload(payload)
    signature = private_key.sign(_DOMAIN + _json(payload))
    return _json({"approval": payload, "signature": _base64(signature)}) + b"\n"


def verify_approval(config: ActivationConfig, raw: bytes, device_id: str, macs: frozenset[str]) -> None:
    document = _document(raw, {"approval", "signature"}, "This is not a valid OMR approval file.")
    try:
        payload = _parse_payload(document["approval"])
        signature = _decode(document["signature"], 64)
    except ValueError:
        raise ApprovalError("This is not a valid OMR approval file.") from None
    if payload.deployment != config.deployment:
        raise ApprovalError("This approval is for a different OMR deployment.")
    try:
        from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except (ImportError, OSError):
        raise ApprovalError("Signature verification is unavailable. Ask the software owner for the complete OMR runtime.") from None
    try:
        Ed25519PublicKey.from_public_bytes(config.public_key).verify(signature, _DOMAIN + _json(payload.payload()))
    except (InvalidSignature, ValueError):
        raise ApprovalError("The OMR approval signature is invalid. Ask the software owner for a new file.") from None
    except UnsupportedAlgorithm:
        raise ApprovalError("This OMR runtime does not support device approval signatures.") from None
    if payload.device_id != device_id or not macs.intersection(payload.macs):
        raise ApprovalError("This approval belongs to a different Windows device or its approved network adapters are unavailable.")


def save_approval(config: ActivationConfig, raw: bytes) -> None:
    """Replace the per-user approval atomically, after the caller verifies it."""
    path = approval_path(config)
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError:
        raise ApprovalError("OMR could not save the approval in Windows LocalAppData.") from None
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
