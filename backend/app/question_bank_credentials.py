"""Private, per-install credentials for Question Bank PDF and image imports."""
import json
import os
from pathlib import Path
import tempfile

from fastapi import HTTPException

from .database import STORAGE_ROOT

PROVIDER_FIELDS = {
    "mathpix": ("MATHPIX_APP_ID", "MATHPIX_APP_KEY"),
    "chatgpt": ("OPENAI_API_KEY",),
    "claude": ("ANTHROPIC_API_KEY",),
    "cursor": ("CURSOR_API_KEY", "CURSOR_REPOSITORY", "CURSOR_REPOSITORY_REF"),
    "third_party": (
        "QUESTION_BANK_THIRD_PARTY_BASE_URL",
        "QUESTION_BANK_THIRD_PARTY_API_KEY",
        "QUESTION_BANK_THIRD_PARTY_MODEL",
        "QUESTION_BANK_THIRD_PARTY_API",
    ),
}


def provider_path(provider: str) -> Path:
    return STORAGE_ROOT / "private" / f"question-bank-{provider}.json"


def provider_credentials(provider: str) -> tuple[str, ...]:
    fields = PROVIDER_FIELDS[provider]
    try:
        raw = provider_path(provider).read_text(encoding="utf-8")
    except FileNotFoundError:
        return tuple(os.environ.get(field, "").strip() for field in fields)
    except OSError:
        raise HTTPException(503, "Saved PDF import credentials could not be read.") from None
    try:
        if os.name == "nt":
            from .academic_sync import decrypt_token

            raw = decrypt_token(raw)
        saved = json.loads(raw)
        if provider == "cursor" and isinstance(saved, list) and len(saved) == 1:
            saved.extend(["", ""])
        if not isinstance(saved, list) or len(saved) != len(fields) or not all(isinstance(value, str) for value in saved):
            raise ValueError("Invalid credentials file")
        if not (bool(saved[0]) if provider == "cursor" else all(saved)):
            raise ValueError("Invalid credentials file")
        return tuple(saved)
    except (OSError, ValueError):
        raise HTTPException(503, "Saved PDF import credentials could not be read. Re-enter them in General settings.") from None


def credential_status() -> dict[str, bool]:
    status = {}
    for provider in PROVIDER_FIELDS:
        try:
            credentials = provider_credentials(provider)
            status[provider] = bool(credentials[0]) if provider == "cursor" else all(credentials)
        except HTTPException:
            status[provider] = False
    return status


def save_provider_credentials(provider: str, values: list[str]) -> None:
    path = provider_path(provider)
    try:
        raw = json.dumps(values)
        if os.name == "nt":
            from .academic_sync import encrypt_token

            raw = encrypt_token(raw)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            try:
                file.write(raw)
                file.flush()
                os.fsync(file.fileno())
            except OSError:
                file.close()
                temporary.unlink(missing_ok=True)
                raise
        try:
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    except (OSError, ValueError):
        raise HTTPException(503, "Could not save PDF import credentials.") from None
