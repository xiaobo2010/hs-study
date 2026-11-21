from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.config import ai_settings
from app.models.ai import AiModel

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
    rows = await db.scalars(select(AiModel).where(AiModel.enabled.is_(True)).order_by(AiModel.name))
    return list(rows)


async def model_allowed(db: AsyncSession, name: str) -> bool:
    if await model_count(db) == 0:
        return name in ai_settings().model_allowlist
    row = await get_model(db, name)
    return row is not None and row.enabled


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
