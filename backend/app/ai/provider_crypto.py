from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken

from app.ai.config import ai_settings


class ProviderKeyError(Exception):
    pass


def _fernet() -> Fernet:
    raw = ai_settings().master_key.strip()
    if not raw:
        raise ProviderKeyError("AI_MASTER_KEY is required when database providers are configured")
    try:
        return Fernet(raw.encode("ascii"))
    except (ValueError, UnicodeError) as exc:
        raise ProviderKeyError("AI_MASTER_KEY is not a valid Fernet key") from exc


def encrypt_key(api_key: str) -> str:
    clean = api_key.strip()
    if not clean:
        raise ProviderKeyError("api key must not be empty")
    return _fernet().encrypt(clean.encode("utf-8")).decode("ascii")


def decrypt_key(encrypted: str) -> str:
    try:
        return _fernet().decrypt(encrypted.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeError) as exc:
        raise ProviderKeyError("stored provider key cannot be decrypted") from exc


def provider_key_hint(api_key: str) -> str:
    clean = api_key.strip()
    return f"…{clean[-4:]}" if len(clean) >= 4 else "…"
