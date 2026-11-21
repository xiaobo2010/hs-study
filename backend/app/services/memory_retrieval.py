from __future__ import annotations

import logging
import math
import time

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.memory_config import memory_settings
from app.ai.memory_providers import MemoryProviderClient, MemoryProviderError
from app.models.memory import MEMORY_KINDS, MEMORY_SUBJECTS, MemoryChunk, MemoryItem

_logger = logging.getLogger(__name__)

MAX_QUERY_CHARS = 500
DENSE_TOP_K = 40
RERANK_CANDIDATES = 20
MAX_CHUNKS_PER_MEMORY = 2
DEFAULT_TOP_K = 5


class RetrievalError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 422):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _default_client() -> MemoryProviderClient:
    return MemoryProviderClient()


_provider_client = _default_client


def set_provider_client(factory) -> None:
    """测试与降级注入点；生产保持默认 MemoryProviderClient。"""
    global _provider_client
    _provider_client = factory


def _cosine(a: list[float], b: list[float]) -> float:
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for x, y in zip(a, b):
        dot += x * y
        norm_a += x * x
        norm_b += y * y
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / math.sqrt(norm_a * norm_b)


def _validate_query(query: str) -> str:
    query = (query or "").strip()
    if not query:
        raise RetrievalError("MEM_QUERY_EMPTY", "query must not be empty")
    if len(query) > MAX_QUERY_CHARS:
        raise RetrievalError(
            "MEM_QUERY_TOO_LONG", f"query exceeds {MAX_QUERY_CHARS} characters"
        )
    return query


def _validate_filters(filters: dict | None) -> dict:
    filters = filters or {}
    unknown = set(filters) - {"kind", "subject"}
    if unknown:
        raise RetrievalError(
            "MEM_BAD_FILTER", f"filters not allowed: {sorted(unknown)}"
        )
    kind = filters.get("kind")
    if kind is not None and kind not in MEMORY_KINDS:
        raise RetrievalError("MEM_BAD_FILTER_KIND", f"unknown kind: {kind}")
    subject = filters.get("subject")
    if subject is not None and subject not in MEMORY_SUBJECTS:
        raise RetrievalError("MEM_BAD_FILTER_SUBJECT", f"unknown subject: {subject}")
    return {key: value for key, value in filters.items() if value is not None}


def _dialect_name(db: AsyncSession) -> str:
    bind = db.bind
    if bind is None:
        return ""
    return bind.dialect.name


def _candidate_filters(stmt, user_id: int, model_id: str, filters: dict):
    """候选集强制过滤：用户隔离 + active revision + 同一 embedding 模型。"""
    stmt = stmt.where(
        MemoryChunk.user_id == user_id,
        MemoryChunk.embedding_model == model_id,
        MemoryChunk.revision == MemoryItem.active_revision,
        MemoryChunk.embedding.isnot(None),
    )
    if "kind" in filters:
        stmt = stmt.where(MemoryItem.kind == filters["kind"])
    if "subject" in filters:
        stmt = stmt.where(MemoryItem.subject == filters["subject"])
    return stmt


def _candidate_join(stmt):
    return stmt.join(MemoryItem, MemoryItem.id == MemoryChunk.memory_id)


async def _count_candidates(
    db: AsyncSession, user_id: int, model_id: str, filters: dict
) -> int:
    stmt = _candidate_filters(
        _candidate_join(select(func.count()).select_from(MemoryChunk)),
        user_id,
        model_id,
        filters,
    )
    return int(await db.scalar(stmt) or 0)


async def _active_candidates(
    db: AsyncSession, user_id: int, model_id: str, filters: dict
) -> list[tuple[float, MemoryChunk, MemoryItem]]:
    stmt = _candidate_filters(
        _candidate_join(select(MemoryChunk, MemoryItem)),
        user_id,
        model_id,
        filters,
    )
    rows = (await db.execute(stmt)).all()
    return [(0.0, chunk, item) for chunk, item in rows]


async def _pg_dense_candidates(
    db: AsyncSession,
    user_id: int,
    model_id: str,
    filters: dict,
    query_vector: list[float],
) -> list[tuple[float, MemoryChunk, MemoryItem]]:
    """PG 方言：pgvector cosine 距离 `<=>` 下推，ORDER BY 距离 LIMIT Top-K。

    向量字面量经参数绑定传 text，SQL 内 `CAST(:query_vector AS vector)` 显式转型，
    避免 asyncpg 未知类型编解码问题；过滤条件与 SQLite 路径完全一致。
    """
    vector_literal = "[" + ",".join(repr(float(v)) for v in query_vector) + "]"
    distance = text("memory_chunks.embedding <=> CAST(:query_vector AS vector)")
    stmt = _candidate_filters(
        _candidate_join(select(MemoryChunk, MemoryItem)),
        user_id,
        model_id,
        filters,
    ).order_by(distance, MemoryChunk.id).limit(DENSE_TOP_K)
    rows = (await db.execute(stmt, {"query_vector": vector_literal})).all()
    return [(0.0, chunk, item) for chunk, item in rows]


async def _embed_query(query: str) -> list[float]:
    try:
        query_vector = (await _provider_client().embed_texts([query]))[0]
    except MemoryProviderError as exc:
        status_code = 504 if exc.code == "MEM_UPSTREAM_TIMEOUT" else 503
        raise RetrievalError(
            "MEM_QUERY_EMBEDDING_FAILED", exc.code, status_code
        ) from None
    if not isinstance(query_vector, list) or len(query_vector) != memory_settings().embedding_dim:
        raise RetrievalError(
            "MEM_QUERY_EMBEDDING_FAILED", "invalid query embedding", 503
        )
    return query_vector


async def search_memory(
    db: AsyncSession,
    user_id: int,
    query: str,
    filters: dict | None = None,
    top_k: int = DEFAULT_TOP_K,
) -> dict:
    """用户内 Dense 召回 + Rerank 精排。

    方言分支：
    - PostgreSQL：先廉价计数判断空语料（空语料不外呼 embed），
      再用 pgvector `<=>` 余弦距离下推排序取 Top 40；
    - SQLite（及未知方言）：候选集全量拉取后内存 cosine 排序。
    两条路径过滤、降级与错误语义完全一致；dense 分数统一本地复算，
    保证跨方言数值口径一致。
    """
    started = time.monotonic()
    query = _validate_query(query)
    filters = _validate_filters(filters)
    if not 1 <= top_k <= 10:
        raise RetrievalError("MEM_BAD_TOP_K", "topK must be between 1 and 10")

    model_id = memory_settings().embeddings_model
    pg_pushdown = _dialect_name(db) == "postgresql"
    if pg_pushdown:
        if await _count_candidates(db, user_id, model_id, filters) == 0:
            return _build([], {"degraded": False, "took_ms": _elapsed_ms(started), "candidates": 0})
        query_vector = await _embed_query(query)
        rows = await _pg_dense_candidates(db, user_id, model_id, filters, query_vector)
    else:
        rows = await _active_candidates(db, user_id, model_id, filters)
        if not rows:
            return _build([], {"degraded": False, "took_ms": _elapsed_ms(started), "candidates": 0})
        query_vector = await _embed_query(query)

    scored: list[tuple[float, MemoryChunk, MemoryItem]] = []
    for _score, chunk, item in rows:
        vector = chunk.embedding
        # 防御：维度异常的候选跳过，不做跨维度比较
        if not isinstance(vector, list) or len(vector) != len(query_vector):
            continue
        scored.append((_cosine(query_vector, vector), chunk, item))
    if pg_pushdown:
        # SQL 已按 cosine 距离排序并 LIMIT Top 40，本地复算只补分数
        dense_top = scored
    else:
        scored.sort(key=lambda row: row[0], reverse=True)
        dense_top = scored[:DENSE_TOP_K]

    # 条目级多样性去重：同一 memory 最多 MAX_CHUNKS_PER_MEMORY 个 chunk 进精排
    per_memory: dict[int, int] = {}
    candidates: list[tuple[float, MemoryChunk, MemoryItem]] = []
    for score, chunk, item in dense_top:
        if per_memory.get(item.id, 0) >= MAX_CHUNKS_PER_MEMORY:
            continue
        per_memory[item.id] = per_memory.get(item.id, 0) + 1
        candidates.append((score, chunk, item))
        if len(candidates) >= RERANK_CANDIDATES:
            break

    degraded = False
    final: list[tuple[float, MemoryChunk, MemoryItem, float | None]] = []
    if candidates:
        try:
            ranked = await _provider_client().rerank(
                query, [chunk.content for _score, chunk, _item in candidates], top_n=top_k
            )
        except MemoryProviderError:
            degraded = True
            final = [(score, chunk, item, None) for score, chunk, item in candidates[:top_k]]
        else:
            for index, rerank_score in ranked:
                if not 0 <= index < len(candidates):
                    continue
                score, chunk, item = candidates[index]
                final.append((score, chunk, item, rerank_score))
    else:
        candidates = []

    meta = {
        "degraded": degraded,
        "degraded_reason": "rerank_unavailable" if degraded else None,
        "took_ms": _elapsed_ms(started),
        "candidates": len(candidates),
    }
    results = [
        {
            "memory_id": item.id,
            "chunk_id": chunk.id,
            "snippet": chunk.content,
            "source": _source_view(item),
            "metadata": item.meta,
            "dense_score": score,
            "rerank_score": rerank_score,
            "model": model_id,
            "degraded": degraded,
        }
        for score, chunk, item, rerank_score in final
    ]
    _logger.info(
        "memory search user_id=%s candidates=%s top_k=%s took_ms=%s degraded=%s",
        user_id,
        len(candidates),
        top_k,
        meta["took_ms"],
        degraded,
    )
    return _build(results, meta)


async def search_memory_context(
    db: AsyncSession,
    user_id: int,
    query: str,
    filters: dict | None = None,
    top_k: int = DEFAULT_TOP_K,
) -> dict:
    """内部检索入口：Coach/作文/数学服务复用。

    db session 由调用方传入（与项目 deps 注入风格一致，便于共享事务边界），
    返回结构与 HTTP 端点一致：{"results": [...], "meta": {...}}。
    """
    return await search_memory(db, user_id, query, filters, top_k)


def _build(results: list[dict], meta: dict) -> dict:
    meta.setdefault("degraded", False)
    meta.setdefault("degraded_reason", None)
    meta.setdefault("took_ms", 0)
    meta.setdefault("candidates", 0)
    return {"results": results, "meta": meta}


def _source_view(item: MemoryItem) -> dict | None:
    if item.source_type is None and item.source_id is None:
        return None
    return {"source_type": item.source_type, "source_id": item.source_id}


def _elapsed_ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)
