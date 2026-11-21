from __future__ import annotations

from sqlalchemy import LargeBinary, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.asset import Asset
from app.models.writing import WritingMaterial, WritingVersion, WritingWork

MB = 1024 * 1024


def _plan_value(plan: str | None, free: int, premium: int, owner: int) -> int:
    if plan == "owner":
        return owner
    if plan == "premium":
        return premium
    return free


def storage_limit_mb(plan: str | None) -> int:
    return _plan_value(
        plan, settings.storage_mb_free, settings.storage_mb_premium, settings.storage_mb_owner
    )


def max_upload_mb(plan: str | None) -> int:
    return _plan_value(
        plan, settings.asset_max_mb_free, settings.asset_max_mb_premium, settings.asset_max_mb_owner
    )


def storage_limit_bytes(plan: str | None) -> int:
    return int(storage_limit_mb(plan)) * MB


def max_upload_bytes(plan: str | None) -> int:
    return int(max_upload_mb(plan)) * MB


def _dialect_name(db: AsyncSession) -> str:
    bind = db.get_bind()
    return getattr(getattr(bind, "dialect", None), "name", "sqlite")


def _text_bytes(column: object, dialect: str) -> object:
    if dialect == "postgresql":
        return func.octet_length(column)
    return func.length(func.cast(column, LargeBinary))


async def storage_usage(db: AsyncSession, user_id: int) -> dict:
    dialect = _dialect_name(db)
    asset_row = (
        await db.execute(
            select(func.count(Asset.id), func.coalesce(func.sum(Asset.size_bytes), 0)).where(
                Asset.user_id == user_id
            )
        )
    ).one()
    material_bytes = await db.scalar(
        select(func.coalesce(func.sum(_text_bytes(WritingMaterial.content, dialect)), 0)).where(
            WritingMaterial.user_id == user_id
        )
    )
    version_bytes = await db.scalar(
        select(func.coalesce(func.sum(_text_bytes(WritingVersion.text, dialect)), 0))
        .select_from(WritingVersion)
        .join(WritingWork, WritingWork.id == WritingVersion.work_id)
        .where(WritingWork.user_id == user_id)
    )
    return {
        "assets": {"count": int(asset_row[0] or 0), "bytes": int(asset_row[1] or 0)},
        "texts": {"bytes": int(material_bytes or 0) + int(version_bytes or 0)},
    }
