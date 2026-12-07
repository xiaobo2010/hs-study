from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage_quota
from app.core.deps import CurrentUser
from app.models import ContentItem, WritingMaterial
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


class MaterialCardNotFound(Exception):
    """card_id 在有效公开目录中不存在（未知卡、下架卡或审核未通过卡）。"""


class MaterialCardInvalid(Exception):
    """公开卡快照缺关键字段或超长，无法落库（服务端数据问题）。"""


class MaterialCollectConflict(Exception):
    """多条旧副本与同一张卡正文完全一致且都有来源证据，无法自动认领。"""

    def __init__(self, candidate_ids: list[int]):
        self.candidate_ids = candidate_ids
        super().__init__("material_legacy_conflict")


# 公开素材卡 payload.type -> 个人素材 kind（与前端 materialCards.ts 的 WENSHU_KIND 一致）。
CARD_KIND_MAP = {"person": "person", "quote": "quote", "event": "event"}
CARD_KIND_FALLBACK = "expression"
MAX_KIND_LEN = 32
MAX_TITLE_LEN = 255
MAX_CONTENT_LEN = 100_000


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


async def find_public_card(db: AsyncSession, card_id: str) -> ContentItem | None:
    """按 card_id 查有效公开目录（subject=chinese/kind=material/collection=materials/非 failed）。

    card_id 对应公开卡 payload.id；按 id 升序取第一张，避免重复导入时抖动。
    """
    key = (card_id or "").strip()
    if not key:
        return None
    items = (
        await db.scalars(
            select(ContentItem)
            .where(
                ContentItem.subject == "chinese",
                ContentItem.kind == "material",
                ContentItem.stem["collection"].as_string() == "materials",
                ContentItem.verification_status != "failed",
            )
            .order_by(ContentItem.id)
        )
    ).all()
    for item in items:
        stem = item.stem if isinstance(item.stem, dict) else {}
        payload = stem.get("payload")
        if not isinstance(payload, dict):
            continue
        raw = payload.get("id")
        if raw is not None and str(raw) == key:
            return item
    return None


def card_snapshot_fields(payload: dict) -> tuple[str, str, str, list[str], str | None]:
    """从公开卡 payload 构建服务端快照（kind/标题/正文/主题/来源）。

    正文格式与旧版收藏一致：text，quote 非空时追加「金句：」行，保证
    已有复制数据的精确匹配不受影响。kind/标题/正文非空且长度与 DB 对齐，
    否则抛 MaterialCardInvalid（422）。
    """
    raw_type = payload.get("type")
    kind = CARD_KIND_MAP.get(raw_type if isinstance(raw_type, str) else "", CARD_KIND_FALLBACK)
    title = payload.get("title") if isinstance(payload.get("title"), str) else ""
    text = payload.get("text") if isinstance(payload.get("text"), str) else ""
    quote = payload.get("quote") if isinstance(payload.get("quote"), str) else ""
    raw_themes = payload.get("themes")
    themes = [str(item) for item in raw_themes if isinstance(item, str)] if isinstance(raw_themes, list) else []
    raw_source = payload.get("source")
    source = raw_source if isinstance(raw_source, str) and raw_source.strip() else None
    content = f"{text}\n金句：「{quote.strip()}」" if quote.strip() else text
    if not kind.strip() or len(kind) > MAX_KIND_LEN:
        raise MaterialCardInvalid
    if not title.strip() or len(title) > MAX_TITLE_LEN:
        raise MaterialCardInvalid
    if not content.strip() or len(content) > MAX_CONTENT_LEN:
        raise MaterialCardInvalid
    return kind, title, content, themes, source


async def find_legacy_copy(
    db: AsyncSession, user_id: int, payload: MaterialCollectIn
) -> WritingMaterial | None:
    """找可认领的旧副本（仅自动认领有来源证据的正文精确匹配）。

    - 快照本身无来源证据（source 为空）：不自动认领，直接返回 None。
    - 候选须同时满足：同 user、无来源键、活跃（非 failed 且未取消收藏）、
      标题/类型/正文精确一致、且自身来源非空（排除无来源的独立笔记）。
    - 恰好一条：认领；多条：先用来源精确相等收窄到一条，仍歧义则抛
      MaterialCollectConflict，由前端展示明确冲突。
    """
    evidence = (payload.source or "").strip()
    if not evidence:
        return None
    rows = (
        await db.scalars(
            select(WritingMaterial).where(
                WritingMaterial.user_id == user_id,
                WritingMaterial.wenshu_card_id.is_(None),
                WritingMaterial.verification != "failed",
                WritingMaterial.uncollected_at.is_(None),
                WritingMaterial.title == payload.title,
                WritingMaterial.kind == payload.kind,
                WritingMaterial.content == payload.content,
                WritingMaterial.source.is_not(None),
                WritingMaterial.source != "",
            )
            .order_by(WritingMaterial.id)
        )
    ).all()
    if not rows:
        return None
    if len(rows) == 1:
        return rows[0]
    scoped = [row for row in rows if (row.source or "").strip() == evidence]
    if len(scoped) == 1:
        return scoped[0]
    raise MaterialCollectConflict([row.id for row in (scoped or rows)])


async def collect_card(
    db: AsyncSession, user: CurrentUser, payload: MaterialCollectIn
) -> WritingMaterial:
    """幂等收藏一张公开素材卡。

    - 卡有效性以服务端公开目录为准：未知/下架/审核未通过的 card_id 直接 404，
      不再信任客户端自报；kind/标题/正文/主题/来源一律取服务端快照。
    - 已收藏：直接返回原素材，不覆盖用户后来的编辑。
    - 已下架（failed）：仅能由审核恢复；普通收藏直接返回原行，不恢复、
      不同步记忆、不改 verification。
    - 已取消收藏（非 failed）：清除 uncollected_at 后恢复，并同步记忆。
    - 旧副本：仅有来源证据的正文精确匹配才补上来源键复用；歧义抛冲突。
    - 新收藏：按服务端快照落一条个人素材，并同步记忆条目。
    """
    await lock_resource_write(db, WritingMaterial, user.id)

    card = await find_public_card(db, payload.card_id)
    if card is None:
        raise MaterialCardNotFound
    stem = card.stem if isinstance(card.stem, dict) else {}
    card_payload = stem.get("payload")
    if not isinstance(card_payload, dict):
        raise MaterialCardInvalid
    kind, title, content, themes, source = card_snapshot_fields(card_payload)
    payload = payload.model_copy(
        update={"kind": kind, "title": title, "content": content, "themes": themes, "source": source}
    )

    existing = await find_collected_material(db, user.id, payload.card_id)
    if existing is not None:
        if existing.verification == "failed":
            return existing
        if existing.uncollected_at is not None:
            existing.uncollected_at = None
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
