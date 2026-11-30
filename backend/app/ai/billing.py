from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import providers, quota, usage
from app.ai.config import ai_settings
from app.ai.registry import env_model_rate, model_rate as registry_model_rate
from app.core.config import settings
from app.models.ai import AiApiKey, AiUsageLog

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


@dataclass
class Invocation:
    request_id: str
    endpoint: str
    model: str
    route: providers.ModelRoute
    payload: dict[str, Any]
    rate: float
    reservation_id: str
    amount: int
    plan: str | None
    user_id: int
    fixed_units: int | None = None
    started: float = field(default_factory=time.monotonic)
    executed_provider_id: int | None = None
    executed_provider_name: str | None = None
    slot: Any = None
    slot_released: bool = False
    settled: bool = False
    principal: Any = None
    observed_tokens: dict[str, int | None] | None = None
    observed_prompt_chars: int = 0
    observed_completion_chars: int = 0
    observed_output: bool = False

    def release_slot(self) -> None:
        if self.slot is not None and not self.slot_released:
            self.slot_released = True
            self.slot.release()

    def observe(
        self,
        *,
        tokens: dict[str, int | None] | None = None,
        prompt_chars: int | None = None,
        completion_chars: int | None = None,
        has_output: bool | None = None,
    ) -> None:
        if tokens is not None:
            self.observed_tokens = dict(tokens)
        if prompt_chars is not None:
            self.observed_prompt_chars = max(self.observed_prompt_chars, int(prompt_chars))
        if completion_chars is not None:
            self.observed_completion_chars = max(
                self.observed_completion_chars, int(completion_chars)
            )
        if has_output:
            self.observed_output = True


def _derived_total(
    fields: dict[str, int | None], prompt_chars: int, completion_chars: int
) -> int | None:
    total = fields.get("total_tokens")
    if total is not None:
        return total
    prompt = fields.get("prompt_tokens")
    completion = fields.get("completion_tokens")
    if prompt is None and completion is None:
        return None
    if prompt is None:
        prompt = (max(0, prompt_chars) + 3) // 4
    if completion is None:
        completion = (max(0, completion_chars) + 3) // 4
    return max(0, int(prompt)) + max(0, int(completion))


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
    total = _derived_total(fields, prompt_chars, completion_chars)
    if total is not None:
        return usage.credit_units(total, rate)
    if status in ("error", "cancelled") and completion_chars == 0:
        return 0
    return usage.estimate_units(prompt_chars, completion_chars, rate)


def _token_source(
    tokens: dict[str, int | None] | None, prompt_chars: int, completion_chars: int
) -> str:
    fields = tokens or {}
    if fields.get("total_tokens") is not None:
        return "provider"
    prompt = fields.get("prompt_tokens")
    completion = fields.get("completion_tokens")
    if prompt is not None and completion is not None:
        return "provider_derived"
    if prompt is not None or completion is not None:
        return "partial"
    if prompt_chars or completion_chars:
        return "estimated"
    return "none"


async def _ensure_target(
    db: AsyncSession, provider_id: int, upstream_name: str, provider_name: str
) -> int:
    from app.ai.ratings import ensure_target

    target = await ensure_target(db, provider_id, upstream_name, provider_name)
    await db.flush()
    return int(target.id)


async def prepare(
    db: AsyncSession,
    principal,
    request_id: str,
    *,
    payload: dict[str, Any],
    endpoint: str = "chat",
    fixed_units: int | None = None,
    allow_tools: bool = False,
    started: float | None = None,
) -> Invocation:
    if not isinstance(payload, dict):
        raise providers.UpstreamError("AI_BAD_REQUEST", 400)
    model = payload.get("model")
    if not isinstance(model, str) or not model.strip():
        from app.ai import registry

        resolved = await registry.resolve_default_model(db, plan=principal.plan)
        if not resolved:
            raise providers.UpstreamError("AI_NO_MODEL_CONFIGURED", 503)
        payload = {**payload, "model": resolved}
        model = resolved
    model = model.strip()
    route = await providers.resolve_route(db, model)
    clean = providers.validate_chat_payload(payload, route, allow_tools=allow_tools)
    if route.provider_id is not None:
        target_id = await _ensure_target(
            db,
            route.provider_id,
            route.upstream_model,
            route.provider_name or "",
        )
        route = providers.ModelRoute(
            candidates=route.candidates,
            upstream_model=route.upstream_model,
            capabilities=route.capabilities,
            reasoning_efforts=route.reasoning_efforts,
            default_reasoning_effort=route.default_reasoning_effort,
            model_id=route.model_id,
            model_name=route.model_name,
            provider_id=route.provider_id,
            provider_name=route.provider_name,
            rate=route.rate,
            context_window=route.context_window,
            max_output_tokens=route.max_output_tokens,
            rating_target_id=target_id,
        )
    amount = (
        max(0, int(fixed_units))
        if fixed_units is not None
        else usage.credit_units(providers.estimate_reservation_tokens(clean), route.rate)
    )
    reservation_id = await quota.reserve(
        db,
        principal.user_id,
        principal.plan,
        amount,
        request_id=request_id,
        endpoint=endpoint,
        rate=route.rate,
        model=model,
        model_id=route.model_id,
        provider_id=route.provider_id,
        provider_name_snapshot=route.provider_name,
        upstream_name_snapshot=route.upstream_model,
        rating_target_id=route.rating_target_id,
    )
    invocation = Invocation(
        request_id=request_id,
        endpoint=endpoint,
        model=model,
        route=route,
        payload=clean,
        rate=route.rate,
        reservation_id=reservation_id,
        amount=amount,
        plan=principal.plan,
        user_id=principal.user_id,
        fixed_units=fixed_units,
        started=started if started is not None else time.monotonic(),
        principal=principal,
        observed_prompt_chars=providers.payload_chars(clean)[0],
    )
    db.info.setdefault("ai_pending_invocations", []).append(invocation)
    await _acquire_slot(db, principal, invocation)
    return invocation


async def _acquire_slot(db: AsyncSession, principal, invocation: Invocation) -> None:
    from app.ai.gateway import _get_slots

    slots = _get_slots()
    try:
        await slots.acquire(quota.PLAN_RANK.get(principal.plan, 0))
    except BaseException:
        await _abandon(db, principal, invocation)
        raise
    invocation.slot = slots


async def prepare_fixed(
    db: AsyncSession,
    principal,
    request_id: str,
    *,
    units: int,
    model: str,
    endpoint: str,
    started: float | None = None,
) -> Invocation:
    amount = max(0, int(units))
    route = providers.ModelRoute(
        candidates=(),
        upstream_model=model,
        model_name=model,
        rate=1.0,
    )
    reservation_id = await quota.reserve(
        db,
        principal.user_id,
        principal.plan,
        amount,
        request_id=request_id,
        endpoint=endpoint,
        rate=1.0,
        model=model,
        upstream_name_snapshot=model,
    )
    invocation = Invocation(
        request_id=request_id,
        endpoint=endpoint,
        model=model,
        route=route,
        payload={},
        rate=1.0,
        reservation_id=reservation_id,
        amount=amount,
        plan=principal.plan,
        user_id=principal.user_id,
        fixed_units=amount,
        started=started if started is not None else time.monotonic(),
        principal=principal,
    )
    db.info.setdefault("ai_pending_invocations", []).append(invocation)
    await _acquire_slot(db, principal, invocation)
    return invocation


async def _abandon(db: AsyncSession, principal, invocation: Invocation) -> None:
    try:
        await settle(
            db,
            principal,
            invocation.request_id,
            model=invocation.model,
            status="cancelled",
            endpoint=invocation.endpoint,
            fixed_units=0,
            invocation=invocation,
        )
    except Exception as exc:
        await db.rollback()
        _logger.error(
            "ai reservation abandon failed: %s (%s)",
            invocation.reservation_id,
            type(exc).__name__,
        )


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
    invocation: Invocation | None = None,
    has_output: bool | None = None,
) -> int:
    fields = tokens or {}
    if invocation is not None:
        model = invocation.model
        endpoint = invocation.endpoint
        rate = invocation.rate
        fixed = invocation.fixed_units if fixed_units is None else fixed_units
        if started is None:
            started = invocation.started
    else:
        rate = await registry_model_rate(db, model)
        fixed = fixed_units
    billed = compute_units(
        model, fields, prompt_chars, completion_chars, status, fixed, rate
    )
    output = (
        has_output
        if has_output is not None
        else completion_chars > 0 or (fields.get("completion_tokens") or 0) > 0
    )
    token_source = _token_source(fields, prompt_chars, completion_chars)
    if fixed is not None:
        token_source = "fixed"
    latency_ms = int((time.monotonic() - started) * 1000) if started is not None else 0
    route = invocation.route if invocation is not None else None
    provider_name = None
    provider_id = None
    upstream_name = None
    target_id = None
    model_id = None
    model_name = None
    if route is not None:
        provider_id = invocation.executed_provider_id or route.provider_id
        provider_name = invocation.executed_provider_name or route.provider_name
        upstream_name = route.upstream_model
        target_id = route.rating_target_id
        model_id = route.model_id
        model_name = route.model_name or model
    try:
        if invocation is not None:
            outcome = await quota.settle_reservation(db, invocation.reservation_id, billed)
            if outcome.already_settled:
                invocation.settled = True
                return outcome.billed_units
            charged = outcome.charged_units
        else:
            charged = 0
            if billed > 0:
                consumed, _used, _limit = await quota.consume(
                    db, principal.user_id, principal.plan, billed
                )
                charged = billed if consumed else 0
                if not consumed:
                    _logger.error(
                        "ai quota consume rejected during settle: user_id=%s billed=%s",
                        principal.user_id,
                        billed,
                    )
        api_key_id = principal.api_key_id
        if api_key_id is not None:
            exists = await db.scalar(
                select(AiApiKey.id)
                .where(AiApiKey.id == api_key_id)
                .with_for_update(read=True, key_share=True)
            )
            if exists is None:
                api_key_id = None
        db.add(
            AiUsageLog(
                user_id=principal.user_id,
                api_key_id=api_key_id,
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
                units=billed,
                billed_units=billed,
                charged_units=charged,
                token_source=token_source,
                has_output=bool(output),
                rate_snapshot=rate,
                rating_target_id=target_id,
                model_id=model_id,
                provider_name_snapshot=provider_name,
                model_name_snapshot=model_name,
                upstream_name_snapshot=upstream_name,
            )
        )
        await db.commit()
        if invocation is not None:
            invocation.settled = True
            pending = db.info.get("ai_pending_invocations")
            if pending is not None:
                db.info["ai_pending_invocations"] = [
                    item for item in pending if item is not invocation
                ]
    except Exception:
        await db.rollback()
        raise
    finally:
        if invocation is not None:
            invocation.release_slot()
    return billed


async def finish(
    db: AsyncSession,
    invocation: Invocation,
    *,
    status: str = "cancelled",
    error_code: str | None = None,
) -> None:
    if invocation.settled:
        invocation.release_slot()
        return
    principal = invocation.principal
    if principal is None:
        invocation.release_slot()
        return
    try:
        await db.rollback()
        await settle(
            db,
            principal,
            invocation.request_id,
            model=invocation.model,
            status=status,
            endpoint=invocation.endpoint,
            error_code=error_code,
            started=invocation.started,
            tokens=invocation.observed_tokens,
            prompt_chars=invocation.observed_prompt_chars,
            completion_chars=invocation.observed_completion_chars,
            has_output=invocation.observed_output,
            invocation=invocation,
        )
    except Exception as exc:
        invocation.release_slot()
        _logger.error(
            "ai pending settle failed: %s (%s)", invocation.request_id, type(exc).__name__
        )


async def finish_pending(
    db: AsyncSession, *, status: str = "cancelled", error_code: str | None = None
) -> None:
    pending = list(db.info.get("ai_pending_invocations") or [])
    for invocation in pending:
        if invocation.settled:
            invocation.release_slot()
            continue
        await finish(db, invocation, status=status, error_code=error_code)
    db.info["ai_pending_invocations"] = []


async def active_reservations(
    db: AsyncSession, *, user_id: int | None = None, older_than: Any = None
):
    return await quota.active_reservations(db, user_id=user_id, older_than=older_than)


async def settle_manual(
    db: AsyncSession, reservation_id: str, *, charged_units: int, billed_units: int | None = None
) -> dict:
    billed = max(0, int(billed_units if billed_units is not None else charged_units))
    outcome = await quota.settle_reservation(db, reservation_id, billed)
    if not outcome.already_settled:
        await db.commit()
    return {
        "reservationId": outcome.id,
        "billedUnits": outcome.billed_units,
        "chargedUnits": outcome.charged_units,
        "overageUnits": outcome.overage_units,
        "alreadySettled": outcome.already_settled,
    }
