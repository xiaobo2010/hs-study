from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import delete as sql_delete
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.config import ai_settings
from app.core.grants import effective_plan
from app.models.ai import AiApiKey, AiUsageLog
from app.models.user import User

TOKEN_PREFIX = "shj_"
TOKEN_BYTES = 32
MAX_KEYS_PER_USER = 10
_NAME_MAX = 64
_HINT_HEAD = 8
_HINT_TAIL = 4
TOUCH_INTERVAL_SECONDS = 60.0

_cache: dict[str, tuple[float, int]] = {}
_touched: dict[int, float] = {}


class ApiKeyError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass
class KeyIdentity:
    user_id: int
    api_key_id: int
    role: str
    plan: str = "free"


def hash_token(token: str) -> str:
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def key_hint(token: str) -> str:
    text = str(token or "")
    if len(text) <= _HINT_HEAD + _HINT_TAIL:
        return text
    return f"{text[:_HINT_HEAD]}{text[-_HINT_TAIL:]}"


def is_api_key(token: object) -> bool:
    return isinstance(token, str) and token.startswith(TOKEN_PREFIX)


def public_view(row: AiApiKey) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "key_hint": row.key_hint,
        "enabled": row.enabled,
        "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def invalidate() -> None:
    _cache.clear()
    _touched.clear()


def _clean_name(value: object) -> str:
    name = str(value or "").strip()
    if not name or len(name) > _NAME_MAX:
        raise ApiKeyError("AI_API_KEY_BAD_NAME", f"name length must be 1..{_NAME_MAX}")
    if any(ch < " " or ch == "\x7f" for ch in name):
        raise ApiKeyError("AI_API_KEY_BAD_NAME", "name must not contain control characters")
    return name


def _clean_expiry(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ApiKeyError("AI_API_KEY_BAD_EXPIRY", "expires_at must be an ISO 8601 string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ApiKeyError("AI_API_KEY_BAD_EXPIRY", "expires_at must be an ISO 8601 string") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    if parsed <= datetime.now(timezone.utc):
        raise ApiKeyError("AI_API_KEY_BAD_EXPIRY", "expires_at must be in the future")
    return parsed


def _invalid() -> ApiKeyError:
    return ApiKeyError("AI_API_KEY_INVALID", "invalid api key", 401)


def _is_expired(value: datetime | None) -> bool:
    if value is None:
        return False
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value <= datetime.now(timezone.utc)


async def create(db: AsyncSession, user_id: int, name: object, expires_at: object = None) -> dict:
    clean_name = _clean_name(name)
    clean_expiry = _clean_expiry(expires_at)
    count = await db.scalar(
        select(func.count()).select_from(AiApiKey).where(AiApiKey.user_id == user_id)
    )
    if (count or 0) >= MAX_KEYS_PER_USER:
        raise ApiKeyError("AI_API_KEY_LIMIT", f"at most {MAX_KEYS_PER_USER} api keys per user", 409)

    token = TOKEN_PREFIX + secrets.token_urlsafe(TOKEN_BYTES)
    row = AiApiKey(
        user_id=user_id,
        name=clean_name,
        token_hash=hash_token(token),
        key_hint=key_hint(token),
        enabled=True,
        expires_at=clean_expiry,
    )
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ApiKeyError("AI_API_KEY_DUPLICATE", "an api key with this name already exists", 409) from None
    await db.refresh(row)
    invalidate()
    view = public_view(row)
    view["token"] = token
    return view


async def list_for(db: AsyncSession, user_id: int) -> list[dict]:
    rows = await db.scalars(
        select(AiApiKey).where(AiApiKey.user_id == user_id).order_by(AiApiKey.id)
    )
    return [public_view(row) for row in rows]


async def _owned_row(db: AsyncSession, key_id: int, user_id: int, is_owner: bool) -> AiApiKey:
    row = await db.get(AiApiKey, key_id)
    if row is None:
        raise ApiKeyError("AI_API_KEY_NOT_FOUND", "api key not found", 404)
    if not is_owner and row.user_id != user_id:
        raise ApiKeyError("AI_FORBIDDEN", "admin or owner required", 403)
    return row


async def update_key(
    db: AsyncSession, key_id: int, user_id: int, is_owner: bool, fields: dict
) -> dict:
    row = await _owned_row(db, key_id, user_id, is_owner)
    if fields.get("name") is not None:
        row.name = _clean_name(fields["name"])
    if fields.get("enabled") is not None:
        row.enabled = bool(fields["enabled"])
    if "expires_at" in fields:
        row.expires_at = _clean_expiry(fields["expires_at"])
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ApiKeyError("AI_API_KEY_DUPLICATE", "an api key with this name already exists", 409) from None
    await db.refresh(row)
    invalidate()
    return public_view(row)


async def delete_key(db: AsyncSession, key_id: int, user_id: int, is_owner: bool) -> None:
    row = await _owned_row(db, key_id, user_id, is_owner)
    await db.execute(
        update(AiUsageLog).where(AiUsageLog.api_key_id == row.id).values(api_key_id=None)
    )
    await db.execute(sql_delete(AiApiKey).where(AiApiKey.id == row.id))
    await db.commit()
    invalidate()


async def authenticate(db: AsyncSession, token: object) -> KeyIdentity:
    if not is_api_key(token):
        raise _invalid()
    raw = str(token).strip()
    if len(raw) <= len(TOKEN_PREFIX):
        raise _invalid()

    digest = hash_token(raw)
    key_id = await _cached_key_id(db, digest)
    if key_id is None:
        raise _invalid()
    row = await db.get(AiApiKey, key_id)
    if row is None or not row.enabled or _is_expired(row.expires_at):
        raise _invalid()
    user = await db.get(User, row.user_id)
    if user is None:
        raise _invalid()

    key_id_value = row.id
    user_id_value = row.user_id
    role_value = user.role
    plan_value = await effective_plan(db, user.id, user.plan or "free")
    await _touch(db, row)
    return KeyIdentity(
        user_id=user_id_value, api_key_id=key_id_value, role=role_value, plan=plan_value
    )


async def _cached_key_id(db: AsyncSession, digest: str) -> int | None:
    now = time.monotonic()
    local = _cache.get(digest)
    if local is not None and local[0] > now:
        return local[1]
    key_id = await db.scalar(select(AiApiKey.id).where(AiApiKey.token_hash == digest))
    if key_id is not None:
        _cache[digest] = (now + ai_settings().key_cache_ttl_s, key_id)
    return key_id


async def _touch(db: AsyncSession, row: AiApiKey) -> None:
    now = time.monotonic()
    if now - _touched.get(row.id, 0.0) < TOUCH_INTERVAL_SECONDS:
        return
    _touched[row.id] = now
    try:
        await db.execute(
            update(AiApiKey)
            .where(AiApiKey.id == row.id)
            .values(last_used_at=datetime.now(timezone.utc))
        )
        await db.commit()
    except Exception:
        await db.rollback()
