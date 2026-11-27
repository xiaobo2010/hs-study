from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import registry
from app.ai.config import ai_settings
from app.ai.quota import PLAN_RANK, daily_limit_for, default_limit_for
from app.core import storage_quota
from app.core.deps import CurrentUser, get_current_user
from app.core.memory_quota import limit_for
from app.db.engine import get_db
from app.models.ai import AiModel

router = APIRouter(tags=["account"])

PLANS = ("free", "premium", "ultra")
RATE_DEFAULTS = {"free": 1, "premium": 3, "ultra": 5, "owner": 0}


def _models_for(plan: str, rows: list[AiModel]) -> list[str]:
    rank = PLAN_RANK.get(plan, 0)
    return [
        row.name
        for row in rows
        if row.min_plan is None or PLAN_RANK.get(row.min_plan, 0) <= rank
    ]


def _plan_view(key: str, rows: list[AiModel]) -> dict[str, Any]:
    settings = ai_settings()
    return {
        "key": key,
        "monthlyAf": default_limit_for(key),
        "dailyAf": daily_limit_for(key),
        "storageMb": storage_quota.storage_limit_mb(key),
        "maxUploadMb": storage_quota.max_upload_mb(key),
        "memoryLimit": limit_for(key),
        "rateMultiplier": getattr(settings, f"rate_multiplier_{key}", RATE_DEFAULTS[key]),
        "models": _models_for(key, rows),
    }


@router.get("/me/storage")
async def my_storage(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    usage = await storage_quota.storage_usage(db, user.id)
    assets = usage["assets"]
    texts = usage["texts"]
    return {
        "plan": user.plan,
        "usedBytes": storage_quota.total_bytes(usage),
        "limitBytes": storage_quota.storage_limit_bytes(user.plan),
        "maxUploadMb": storage_quota.max_upload_mb(user.plan),
        "assets": {"count": assets["count"], "bytes": assets["bytes"]},
        "texts": {"bytes": texts["bytes"]},
        "library": usage["library"],
    }


@router.get("/account/plans")
async def list_plans(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    rows = await registry.enabled_models(db)
    return {"plans": [_plan_view(key, rows) for key in PLANS]}
