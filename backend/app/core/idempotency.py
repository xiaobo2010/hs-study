from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Protocol

from app.core.config import settings

TTL_S = 24 * 3600
_PREFIX = "idem:"


class IdempotencyConflict(Exception):
    pass


class _Store(Protocol):
    async def load(self, scope: str, key: str) -> dict[str, Any] | None: ...

    async def save(self, scope: str, key: str, value: dict[str, Any], ttl: int) -> None: ...


class MemoryIdempotencyStore:
    def __init__(self) -> None:
        self._data: dict[str, tuple[dict[str, Any], float]] = {}

    async def load(self, scope: str, key: str) -> dict[str, Any] | None:
        entry = self._data.get(f"{scope}:{key}")
        if entry is None:
            return None
        value, expires_at = entry
        if expires_at <= time.monotonic():
            self._data.pop(f"{scope}:{key}", None)
            return None
        return dict(value)

    async def save(self, scope: str, key: str, value: dict[str, Any], ttl: int) -> None:
        self._data[f"{scope}:{key}"] = (dict(value), time.monotonic() + ttl)

    def clear(self) -> None:
        self._data.clear()


class RedisIdempotencyStore:
    def __init__(self, url: str) -> None:
        from redis.asyncio import Redis

        self._redis = Redis.from_url(url, decode_responses=True)

    async def load(self, scope: str, key: str) -> dict[str, Any] | None:
        raw = await self._redis.get(f"{_PREFIX}{scope}:{key}")
        return json.loads(raw) if raw else None

    async def save(self, scope: str, key: str, value: dict[str, Any], ttl: int) -> None:
        await self._redis.setex(f"{_PREFIX}{scope}:{key}", ttl, json.dumps(value, ensure_ascii=False))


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


async def replay(scope: str, key: str, payload: Any) -> dict[str, Any] | None:
    entry = await get_store().load(scope, key)
    if entry is None:
        return None
    if entry.get("fingerprint") != fingerprint(payload):
        raise IdempotencyConflict(key)
    return entry.get("response")


async def store(scope: str, key: str, payload: Any, response: dict[str, Any]) -> None:
    await get_store().save(
        scope, key, {"fingerprint": fingerprint(payload), "response": response}, TTL_S
    )
