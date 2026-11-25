from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import billing
from app.core.config import settings
from app.core.deps import CurrentUser, apply_cursor, apply_user_scope, get_current_user
from app.core.errors import error_body
from app.core.memory_quota import limit_for, lock_memory_quota
from app.db.engine import get_db
from app.models import MemoryChunk, MemoryItem
from app.models.memory import MEMORY_KINDS, MEMORY_STATUSES, sanitize_metadata
from app.routers.jobs import _enqueue_job
from app.schemas.memory import (
    MemoryCreate,
    MemoryDetailOut,
    MemoryGraphOut,
    MemoryKind,
    MemoryOut,
    MemoryQuotaOut,
    MemoryRetryAccepted,
    MemorySearchRequest,
    MemorySearchResponse,
    MemorySubject,
    MemoryUpdate,
    to_memory_out,
)
from app.services.memory_chunking import ChunkingError, chunk_memory, normalize_content
from app.services.memory_graph import build_memory_graph
from app.services.memory_retrieval import RetrievalError, search_memory

router = APIRouter(prefix="/memories", tags=["memory"])

MEMORY_INDEX_KIND = "memory.index"
MEMORY_INDEX_PROMPT_VERSION = "memory-index-v1"
_KINDS = set(MEMORY_KINDS)
_STATUSES = set(MEMORY_STATUSES)


class MemoryLimitError(Exception):
    def __init__(self, used: int, limit: int, plan: str):
        self.used = used
        self.limit = limit
        self.plan = plan


def _memory_response(item: MemoryItem, chunk_count: int | None = None) -> MemoryOut:
    return to_memory_out(item, chunk_count)


def _limit_error_response(used: int, limit: int, plan: str) -> JSONResponse:
    body = error_body("MEMORY_LIMIT_EXCEEDED", "memory limit exceeded")
    body["error"]["detail"] = {"used": used, "limit": limit, "plan": plan}
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content=body)


def _rate_limited_response() -> JSONResponse:
    # 限流语义：拒绝（429）而非降级；滑动窗口计数复用 billing 限流存储
    return JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content=error_body("MEMORY_RATE_LIMITED", "rate limited"),
    )


def _validate_metadata(metadata: dict | None) -> dict | None:
    if metadata is None:
        return None
    try:
        return sanitize_metadata(metadata)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"memory_metadata_invalid: {exc}",
        ) from None


async def _count_items(db: AsyncSession, user_id: int) -> int:
    used = await db.scalar(
        select(func.count()).select_from(MemoryItem).where(MemoryItem.user_id == user_id)
    )
    return int(used or 0)


async def _load_item(
    db: AsyncSession, user: CurrentUser, memory_id: int
) -> MemoryItem:
    stmt = apply_user_scope(select(MemoryItem), MemoryItem, user).where(MemoryItem.id == memory_id)
    item = (await db.execute(stmt)).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="memory_not_found")
    return item


def _content_hash(content: str) -> str:
    return hashlib.sha256(normalize_content(content).encode("utf-8")).hexdigest()


def _precheck_chunks(kind: str, title: str, content: str, subject, metadata) -> None:
    try:
        chunk_memory(
            kind=kind, title=title, content=content, subject=subject, metadata=metadata
        )
    except ChunkingError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.code
        ) from None


@router.post("", response_model=MemoryOut, status_code=status.HTTP_201_CREATED)
async def create_memory(
    payload: MemoryCreate,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemoryOut:
    _precheck_chunks(
        payload.kind, payload.title, payload.content, payload.subject, payload.metadata
    )
    metadata = _validate_metadata(payload.metadata)

    # 同一事务：容量检查 + 条目插入 + 索引 Job 入队
    limit = limit_for(user.plan)
    if limit is not None:
        await lock_memory_quota(db, user.id)
        used = await _count_items(db, user.id)
        if used >= limit:
            return _limit_error_response(used, limit, user.plan)

    item = MemoryItem(
        user_id=user.id,
        kind=payload.kind,
        subject=payload.subject,
        title=payload.title,
        content=payload.content,
        meta=metadata,
        source_type=payload.source_type,
        source_id=payload.source_id,
        status="pending",
        content_hash=_content_hash(payload.content),
        latest_revision=1,
    )
    db.add(item)
    await db.flush()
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
    await db.commit()
    await db.refresh(item)
    return _memory_response(item)


@router.get("", response_model=list[MemoryOut])
async def list_memories(
    kind: str | None = Query(default=None),
    subject: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MemoryOut]:
    if kind is not None and kind not in _KINDS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="memory_bad_kind")
    if status_filter is not None and status_filter not in _STATUSES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="memory_bad_status")
    stmt = apply_user_scope(select(MemoryItem), MemoryItem, user)
    if kind is not None:
        stmt = stmt.where(MemoryItem.kind == kind)
    if subject is not None:
        stmt = stmt.where(MemoryItem.subject == subject)
    if status_filter is not None:
        stmt = stmt.where(MemoryItem.status == status_filter)
    stmt = apply_cursor(stmt, MemoryItem, cursor, limit)
    items = (await db.execute(stmt)).scalars().all()
    return [_memory_response(item) for item in items]


@router.get("/quota", response_model=MemoryQuotaOut)
async def read_memory_quota(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemoryQuotaOut:
    used = await _count_items(db, user.id)
    limit = limit_for(user.plan)
    remaining = None if limit is None else max(limit - used, 0)
    can_create = limit is None or used < limit
    return MemoryQuotaOut(
        plan=user.plan, used=used, limit=limit, remaining=remaining, can_create=can_create
    )


@router.post("/search", response_model=MemorySearchResponse)
async def search_memories(
    payload: MemorySearchRequest,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemorySearchResponse:
    # 每用户检索限速：超限直接 429，不静默降级
    if not await billing.rate_limited(
        f"memory_search:{user.id}", settings.memory_search_rate_per_minute
    ):
        return _rate_limited_response()
    # 白名单 filter（kind/subject Literal）由 pydantic 校验；不拼任意 metadata 进 SQL
    filters = payload.filters.model_dump(exclude_none=True) if payload.filters else {}
    try:
        result = await search_memory(db, user.id, payload.query, filters, payload.top_k)
    except RetrievalError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.code) from None
    return MemorySearchResponse(**result)


@router.get("/graph", response_model=MemoryGraphOut)
async def read_memory_graph(
    kind: MemoryKind | None = Query(default=None),
    subject: MemorySubject | None = Query(default=None),
    limit: int = Query(default=120, ge=1, le=150),
    min_similarity: float = Query(
        default=0.65, ge=0.0, le=1.0, allow_inf_nan=False, alias="minSimilarity"
    ),
    neighbors: int = Query(default=3, ge=1, le=8),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemoryGraphOut:
    if not await billing.rate_limited(
        f"memory_graph:{user.id}", settings.memory_search_rate_per_minute
    ):
        return _rate_limited_response()
    graph = await build_memory_graph(
        db,
        user.id,
        kind=kind,
        subject=subject,
        limit=limit,
        min_similarity=min_similarity,
        neighbors=neighbors,
    )
    return MemoryGraphOut(**graph)


@router.get("/{memory_id}", response_model=MemoryDetailOut)
async def read_memory(
    memory_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemoryDetailOut:
    item = await _load_item(db, user, memory_id)
    chunk_count = await db.scalar(
        select(func.count())
        .select_from(MemoryChunk)
        .where(MemoryChunk.memory_id == item.id, MemoryChunk.revision == item.active_revision)
    )
    item.last_accessed_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(item)
    return _memory_response(item, chunk_count=int(chunk_count or 0))


@router.patch("/{memory_id}", response_model=MemoryOut)
async def update_memory(
    memory_id: int,
    payload: MemoryUpdate,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemoryOut:
    item = await _load_item(db, user, memory_id)

    updated = {field: value for field, value in payload.model_dump().items() if value is not None}
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="memory_empty_update"
        )

    content_changed = "content" in updated and updated["content"] != item.content
    if content_changed:
        _precheck_chunks(
            item.kind,
            updated.get("title", item.title),
            updated["content"],
            updated.get("subject", item.subject),
            updated.get("metadata", item.meta),
        )

    if "metadata" in updated:
        item.meta = _validate_metadata(updated["metadata"])
    if "title" in updated:
        item.title = updated["title"]
    if "subject" in updated:
        item.subject = updated["subject"]
    if content_changed:
        item.content = updated["content"]
        item.content_hash = _content_hash(updated["content"])
        item.latest_revision += 1
        item.status = "pending"
        await db.flush()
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
    await db.commit()
    await db.refresh(item)
    return _memory_response(item)


@router.delete("/{memory_id}", response_model=None, status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    item = await _load_item(db, user, memory_id)
    await db.execute(delete(MemoryChunk).where(MemoryChunk.memory_id == item.id))
    await db.delete(item)
    await db.commit()


@router.post("/{memory_id}/retry", response_model=MemoryRetryAccepted)
async def retry_memory(
    memory_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemoryRetryAccepted:
    item = await _load_item(db, user, memory_id)
    if item.status != "failed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="memory_not_failed"
        )
    item.status = "pending"
    await db.flush()
    job = await _enqueue_job(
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
    await db.commit()
    await db.refresh(item)
    return MemoryRetryAccepted(job_id=job.id, status=item.status, memory_id=item.id)
