from __future__ import annotations

import hashlib
import json
import time
import uuid
from contextvars import ContextVar, Token
from typing import Any, Protocol

from app.core.config import settings

TTL_S = 24 * 3600
_PREFIX = "idem:"


class IdempotencyConflict(Exception):
    pass


class IdempotencyInProgress(Exception):
    pass


class IdempotencyUnavailable(Exception):
    pass


_owner: ContextVar[str | None] = ContextVar("idempotency_owner", default=None)


def bind_request_owner(owner: str | None = None) -> Token:
    return _owner.set(owner or uuid.uuid4().hex)


def reset_request_owner(token: Token) -> None:
    _owner.reset(token)


def current_owner() -> str | None:
    return _owner.get()


def _owner_token(explicit: str | None = None) -> str:
    if explicit is not None:
        return explicit
    value = _owner.get()
    if value is None:
        value = uuid.uuid4().hex
        _owner.set(value)
    return value


class _Store(Protocol):
    async def claim(
        self, scope: str, key: str, fingerprint: str, owner: str, ttl: float
    ) -> tuple[str, dict[str, Any] | None]: ...

    async def complete(
        self,
        scope: str,
        key: str,
        fingerprint: str,
        owner: str,
        response: dict[str, Any],
        ttl: float,
    ) -> bool: ...

    async def release(self, scope: str, key: str, fingerprint: str, owner: str) -> bool: ...


class MemoryIdempotencyStore:
    def __init__(self) -> None:
        self._data: dict[str, dict[str, Any]] = {}

    async def claim(
        self, scope: str, key: str, fingerprint: str, owner: str, ttl: float
    ) -> tuple[str, dict[str, Any] | None]:
        store_key = f"{scope}:{key}"
        now = time.monotonic()
        entry = self._data.get(store_key)
        if entry is not None and entry["expires_at"] <= now:
            self._data.pop(store_key, None)
            entry = None
        if entry is None:
            self._data[store_key] = {
                "fingerprint": fingerprint,
                "state": "pending",
                "owner": owner,
                "expires_at": now + ttl,
            }
            return "claimed", None
        if entry["fingerprint"] != fingerprint:
            return "mismatch", None
        if entry["state"] == "completed":
            return "completed", dict(entry["response"])
        return "pending", None

    async def complete(
        self,
        scope: str,
        key: str,
        fingerprint: str,
        owner: str,
        response: dict[str, Any],
        ttl: float,
    ) -> bool:
        store_key = f"{scope}:{key}"
        entry = self._data.get(store_key)
        if entry is None or entry["expires_at"] <= time.monotonic():
            return False
        if entry["fingerprint"] != fingerprint or entry["owner"] != owner:
            return False
        if entry["state"] != "pending":
            return False
        entry["state"] = "completed"
        entry["response"] = dict(response)
        entry["expires_at"] = time.monotonic() + ttl
        return True

    async def release(self, scope: str, key: str, fingerprint: str, owner: str) -> bool:
        store_key = f"{scope}:{key}"
        entry = self._data.get(store_key)
        if entry is None or entry["expires_at"] <= time.monotonic():
            return False
        if entry["fingerprint"] != fingerprint or entry["owner"] != owner:
            return False
        if entry["state"] != "pending":
            return False
        self._data.pop(store_key, None)
        return True

    def clear(self) -> None:
        self._data.clear()


_CLAIM_LUA = """
local raw = redis.call('GET', KEYS[1])
if raw then
  local entry = cjson.decode(raw)
  if entry['fingerprint'] ~= ARGV[1] then
    return {'mismatch'}
  end
  if entry['state'] == 'completed' then
    return {'completed', raw}
  end
  return {'pending'}
end
local entry = cjson.encode({fingerprint=ARGV[1], state='pending', owner=ARGV[2]})
redis.call('SET', KEYS[1], entry, 'PX', ARGV[3])
return {'claimed'}
"""

_COMPLETE_LUA = """
local raw = redis.call('GET', KEYS[1])
if not raw then
  return 0
end
local entry = cjson.decode(raw)
if entry['fingerprint'] ~= ARGV[1] or entry['owner'] ~= ARGV[2] or entry['state'] ~= 'pending' then
  return 0
end
local updated = cjson.encode({fingerprint=ARGV[1], state='completed', owner=ARGV[2], response=ARGV[3]})
redis.call('SET', KEYS[1], updated, 'PX', ARGV[4])
return 1
"""

_RELEASE_LUA = """
local raw = redis.call('GET', KEYS[1])
if not raw then
  return 0
end
local entry = cjson.decode(raw)
if entry['fingerprint'] ~= ARGV[1] or entry['owner'] ~= ARGV[2] or entry['state'] ~= 'pending' then
  return 0
end
redis.call('DEL', KEYS[1])
return 1
"""


class RedisIdempotencyStore:
    def __init__(self, url: str, client: Any | None = None) -> None:
        if client is None:
            from redis.asyncio import Redis

            client = Redis.from_url(url, decode_responses=True)
        self._redis = client

    @staticmethod
    def _key(scope: str, key: str) -> str:
        return f"{_PREFIX}{scope}:{key}"

    async def claim(
        self, scope: str, key: str, fingerprint: str, owner: str, ttl: float
    ) -> tuple[str, dict[str, Any] | None]:
        try:
            result = await self._redis.eval(
                _CLAIM_LUA,
                1,
                self._key(scope, key),
                fingerprint,
                owner,
                str(int(ttl * 1000)),
            )
            if result[0] == "completed":
                entry = json.loads(result[1])
                return "completed", json.loads(entry["response"])
            return str(result[0]), None
        except Exception as exc:
            raise IdempotencyUnavailable("idempotency_store_unavailable") from exc

    async def complete(
        self,
        scope: str,
        key: str,
        fingerprint: str,
        owner: str,
        response: dict[str, Any],
        ttl: float,
    ) -> bool:
        try:
            result = await self._redis.eval(
                _COMPLETE_LUA,
                1,
                self._key(scope, key),
                fingerprint,
                owner,
                json.dumps(response, ensure_ascii=False),
                str(int(ttl * 1000)),
            )
            return int(result) == 1
        except Exception as exc:
            raise IdempotencyUnavailable("idempotency_store_unavailable") from exc

    async def release(self, scope: str, key: str, fingerprint: str, owner: str) -> bool:
        try:
            result = await self._redis.eval(
                _RELEASE_LUA, 1, self._key(scope, key), fingerprint, owner
            )
            return int(result) == 1
        except Exception as exc:
            raise IdempotencyUnavailable("idempotency_store_unavailable") from exc

    async def aclose(self) -> None:
        await self._redis.aclose()


_store: _Store | None = None


def get_store() -> _Store:
    global _store
    if _store is None:
        if settings.redis_url:
            _store = RedisIdempotencyStore(settings.redis_url)
        else:
            _store = MemoryIdempotencyStore()
    return _store


def store_kind() -> str:
    return "redis" if settings.redis_url else "memory"


def reset_store() -> None:
    global _store
    store = _store
    if isinstance(store, MemoryIdempotencyStore):
        store.clear()
    _store = None


def fingerprint(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


async def replay(
    scope: str, key: str, payload: Any, owner: str | None = None
) -> dict[str, Any] | None:
    status, response = await get_store().claim(
        scope, key, fingerprint(payload), _owner_token(owner), TTL_S
    )
    if status == "completed":
        return response
    if status == "pending":
        raise IdempotencyInProgress(key)
    if status == "mismatch":
        raise IdempotencyConflict(key)
    return None


async def store(
    scope: str,
    key: str,
    payload: Any,
    response: dict[str, Any],
    owner: str | None = None,
) -> bool:
    return await get_store().complete(
        scope, key, fingerprint(payload), _owner_token(owner), response, TTL_S
    )


async def release(
    scope: str, key: str, payload: Any, owner: str | None = None
) -> bool:
    return await get_store().release(
        scope, key, fingerprint(payload), _owner_token(owner)
    )
