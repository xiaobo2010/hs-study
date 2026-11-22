from __future__ import annotations

import logging
import math
import time
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.memory_config import MemorySettings, memory_settings
from app.ai.memory_providers import MemoryProviderClient, MemoryProviderError
from app.models import MemoryChunk, MemoryItem, WritingMaterial
from app.models.jobs import Job
from app.services.memory_chunking import ChunkingError, chunk_memory
from app.services.library import lock_resource_write
from app.workers import WorkerError, register

_logger = logging.getLogger(__name__)

PROMPT_VERSION = "memory-index-v1"


def _default_client() -> MemoryProviderClient:
    return MemoryProviderClient()


_provider_client = _default_client


def set_provider_client(factory) -> None:
    """测试与降级注入点；生产保持默认 MemoryProviderClient。"""
    global _provider_client
    _provider_client = factory


@register("memory.index")
async def index_memory(db: AsyncSession, job: Job) -> dict:
    params = job.params or {}
    memory_id = params.get("memoryId")
    revision = params.get("revision")
    content_hash = params.get("contentHash")
    if memory_id is None or revision is None:
        raise WorkerError("memory_job_params_invalid", "missing memoryId or revision")

    item = await db.get(MemoryItem, memory_id)
    if item is None:
        raise WorkerError("memory_not_found", f"memory {memory_id} missing")
    if item.user_id != job.user_id:
        raise WorkerError("memory_not_found", f"memory {memory_id} missing")
    source = (item.user_id, item.source_type, item.source_id)
    # 幂等：过期 Job（条目已更新到新版本）安全结束，不覆盖新版本
    if item.latest_revision != revision or item.content_hash != content_hash:
        return {"skipped": True, "reason": "stale_revision"}
    # 幂等：同 revision 已建成，重复 Job 安全结束
    if item.active_revision == revision:
        return {"skipped": True, "reason": "already_indexed"}

    started = time.monotonic()
    try:
        chunks = chunk_memory(
            kind=item.kind,
            title=item.title,
            content=item.content,
            subject=item.subject,
            metadata=item.meta,
        )
    except ChunkingError as exc:
        await _fail(db, item, revision, exc.code)
        raise WorkerError(exc.code, exc.message) from None

    settings: MemorySettings = memory_settings()
    try:
        vectors = await _provider_client().embed_texts([chunk.embed_input for chunk in chunks])
    except MemoryProviderError as exc:
        item = await _current_item(db, memory_id, revision, content_hash, source)
        if item is None:
            return {"skipped": True, "reason": "stale_revision"}
        await _fail(db, item, revision, exc.code)
        raise WorkerError(exc.code, exc.message) from None

    item = await _current_item(db, memory_id, revision, content_hash, source)
    if item is None:
        return {"skipped": True, "reason": "stale_revision"}
    if item.active_revision == revision:
        return {"skipped": True, "reason": "already_indexed"}

    invalid = _validate_vectors(vectors, len(chunks), settings.embedding_dim)
    if invalid is not None:
        await _fail(db, item, revision, "MEM_UPSTREAM_INVALID_RESPONSE")
        raise WorkerError(
            "MEM_UPSTREAM_INVALID_RESPONSE",
            f"invalid embeddings: {invalid}",
        ) from None

    # 本 revision 残留清理（重试场景），旧 active revision 的 chunks 不动
    await db.execute(
        delete(MemoryChunk).where(MemoryChunk.memory_id == item.id, MemoryChunk.revision == revision)
    )
    for chunk, vector in zip(chunks, vectors):
        db.add(
            MemoryChunk(
                memory_id=item.id,
                user_id=item.user_id,
                revision=revision,
                chunk_index=chunk.index,
                content=chunk.content,
                token_count=chunk.token_count,
                content_hash=chunk.content_hash,
                embedding=vector,
                embedding_model=settings.embeddings_model,
            )
        )
    item.active_revision = revision
    item.status = "active"
    item.last_error_code = None
    item.embedding_model = settings.embeddings_model
    await db.commit()
    elapsed = time.monotonic() - started
    _logger.info(
        "memory indexed user_id=%s memory_id=%s revision=%s chunks=%s model=%s elapsed=%.2fs",
        item.user_id,
        item.id,
        revision,
        len(chunks),
        settings.embeddings_model,
        elapsed,
    )
    return {"indexed": True, "memoryId": item.id, "revision": revision, "chunks": len(chunks)}


async def _current_item(db, memory_id, revision, content_hash, source):
    if source[1] == "writing_material":
        await lock_resource_write(db, WritingMaterial, 2)
        material = await db.scalar(select(WritingMaterial).where(
            WritingMaterial.id == int(source[2]), WritingMaterial.user_id == source[0],
        ).with_for_update().execution_options(populate_existing=True))
        if material is None or material.verification == "failed":
            return None
    item = await db.get(MemoryItem, memory_id, with_for_update=True, populate_existing=True)
    if item is None or (item.user_id, item.source_type, item.source_id) != source:
        return None
    if item.latest_revision != revision or item.content_hash != content_hash:
        return None
    return item


async def _fail(db: AsyncSession, item: MemoryItem, revision: int, code: str) -> None:
    # 失败只清理本 revision 残留，绝不触碰旧 active revision
    await db.execute(
        delete(MemoryChunk).where(MemoryChunk.memory_id == item.id, MemoryChunk.revision == revision)
    )
    item.status = "failed"
    item.last_error_code = code
    item.updated_at = datetime.now(timezone.utc)
    await db.commit()


def _validate_vectors(
    vectors: object, expected: int, dim: int
) -> str | None:
    if not isinstance(vectors, list) or len(vectors) != expected:
        return f"expected {expected} vectors, got {len(vectors) if isinstance(vectors, list) else 'non-list'}"
    for position, vector in enumerate(vectors):
        if not isinstance(vector, list) or len(vector) != dim:
            return f"vector {position} dimension mismatch, expected {dim}"
        for value in vector:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return f"vector {position} contains non-numeric value"
            if not math.isfinite(float(value)):
                return f"vector {position} contains non-finite value"
    return None
