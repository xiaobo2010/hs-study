import json
import time
import uuid
from typing import Any, Protocol

from app.core.config import settings


class SessionStore(Protocol):
    async def save(self, sid: str, data: dict[str, Any], ttl: int) -> None: ...

    async def load(self, sid: str, ttl: int) -> dict[str, Any] | None: ...

    async def drop(self, sid: str) -> None: ...


class MemorySessionStore:
    def __init__(self) -> None:
        self._data: dict[str, tuple[dict[str, Any], float]] = {}

    async def save(self, sid: str, data: dict[str, Any], ttl: int) -> None:
        self._data[sid] = (dict(data), time.monotonic() + ttl)

    async def load(self, sid: str, ttl: int) -> dict[str, Any] | None:
        entry = self._data.get(sid)
        if entry is None:
            return None
        data, expires_at = entry
        if expires_at <= time.monotonic():
            self._data.pop(sid, None)
            return None
        self._data[sid] = (data, time.monotonic() + ttl)
        return dict(data)

    async def drop(self, sid: str) -> None:
        self._data.pop(sid, None)

    def clear(self) -> None:
        self._data.clear()


class RedisSessionStore:
    def __init__(self, url: str) -> None:
        from redis.asyncio import Redis

        self._redis = Redis.from_url(url, decode_responses=True)

    async def save(self, sid: str, data: dict[str, Any], ttl: int) -> None:
        await self._redis.setex(f"session:{sid}", ttl, json.dumps(data))

    async def load(self, sid: str, ttl: int) -> dict[str, Any] | None:
        key = f"session:{sid}"
        raw = await self._redis.get(key)
        if raw is None:
            return None
        await self._redis.expire(key, ttl)
        return json.loads(raw)

    async def drop(self, sid: str) -> None:
        await self._redis.delete(f"session:{sid}")


_store: SessionStore | None = None


def get_session_store() -> SessionStore:
    global _store
    if _store is None:
        if settings.redis_url:
            _store = RedisSessionStore(settings.redis_url)
        else:
            _store = MemorySessionStore()
    return _store


def new_session_id() -> str:
    return uuid.uuid4().hex


def session_ttl() -> int:
    return settings.session_ttl_seconds
