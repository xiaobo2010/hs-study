from __future__ import annotations

import copy
import hashlib
import json
import logging
import time
from collections import OrderedDict

from app.core.config import settings

_logger = logging.getLogger(__name__)


def context_key(user_id: int, session_id: int, model: str, revision: object) -> str:
    digest = hashlib.sha256(json.dumps(
        revision, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":")
    ).encode()).hexdigest()
    model_hash = hashlib.sha256(model.encode()).hexdigest()[:16]
    return f"coach:context:v1:{user_id}:{session_id}:{model_hash}:{digest}"


class ContextCache:
    def __init__(self, *, ttl: int = 300, max_entries: int = 256,
                 max_bytes: int = 262144, redis=None):
        self.ttl = max(1, ttl)
        self.max_entries = max(1, max_entries)
        self.max_bytes = max_bytes
        self.redis = redis
        self.entries: OrderedDict[str, tuple[float, dict]] = OrderedDict()

    async def get(self, key: str) -> dict | None:
        if self.redis is not None:
            try:
                raw = await self.redis.get(key)
                if raw and len(raw) <= self.max_bytes:
                    value = json.loads(raw)
                    if isinstance(value, dict):
                        return value
            except Exception:
                _logger.warning("coach context cache redis read degraded")
        entry = self.entries.get(key)
        if entry is None:
            return None
        if entry[0] <= time.monotonic():
            self.entries.pop(key, None)
            return None
        self.entries.move_to_end(key)
        return copy.deepcopy(entry[1])

    async def put(self, key: str, value: dict) -> None:
        raw = json.dumps(value, ensure_ascii=False)
        if len(raw.encode()) > self.max_bytes:
            return
        now = time.monotonic()
        for stale in [k for k, (expires, _) in self.entries.items() if expires <= now]:
            self.entries.pop(stale, None)
        self.entries[key] = (now + self.ttl, copy.deepcopy(value))
        self.entries.move_to_end(key)
        while len(self.entries) > self.max_entries:
            self.entries.popitem(last=False)
        if self.redis is not None:
            try:
                await self.redis.setex(key, self.ttl, raw)
                await self.redis.zadd("coach:context:index:v1", {key: time.time()})
                await self.redis.expire("coach:context:index:v1", self.ttl)
                stale = await self.redis.zrange("coach:context:index:v1", 0, -self.max_entries - 1)
                if stale:
                    await self.redis.delete(*stale)
                    await self.redis.zrem("coach:context:index:v1", *stale)
            except Exception:
                _logger.warning("coach context cache redis write degraded")


_cache: ContextCache | None = None


def get_context_cache() -> ContextCache:
    global _cache
    if _cache is None:
        client = None
        if settings.redis_url:
            from redis.asyncio import Redis

            client = Redis.from_url(settings.redis_url, decode_responses=True,
                                    socket_timeout=1, socket_connect_timeout=1)
        _cache = ContextCache(redis=client)
    return _cache
