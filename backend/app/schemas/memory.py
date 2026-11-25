from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import APIModel

MemoryKind = Literal["personal", "writing_material", "math_note"]
MemoryStatus = Literal["pending", "active", "failed"]
MemorySubject = Literal["chinese", "math", "english"]


class MemoryCreate(APIModel):
    kind: MemoryKind
    title: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1, max_length=20000)
    subject: MemorySubject | None = None
    metadata: dict | None = None
    source_type: str | None = Field(default=None, max_length=64)
    source_id: str | None = Field(default=None, max_length=64)


class MemoryUpdate(APIModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = Field(default=None, min_length=1, max_length=20000)
    subject: MemorySubject | None = None
    metadata: dict | None = None


class MemoryOut(APIModel):
    id: int
    kind: str
    subject: str | None
    title: str
    content: str
    metadata: dict | None
    source_type: str | None
    source_id: str | None
    status: str
    content_hash: str | None
    latest_revision: int
    active_revision: int | None
    embedding_model: str | None
    last_error_code: str | None
    created_at: datetime
    updated_at: datetime


class MemoryDetailOut(MemoryOut):
    chunk_count: int


class MemoryQuotaOut(APIModel):
    plan: str
    used: int
    limit: int | None
    remaining: int | None
    can_create: bool


class MemoryRetryAccepted(APIModel):
    job_id: int
    status: str
    memory_id: int


class MemorySearchFilters(APIModel):
    kind: MemoryKind | None = None
    subject: MemorySubject | None = None


class MemorySourceView(APIModel):
    source_type: str | None
    source_id: str | None


class MemorySearchRequest(APIModel):
    query: str = Field(min_length=1, max_length=500)
    filters: MemorySearchFilters | None = None
    top_k: int = Field(default=5, ge=1, le=10)


class MemorySearchResult(APIModel):
    memory_id: int
    chunk_id: int
    snippet: str
    source: MemorySourceView | None
    metadata: dict | None
    dense_score: float
    rerank_score: float | None
    model: str
    degraded: bool


class MemorySearchMeta(APIModel):
    degraded: bool
    degraded_reason: str | None = None
    took_ms: int
    candidates: int


class MemorySearchResponse(APIModel):
    results: list[MemorySearchResult]
    meta: MemorySearchMeta


class MemoryGraphNode(APIModel):
    id: int
    title: str
    kind: str
    subject: str | None
    status: str
    updated_at: datetime
    indexed: bool


class MemoryGraphEdge(APIModel):
    source: int
    target: int
    similarity: float


class MemoryGraphOut(APIModel):
    nodes: list[MemoryGraphNode]
    edges: list[MemoryGraphEdge]
    total: int
    truncated: bool
    embedding_model: str
    min_similarity: float


def to_memory_out(item, chunk_count: int | None = None):
    values = {
        "id": item.id,
        "kind": item.kind,
        "subject": item.subject,
        "title": item.title,
        "content": item.content,
        "metadata": item.meta,
        "source_type": item.source_type,
        "source_id": item.source_id,
        "status": item.status,
        "content_hash": item.content_hash,
        "latest_revision": item.latest_revision,
        "active_revision": item.active_revision,
        "embedding_model": item.embedding_model,
        "last_error_code": item.last_error_code,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }
    if chunk_count is not None:
        return MemoryDetailOut(chunk_count=chunk_count, **values)
    return MemoryOut(**values)
