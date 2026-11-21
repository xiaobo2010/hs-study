from __future__ import annotations

import logging
import time
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import quota, usage
from app.ai.config import ai_settings
from app.ai.registry import env_model_rate, model_rate as registry_model_rate
from app.core.config import settings
from app.models.ai import AiUsageLog

_logger = logging.getLogger(__name__)
_PREFIX = "rl:"
_WINDOW_S = 60
_calls: dict[str, list[float]] = {}


class _RateStore(Protocol):
    async def hit(self, key: str, cap: int) -> bool: ...


class MemoryRateStore:
    async def hit(self, key: str, cap: int) -> bool:
        now = time.monotonic()
        window = [stamp for stamp in _calls.get(key, []) if now - stamp < _WINDOW_S]
        if len(window) >= cap:
            _calls[key] = window
            return False
        window.append(now)
        _calls[key] = window
        return True

    def clear(self) -> None:
        _calls.clear()


class RedisRateStore:
    def __init__(self, client: Any) -> None:
        self._redis = client

    async def hit(self, key: str, cap: int) -> bool:
        bucket = int(time.time() // _WINDOW_S)
        redis_key = f"{_PREFIX}{key}:{bucket}"
        count = await self._redis.incr(redis_key)
        if count == 1:
            await self._redis.expire(redis_key, _WINDOW_S)
        return count <= cap


_store: _RateStore | None = None
_memory = MemoryRateStore()
_degraded = False


def _build_store() -> _RateStore:
    if settings.redis_url:
        from redis.asyncio import Redis

        return RedisRateStore(Redis.from_url(settings.redis_url, decode_responses=True))
    return _memory


def get_rate_store() -> _RateStore:
    global _store
    if _store is None:
        _store = _build_store()
    return _store


def rate_store_kind() -> str:
    return "redis" if settings.redis_url else "memory"


def reset_rate_store() -> None:
    global _store, _degraded
    _store = None
    _degraded = False
    _memory.clear()


async def _hit(key: str, cap: int) -> bool:
    global _degraded
    store = get_rate_store()
    if isinstance(store, RedisRateStore):
        try:
            return await store.hit(key, cap)
        except Exception as exc:
            if not _degraded:
                _degraded = True
                _logger.warning(
                    "rate limit store degraded to memory: %s", type(exc).__name__
                )
            return await _memory.hit(key, cap)
    return await store.hit(key, cap)


async def rate_limited(key: str, limit: int | None = None, multiplier: int = 1) -> bool:
    if multiplier <= 0:
        return True
    cap = ai_settings().rate_limit_per_minute if limit is None else limit
    cap *= multiplier
    return await _hit(key, cap)


def compute_units(
    model: str,
    tokens: dict[str, int | None] | None,
    prompt_chars: int,
    completion_chars: int,
    status: str,
    fixed_units: int | None = None,
    rate: float | None = None,
) -> int:
    if fixed_units is not None:
        return max(0, int(fixed_units))
    fields = tokens or {}
    rate = env_model_rate(model) if rate is None else rate
    if usage.has_tokens(fields):
        return usage.credit_units(fields.get("total_tokens"), rate)
    if status == "error" and completion_chars == 0:
        return 0
    return usage.estimate_units(prompt_chars, completion_chars, rate)


async def settle(
    db: AsyncSession,
    principal,
    request_id: str,
    *,
    model: str,
    status: str,
    endpoint: str = "chat",
    error_code: str | None = None,
    started: float | None = None,
    first_token_ms: int | None = None,
    tokens: dict[str, int | None] | None = None,
    prompt_chars: int = 0,
    completion_chars: int = 0,
    fixed_units: int | None = None,
) -> int:
    rate = await registry_model_rate(db, model)
    units = compute_units(model, tokens, prompt_chars, completion_chars, status, fixed_units, rate)
    if units > 0:
        try:
            consumed, used, limit = await quota.consume(db, principal.user_id, principal.plan, units)
            if not consumed:
                _logger.error(
                    "ai quota consume rejected during settle: user_id=%s units=%s used=%s limit=%s",
                    principal.user_id,
                    units,
                    used,
                    limit,
                )
        except Exception as exc:
            await db.rollback()
            _logger.warning("ai quota settle failed: %s", type(exc).__name__)
    latency_ms = int((time.monotonic() - started) * 1000) if started is not None else 0
    fields = tokens or {}
    try:
        db.add(
            AiUsageLog(
                user_id=principal.user_id,
                api_key_id=principal.api_key_id,
                request_id=request_id,
                model=model,
                endpoint=endpoint,
                status=status,
                error_code=error_code,
                latency_ms=latency_ms,
                first_token_ms=first_token_ms,
                prompt_tokens=fields.get("prompt_tokens"),
                completion_tokens=fields.get("completion_tokens"),
                total_tokens=fields.get("total_tokens"),
                cache_read_tokens=fields.get("cache_read_tokens"),
                cache_write_tokens=fields.get("cache_write_tokens"),
                units=units,
                rate_snapshot=rate,
            )
        )
        await db.commit()
    except Exception as exc:
        await db.rollback()
        _logger.warning("ai usage log failed: %s", type(exc).__name__)
    return units
