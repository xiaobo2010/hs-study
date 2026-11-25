from __future__ import annotations

import asyncio
import math

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.memory_config import memory_settings
from app.models import MemoryChunk, MemoryItem

MAX_GRAPH_CHUNKS_PER_MEMORY = 4


def _valid_vector(value: object, dim: int) -> list[float] | None:
    if not isinstance(value, (list, tuple)) or len(value) != dim:
        return None
    values: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            return None
        number = float(item)
        if not math.isfinite(number):
            return None
        values.append(number)
    norm_sq = math.sumprod(values, values)
    if not math.isfinite(norm_sq) or norm_sq <= 0.0:
        return None
    norm = math.sqrt(norm_sq)
    return [number / norm for number in values]


def _centroid(vectors: list[list[float]]) -> list[float] | None:
    if not vectors:
        return None
    dim = len(vectors[0])
    total = [0.0] * dim
    for vector in vectors:
        for index, value in enumerate(vector):
            total[index] += value
    norm_sq = math.sumprod(total, total)
    if not math.isfinite(norm_sq) or norm_sq <= 0.0:
        return None
    norm = math.sqrt(norm_sq)
    return [value / norm for value in total]


def _build_edges(
    centroids: dict[int, list[float]], neighbors: int, min_similarity: float
) -> list[dict]:
    ids = sorted(centroids)
    picks: dict[int, list[tuple[float, int]]] = {memory_id: [] for memory_id in ids}
    for position, source in enumerate(ids):
        source_vector = centroids[source]
        for target in ids[position + 1 :]:
            similarity = math.sumprod(source_vector, centroids[target])
            similarity = max(-1.0, min(1.0, similarity))
            if similarity < min_similarity:
                continue
            picks[source].append((similarity, target))
            picks[target].append((similarity, source))
    best: dict[tuple[int, int], float] = {}
    for memory_id, rows in picks.items():
        rows.sort(key=lambda row: (-row[0], row[1]))
        for similarity, other in rows[:neighbors]:
            key = (memory_id, other) if memory_id < other else (other, memory_id)
            current = best.get(key)
            if current is None or similarity > current:
                best[key] = similarity
    return [
        {"source": source, "target": target, "similarity": round(similarity, 6)}
        for (source, target), similarity in sorted(best.items())
    ]


async def build_memory_graph(
    db: AsyncSession,
    user_id: int,
    *,
    kind: str | None = None,
    subject: str | None = None,
    limit: int = 120,
    min_similarity: float = 0.65,
    neighbors: int = 3,
) -> dict:
    settings = memory_settings()
    model_id = settings.embeddings_model
    dim = settings.embedding_dim

    filters = [MemoryItem.user_id == user_id]
    if kind is not None:
        filters.append(MemoryItem.kind == kind)
    if subject is not None:
        filters.append(MemoryItem.subject == subject)

    total = int(
        await db.scalar(select(func.count()).select_from(MemoryItem).where(*filters)) or 0
    )
    items = (
        await db.execute(
            select(MemoryItem)
            .where(*filters)
            .order_by(MemoryItem.updated_at.desc(), MemoryItem.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    memory_ids = [item.id for item in items]

    vectors_by_memory: dict[int, list[list[float]]] = {memory_id: [] for memory_id in memory_ids}
    if memory_ids:
        rows = (
            await db.execute(
                select(MemoryChunk.memory_id, MemoryChunk.embedding)
                .join(MemoryItem, MemoryItem.id == MemoryChunk.memory_id)
                .where(
                    MemoryChunk.memory_id.in_(memory_ids),
                    MemoryChunk.user_id == user_id,
                    MemoryItem.user_id == user_id,
                    MemoryChunk.revision == MemoryItem.active_revision,
                    MemoryChunk.embedding_model == model_id,
                    MemoryChunk.embedding.isnot(None),
                    MemoryChunk.chunk_index >= 0,
                    MemoryChunk.chunk_index < MAX_GRAPH_CHUNKS_PER_MEMORY,
                )
                .order_by(MemoryChunk.memory_id, MemoryChunk.chunk_index)
                .limit(len(memory_ids) * MAX_GRAPH_CHUNKS_PER_MEMORY)
            )
        ).all()
        for memory_id, embedding in rows:
            vector = _valid_vector(embedding, dim)
            if vector is not None:
                vectors_by_memory[memory_id].append(vector)

    centroids: dict[int, list[float]] = {}
    for memory_id, vectors in vectors_by_memory.items():
        centroid = _centroid(vectors)
        if centroid is not None:
            centroids[memory_id] = centroid

    edges = await asyncio.to_thread(_build_edges, centroids, neighbors, min_similarity)

    return {
        "nodes": [
            {
                "id": item.id,
                "title": item.title,
                "kind": item.kind,
                "subject": item.subject,
                "status": item.status,
                "updated_at": item.updated_at,
                "indexed": item.id in centroids,
            }
            for item in items
        ],
        "edges": edges,
        "total": total,
        "truncated": total > len(items),
        "embedding_model": model_id,
        "min_similarity": min_similarity,
    }
