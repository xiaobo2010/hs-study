from __future__ import annotations

import hashlib
import logging
from typing import Literal

from fastapi import HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser
from app.core.errors import error_body
from app.core.memory_quota import limit_for, lock_memory_quota
from app.models import MemoryChunk, MemoryItem, User, WritingMaterial
from app.models.memory import sanitize_metadata
from app.routers.jobs import _enqueue_job
from app.services.memory_chunking import normalize_content

logger = logging.getLogger(__name__)

MEMORY_INDEX_KIND = "memory.index"
MEMORY_INDEX_PROMPT_VERSION = "memory-index-v1"
MATERIAL_SOURCE_TYPE = "writing_material"

OverLimitPolicy = Literal["raise", "skip"]

SyncUser = CurrentUser | User


def content_hash_for(content: str) -> str:
    return hashlib.sha256(normalize_content(content).encode("utf-8")).hexdigest()


async def memory_quota_state(db: AsyncSession, user: SyncUser) -> tuple[int, int | None]:
    """返回 (used, limit)；limit 为 None 表示不限量。"""
    limit = limit_for(user.plan)
    used = int(
        await db.scalar(
            select(func.count()).select_from(MemoryItem).where(MemoryItem.user_id == user.id)
        )
        or 0
    )
    return used, limit


async def _over_limit(db: AsyncSession, user: SyncUser) -> bool:
    used, limit = await memory_quota_state(db, user)
    return limit is not None and used >= limit


async def memory_quota_response(db: AsyncSession, user: CurrentUser) -> JSONResponse | None:
    used, limit = await memory_quota_state(db, user)
    if limit is None or used < limit:
        return None
    body = error_body("MEMORY_LIMIT_EXCEEDED", "memory limit exceeded (memory sync)")
    body["error"]["detail"] = {"used": used, "limit": limit, "plan": user.plan}
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content=body)


async def load_source_memory(
    db: AsyncSession, user_id: int, source_type: str, source_id: int | str
) -> MemoryItem | None:
    return await db.scalar(
        select(MemoryItem).where(
            MemoryItem.user_id == user_id,
            MemoryItem.source_type == source_type,
            MemoryItem.source_id == str(source_id),
        )
    )


async def _enqueue_memory_index(db: AsyncSession, user: SyncUser, item: MemoryItem) -> None:
    await _enqueue_job(
        db,
        user,
        MEMORY_INDEX_KIND,
        {
            "memoryId": item.id,
            "revision": item.latest_revision,
            "contentHash": item.content_hash,
        },
        prompt_version=MEMORY_INDEX_PROMPT_VERSION,
    )


async def upsert_source_memory(
    db: AsyncSession,
    user: SyncUser,
    *,
    kind: str,
    subject: str | None,
    source_type: str,
    source_id: int | str,
    title: str,
    content: str,
    metadata: dict | None,
    on_over_limit: OverLimitPolicy = "raise",
) -> MemoryItem | None:
    """业务条目（数学笔记/作文素材）写穿记忆库：同事务创建或更新对应 MemoryItem。

    防重依赖 MemoryItem 的 (user_id, source_type, source_id) 唯一约束；
    更新走新 revision + 重新入队 memory.index，失败不破坏旧 active_revision。
    调用方负责 commit。

    on_over_limit 只约束「新建条目」；已存在条目的更新（revision bump）不算新增：
    - "raise"（默认）：新建时配额已满 → 409。个人/数学笔记硬限制主要由路由层
      预检（memory_quota_response）承担，这里是同事务内的兜底门。
    - "skip"：新建时配额已满 → 不创建条目、不抛错，记一条 info 日志后返回 None。
      素材路径专用：素材照常保存，同步条目计入配额但不阻断素材创建。
    """
    await lock_memory_quota(db, user.id)
    item = await load_source_memory(db, user.id, source_type, source_id)
    if item is None and await _over_limit(db, user):
        if on_over_limit == "skip":
            logger.info(
                "memory_sync_skipped_over_limit",
                extra={"user_id": user.id, "source": source_type},
            )
            return None
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="MEMORY_LIMIT_EXCEEDED"
        )
    if item is None:
        item = MemoryItem(
            user_id=user.id,
            kind=kind,
            subject=subject,
            title=title,
            content=content,
            meta=sanitize_metadata(metadata) if metadata else None,
            source_type=source_type,
            source_id=str(source_id),
            status="pending",
            content_hash=content_hash_for(content),
            latest_revision=1,
        )
        db.add(item)
    else:
        item.kind = kind
        item.subject = subject
        item.title = title
        item.content = content
        item.meta = sanitize_metadata(metadata) if metadata else None
        item.content_hash = content_hash_for(content)
        item.latest_revision += 1
        item.status = "pending"
    await db.flush()
    await _enqueue_memory_index(db, user, item)
    return item


async def delete_source_memory(
    db: AsyncSession, user_id: int, source_type: str, source_id: int | str
) -> None:
    item = await load_source_memory(db, user_id, source_type, source_id)
    if item is None:
        return
    await db.execute(delete(MemoryChunk).where(MemoryChunk.memory_id == item.id))
    await db.delete(item)


def material_memory_metadata(material: WritingMaterial) -> dict:
    metadata = {
        "themes": material.themes or [],
        "angles": material.angles or [],
        "verification": material.verification,
    }
    if material.origin == "web" and material.source:
        metadata["source"] = material.source
    return metadata


async def sync_material_memory(
    db: AsyncSession,
    user: SyncUser,
    material: WritingMaterial,
    *,
    on_over_limit: OverLimitPolicy = "skip",
) -> MemoryItem | None:
    """「素材 → 记忆条目」同步共享函数：routers/chinese 与 workers/chinese 共用。

    素材路径口径（2026-11-21 拍板）：同步条目计入配额但不阻断素材创建，
    故默认 skip——配额满时不新建条目、不抛错，素材照常落库。
    meta 含 themes/angles/verification（经 sanitize_metadata）。
    调用方负责 commit；memory.index 入队走 _enqueue_job，事务随调用方。
    """
    return await upsert_source_memory(
        db,
        user,
        kind="writing_material",
        subject="chinese",
        source_type=MATERIAL_SOURCE_TYPE,
        source_id=material.id,
        title=material.title,
        content=material.content,
        metadata=material_memory_metadata(material),
        on_over_limit=on_over_limit,
    )


async def refresh_material_memory_verification(
    db: AsyncSession, user_id: int, material: WritingMaterial
) -> None:
    """material_verify 落库后刷新同步条目 meta 的 verification。

    取舍：verification 是纯元数据，content 未变。走 sync_material_memory 整条重刷
    会 bump revision 并重新入队 memory.index（重分块 + 重 embedding），成本与收益
    不成比例；此处只原地更新 meta.verification，不 bump revision、不重排队。
    条目不存在（超限 skip / 历史遗留）时静默返回。
    """
    item = await load_source_memory(db, user_id, MATERIAL_SOURCE_TYPE, material.id)
    if item is None:
        return
    meta = dict(item.meta or {})
    meta["verification"] = material.verification
    item.meta = sanitize_metadata(meta)
