from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.config import ai_settings
from app.ai.provider_crypto import ProviderKeyError, decrypt_key
from app.ai.quota import PLAN_RANK
from app.models.ai import AiModel, AiProvider

_logger = logging.getLogger(__name__)


def _env_rates() -> dict[str, Any]:
    try:
        value = json.loads(ai_settings().model_rates)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def env_model_rate(model: str) -> float:
    rate = _env_rates().get(model, 1.0)
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or rate <= 0:
        return 1.0
    return float(rate)


async def seed_models(db: AsyncSession) -> None:
    settings = ai_settings()
    allowlist = set(settings.model_allowlist)
    for key in set(_env_rates()) | set(settings.model_gate):
        if key not in allowlist:
            _logger.warning("AI model config for %s is ignored because it is not in AI_MODELS", key)
    for name in settings.model_allowlist:
        exists = await db.scalar(select(AiModel.id).where(AiModel.name == name))
        if exists is not None:
            continue
        db.add(
            AiModel(
                name=name,
                rate=env_model_rate(name),
                min_plan=settings.model_gate.get(name),
                enabled=True,
            )
        )
    await db.commit()


async def model_count(db: AsyncSession) -> int:
    return int(await db.scalar(select(func.count()).select_from(AiModel)) or 0)


async def get_model(db: AsyncSession, name: str) -> AiModel | None:
    return await db.scalar(select(AiModel).where(AiModel.name == name))


def _provider_reason(provider: AiProvider) -> str | None:
    if not provider.enabled:
        return "provider_disabled"
    try:
        decrypt_key(provider.key_encrypted)
    except ProviderKeyError:
        return "provider_key_invalid"
    return None


def _env_ready() -> bool:
    settings = ai_settings()
    return bool(settings.upstream_api_key and settings.upstream_base_url.strip())


async def model_availability(
    db: AsyncSession, rows: list[AiModel]
) -> dict[str, tuple[bool, str | None]]:
    if not rows:
        return {}
    provider_rows = list((await db.scalars(select(AiProvider))).all())
    by_id = {row.id: row for row in provider_rows}
    env_ready = _env_ready()
    result: dict[str, tuple[bool, str | None]] = {}
    for row in rows:
        if not row.enabled:
            result[row.name] = (False, "disabled")
            continue
        if row.provider_id is not None:
            provider = by_id.get(row.provider_id)
            if provider is None:
                result[row.name] = (False, "provider_missing")
                continue
            reason = _provider_reason(provider)
            result[row.name] = (reason is None, reason)
            continue
        if (row.upstream_name or "").strip():
            result[row.name] = (False, "not_bound")
            continue
        if not provider_rows:
            result[row.name] = (True, None) if env_ready else (False, "no_provider")
            continue
        if len(provider_rows) == 1:
            reason = _provider_reason(provider_rows[0])
            result[row.name] = (reason is None, reason)
            continue
        result[row.name] = (False, "not_bound")
    return result


async def enabled_models(db: AsyncSession) -> list[AiModel]:
    if await model_count(db) == 0:
        return [
            AiModel(
                name=name,
                rate=env_model_rate(name),
                min_plan=ai_settings().model_gate.get(name),
                enabled=True,
            )
            for name in ai_settings().model_allowlist
        ]
    rows = list(
        (await db.scalars(select(AiModel).where(AiModel.enabled.is_(True)).order_by(AiModel.name))).all()
    )
    availability = await model_availability(db, rows)
    for row in rows:
        available, reason = availability.get(row.name, (True, None))
        row.available = available
        row.available_reason = reason
    return rows


async def model_allowed(db: AsyncSession, name: str) -> bool:
    if await model_count(db) == 0:
        return name in ai_settings().model_allowlist and _env_ready()
    row = await get_model(db, name)
    if row is None:
        return False
    availability = await model_availability(db, [row])
    return availability.get(name, (False, "missing"))[0]


async def model_min_plan(db: AsyncSession, name: str) -> str | None:
    row = await get_model(db, name)
    if row is not None:
        return row.min_plan
    if await model_count(db) == 0:
        return ai_settings().model_gate.get(name)
    return None


async def model_rate(db: AsyncSession, name: str) -> float:
    row = await get_model(db, name)
    return float(row.rate) if row is not None else env_model_rate(name)


def _plan_allows(plan: str | None, required: str | None) -> bool:
    if plan is None or required is None:
        return True
    return PLAN_RANK.get(plan, 0) >= PLAN_RANK.get(required, 0)


async def resolve_default_model(
    db: AsyncSession,
    *,
    plan: str | None = None,
    capability: str | None = None,
) -> str | None:
    settings = ai_settings()
    preferred = settings.default_model.strip()
    if await model_count(db) == 0:
        if capability is not None or not _env_ready():
            return None
        candidates = [
            name
            for name in settings.model_allowlist
            if _plan_allows(plan, settings.model_gate.get(name))
        ]
        if preferred in candidates:
            return preferred
        return candidates[0] if candidates else None
    rows = list(
        (await db.scalars(select(AiModel).where(AiModel.enabled.is_(True)).order_by(AiModel.name))).all()
    )
    availability = await model_availability(db, rows)
    candidates = [
        row
        for row in rows
        if availability.get(row.name, (False, "missing"))[0]
        and _plan_allows(plan, row.min_plan)
        and (capability is None or capability in set(row.capabilities or []))
    ]
    for row in candidates:
        if row.name == preferred:
            return row.name
    return candidates[0].name if candidates else None
