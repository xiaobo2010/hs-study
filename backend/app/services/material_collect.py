from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage_quota
from app.core.deps import CurrentUser
from app.models import WritingMaterial
from app.schemas.chinese import MaterialCollectIn
from app.services.library import lock_resource_write
from app.services.memory_sync import (
    MATERIAL_SOURCE_TYPE,
    delete_source_memory,
    sync_material_memory,
)


class MaterialStorageExceeded(Exception):
    def __init__(self, used: int, limit: int):
        self.used = used
        self.limit = limit
        super().__init__("storage_quota_exceeded")


async def find_collected_material(
    db: AsyncSession, user_id: int, card_id: str
) -> WritingMaterial | None:
    """按 (user, 公开素材卡 id) 找已收藏的个人素材。"""
    return await db.scalar(
        select(WritingMaterial)
        .where(
            WritingMaterial.user_id == user_id,
            WritingMaterial.wenshu_card_id == card_id,
        )
        .order_by(WritingMaterial.id)
        .limit(1)
    )


async def find_legacy_copy(
    db: AsyncSession, user_id: int, payload: MaterialCollectIn
) -> WritingMaterial | None:
    """兼容旧版「存到个人素材库」留下的无来源键副本。

    旧版保存时会沿用卡片标题、类型、正文和来源；用户也可能已经编辑过正文。
    优先用「标题 + 类型 + 正文」精确命中；正文改过时，再退回「标题 + 类型 + 来源」
    （来源为空则不会做模糊匹配），避免为同一张卡再建一条重复素材。
    """
    stmt = select(WritingMaterial).where(
        WritingMaterial.user_id == user_id,
        WritingMaterial.wenshu_card_id.is_(None),
        WritingMaterial.verification != "failed",
        WritingMaterial.title == payload.title,
        WritingMaterial.kind == payload.kind,
    )
    if payload.source:
        stmt = stmt.where(
            or_(
                WritingMaterial.content == payload.content,
                WritingMaterial.source == payload.source,
            )
        )
    else:
        stmt = stmt.where(WritingMaterial.content == payload.content)
    return await db.scalar(stmt.order_by(WritingMaterial.id).limit(1))


async def collect_card(
    db: AsyncSession, user: CurrentUser, payload: MaterialCollectIn
) -> WritingMaterial:
    """幂等收藏一张公开素材卡。

    - 已收藏：直接返回原素材，不覆盖用户后来的编辑。
    - 旧副本：补上来源键后复用，不重复入库。
    - 新收藏：按旧版保存格式落一条个人素材，并同步记忆条目。
    """
    await lock_resource_write(db, WritingMaterial, user.id)

    existing = await find_collected_material(db, user.id, payload.card_id)
    if existing is not None:
        if existing.uncollected_at is not None or existing.verification == "failed":
            existing.uncollected_at = None
            if existing.verification == "failed":
                existing.verification = "unverified"
            await sync_material_memory(db, user, existing)
            await db.commit()
            await db.refresh(existing)
        return existing

    legacy = await find_legacy_copy(db, user.id, payload)
    if legacy is not None:
        legacy.wenshu_card_id = payload.card_id
        await db.commit()
        await db.refresh(legacy)
        return legacy

    write_bytes = len(payload.content.encode("utf-8"))
    usage = await storage_quota.storage_usage(db, user.id)
    used = storage_quota.total_bytes(usage)
    limit = storage_quota.storage_limit_bytes(user.plan)
    if used + write_bytes > limit:
        raise MaterialStorageExceeded(used, limit)

    material = WritingMaterial(
        user_id=user.id,
        kind=payload.kind,
        title=payload.title,
        content=payload.content,
        themes=payload.themes,
        angles=payload.angles,
        origin=payload.origin,
        source=payload.source,
        verification="unverified",
        note=payload.note,
        wenshu_card_id=payload.card_id,
    )
    db.add(material)
    await db.flush()
    await sync_material_memory(db, user, material)
    await db.commit()
    await db.refresh(material)
    return material


async def uncollect_card(db: AsyncSession, user_id: int, card_id: str) -> bool:
    """移出列表并清理同步记忆。保留正文和来源键，以便重新收藏。"""
    await lock_resource_write(db, WritingMaterial, user_id)
    material = await find_collected_material(db, user_id, card_id)
    if material is None or material.uncollected_at is not None:
        return False
    material.uncollected_at = datetime.now(UTC)
    await delete_source_memory(db, user_id, MATERIAL_SOURCE_TYPE, material.id)
    await db.commit()
    return True
