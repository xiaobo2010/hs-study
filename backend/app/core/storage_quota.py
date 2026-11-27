from __future__ import annotations

from sqlalchemy import LargeBinary, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.asset import Asset
from app.models.coach import CoachMessage
from app.models.library import LibraryResource
from app.models.memory import MemoryItem
from app.models.note import MathNote
from app.models.wenshu import WenshuProfile
from app.models.writing import WritingMaterial, WritingVersion, WritingWork

MB = 1024 * 1024


def _plan_value(plan: str | None, free: int, premium: int, ultra: int, owner: int) -> int:
    if plan == "owner":
        return owner
    if plan == "ultra":
        return ultra
    if plan == "premium":
        return premium
    return free


def storage_limit_mb(plan: str | None) -> int:
    return _plan_value(
        plan,
        settings.storage_mb_free,
        settings.storage_mb_premium,
        settings.storage_mb_ultra,
        settings.storage_mb_owner,
    )


def max_upload_mb(plan: str | None) -> int:
    return _plan_value(
        plan,
        settings.asset_max_mb_free,
        settings.asset_max_mb_premium,
        settings.asset_max_mb_ultra,
        settings.asset_max_mb_owner,
    )


def storage_limit_bytes(plan: str | None) -> int:
    return int(storage_limit_mb(plan)) * MB


def max_upload_bytes(plan: str | None) -> int:
    return int(max_upload_mb(plan)) * MB


def total_bytes(usage: dict) -> int:
    return (
        int(usage["assets"]["bytes"])
        + int(usage["texts"]["bytes"])
        + int(usage.get("library", {}).get("bytes", 0))
    )


def _dialect_name(db: AsyncSession) -> str:
    bind = db.get_bind()
    return getattr(getattr(bind, "dialect", None), "name", "sqlite")


def _text_bytes(column: object, dialect: str) -> object:
    if dialect == "postgresql":
        return func.octet_length(column)
    return func.length(func.cast(column, LargeBinary))


async def _sum_text_bytes(
    db: AsyncSession,
    column: object,
    user_column: object,
    user_id: int,
    dialect: str,
) -> int:
    value = await db.scalar(
        select(func.coalesce(func.sum(_text_bytes(column, dialect)), 0)).where(user_column == user_id)
    )
    return int(value or 0)


async def storage_usage(db: AsyncSession, user_id: int) -> dict:
    dialect = _dialect_name(db)
    asset_row = (
        await db.execute(
            select(func.count(Asset.id), func.coalesce(func.sum(Asset.size_bytes), 0)).where(
                Asset.user_id == user_id
            )
        )
    ).one()
    material_bytes = await _sum_text_bytes(
        db, WritingMaterial.content, WritingMaterial.user_id, user_id, dialect
    )
    version_bytes = await db.scalar(
        select(func.coalesce(func.sum(_text_bytes(WritingVersion.text, dialect)), 0))
        .select_from(WritingVersion)
        .join(WritingWork, WritingWork.id == WritingVersion.work_id)
        .where(WritingWork.user_id == user_id)
    )
    note_bytes = await _sum_text_bytes(db, MathNote.content, MathNote.user_id, user_id, dialect)
    memory_bytes = await _sum_text_bytes(db, MemoryItem.content, MemoryItem.user_id, user_id, dialect)
    coach_bytes = await _sum_text_bytes(db, CoachMessage.content, CoachMessage.user_id, user_id, dialect)
    library_row = (
        await db.execute(
            select(
                func.count(LibraryResource.id),
                func.coalesce(func.sum(LibraryResource.size_bytes), 0),
            ).where(LibraryResource.user_id == user_id)
        )
    ).one()
    wenshu_row = (
        await db.execute(
            select(
                func.count(WenshuProfile.id),
                func.coalesce(func.sum(WenshuProfile.size_bytes), 0),
            ).where(WenshuProfile.user_id == user_id)
        )
    ).one()
    return {
        "assets": {"count": int(asset_row[0] or 0), "bytes": int(asset_row[1] or 0)},
        "texts": {
            "bytes": int(material_bytes)
            + int(version_bytes or 0)
            + int(note_bytes)
            + int(memory_bytes)
            + int(coach_bytes)
        },
        "library": {
            "count": int(library_row[0] or 0) + int(wenshu_row[0] or 0),
            "bytes": int(library_row[1] or 0) + int(wenshu_row[1] or 0),
        },
    }
