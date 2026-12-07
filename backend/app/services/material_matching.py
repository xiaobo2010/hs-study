from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.memory_config import memory_settings
from app.ai.memory_providers import MemoryProviderError
from app.models import ContentItem, MemoryChunk, MemoryItem, WritingMaterial
from app.models.reference import ReferenceChunk, ReferenceDocument
from app.services.memory_retrieval import RetrievalError, search_memory
from app.services.reference_retrieval import WENSHU_CARDS_BATCH, search_references

_logger = logging.getLogger(__name__)

Scope = Literal["all", "personal", "public"]
SourceStatus = Literal[
    "ok", "unconfigured", "model_mismatch", "index_empty", "pending", "unavailable", "not_requested"
]

MATCH_TIMEOUT_S = 8.0
CARD_SOURCE_PREFIX = "wenshu-card:"
CARD_CONTENT_PREFIX = "wenshu:materials:"
DEFAULT_TYPE = "素材"
SNIPPET_CHARS = 180


@dataclass(frozen=True)
class _Card:
    content_id: int
    material_id: str
    payload: dict[str, Any]
    verification: str


def _state(status: SourceStatus, reason: str | None = None) -> tuple[SourceStatus, str | None]:
    return status, reason


def _settings_ready() -> bool:
    settings = memory_settings()
    return bool(settings.api_key.get_secret_value()) and bool(settings.embeddings_model)


def _embedding_model() -> str:
    return memory_settings().embeddings_model


def _snippet(value: str | None, limit: int = SNIPPET_CHARS) -> str:
    text = " ".join((value or "").split())
    return text[:limit]


def _tokens(text: str) -> list[str]:
    folded = text.casefold()
    tokens: list[str] = []
    for run in re.findall(r"[a-z0-9]+", folded):
        if len(run) >= 2:
            tokens.append(run)
    for run in re.findall(r"[\u4e00-\u9fff]+", folded):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[index : index + 2] for index in range(len(run) - 1))
    return tokens


def _literal_score(query: str, haystack: str) -> float:
    needle = query.casefold().strip()
    if not needle:
        return 0.0
    folded = haystack.casefold()
    if needle in folded:
        return 1.0
    tokens = set(_tokens(needle))
    if len(tokens) < 2:
        return 0.0
    matched = sum(1 for token in tokens if token in folded)
    if matched < 2:
        return 0.0
    ratio = matched / len(tokens)
    return ratio if ratio >= 0.6 else 0.0


def _personal_haystack(material: WritingMaterial) -> str:
    parts: list[str] = [
        material.title or "",
        material.content or "",
        material.kind or "",
        material.source or "",
        " ".join(str(item) for item in (material.themes or [])),
        " ".join(str(item) for item in (material.angles or [])),
    ]
    return "\n".join(part for part in parts if part)


def _card_haystack(payload: dict[str, Any]) -> str:
    parts = [
        payload.get("title"),
        payload.get("type"),
        payload.get("region"),
        payload.get("era"),
        payload.get("field"),
        payload.get("text"),
        payload.get("quote"),
        payload.get("usage"),
        payload.get("explain"),
        payload.get("turn"),
    ]
    themes = payload.get("themes")
    if isinstance(themes, list):
        parts.append(" ".join(str(item) for item in themes))
    tags = payload.get("tags")
    if isinstance(tags, list):
        parts.append(" ".join(str(item) for item in tags))
    return "\n".join(str(part) for part in parts if isinstance(part, (str, int, float)) and str(part).strip())


def _card_snippet(payload: dict[str, Any]) -> str:
    for key in ("text", "quote", "explain", "turn", "usage"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return _snippet(value)
    return _snippet(payload.get("title") if isinstance(payload.get("title"), str) else "")


def _card_type(payload: dict[str, Any]) -> str:
    value = payload.get("type")
    return value if isinstance(value, str) and value.strip() else DEFAULT_TYPE


def _card_title(payload: dict[str, Any]) -> str:
    value = payload.get("title")
    return value if isinstance(value, str) and value.strip() else DEFAULT_TYPE


def _material_row(material: WritingMaterial, matched_by: str, score: float | None = None,
                  dense: float | None = None, rerank: float | None = None) -> dict[str, Any]:
    return {
        "material_id": str(material.id),
        "scope": "personal",
        "matched_by": matched_by,
        "title": material.title,
        "type": material.kind or DEFAULT_TYPE,
        "snippet": _snippet(material.content),
        "source": material.source,
        "verification": material.verification,
        "dense_score": dense,
        "rerank_score": rerank,
        "_score": score,
    }


def _card_row(card: _Card, matched_by: str, score: float | None = None,
              dense: float | None = None, rerank: float | None = None) -> dict[str, Any]:
    return {
        "material_id": card.material_id,
        "scope": "public",
        "matched_by": matched_by,
        "title": _card_title(card.payload),
        "type": _card_type(card.payload),
        "snippet": _card_snippet(card.payload),
        "source": card.payload.get("source") if isinstance(card.payload.get("source"), str) else None,
        "verification": card.verification,
        "dense_score": dense,
        "rerank_score": rerank,
        "_score": score,
    }


async def _personal_literals(
    db: AsyncSession, user_id: int, text: str
) -> list[dict[str, Any]]:
    materials = (
        await db.scalars(
            select(WritingMaterial)
            .where(
                WritingMaterial.user_id == user_id,
                WritingMaterial.verification != "failed",
                WritingMaterial.uncollected_at.is_(None),
            )
            .order_by(WritingMaterial.id)
        )
    ).all()
    rows: list[dict[str, Any]] = []
    for material in materials:
        score = _literal_score(text, _personal_haystack(material))
        if score > 0:
            rows.append(_material_row(material, "literal", score))
    rows.sort(key=lambda row: (-row["_score"], row["material_id"]))
    return rows


async def _live_cards(db: AsyncSession) -> list[_Card]:
    items = (
        await db.scalars(
            select(ContentItem)
            .where(
                ContentItem.subject == "chinese",
                ContentItem.kind == "material",
                ContentItem.source_key.startswith(CARD_CONTENT_PREFIX),
                ContentItem.stem["collection"].as_string() == "materials",
                ContentItem.verification_status != "failed",
            )
            .order_by(ContentItem.id)
        )
    ).all()
    cards: list[_Card] = []
    for item in items:
        stem = item.stem if isinstance(item.stem, dict) else {}
        payload = stem.get("payload")
        if not isinstance(payload, dict):
            continue
        card_id = payload.get("id")
        material_id = str(card_id) if card_id is not None else str(item.id)
        cards.append(
            _Card(
                content_id=item.id,
                material_id=material_id,
                payload=payload,
                verification=item.verification_status,
            )
        )
    return cards


def _public_literals(cards: list[_Card], text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for card in cards:
        score = _literal_score(text, _card_haystack(card.payload))
        if score > 0:
            rows.append(_card_row(card, "literal", score))
    rows.sort(key=lambda row: (-row["_score"], row["material_id"]))
    return rows


async def _personal_state(
    db: AsyncSession, user_id: int, model: str
) -> tuple[SourceStatus, str | None]:
    item_filter = (
        MemoryItem.user_id == user_id,
        MemoryItem.kind == "writing_material",
        MemoryItem.subject == "chinese",
        MemoryItem.source_type == "writing_material",
    )
    item_count = int(
        await db.scalar(select(func.count()).select_from(MemoryItem).where(*item_filter)) or 0
    )
    if item_count == 0:
        return _state("index_empty", "index_empty")

    candidate_filter = (
        *item_filter,
        MemoryItem.embedding_model == model,
        MemoryChunk.embedding_model == model,
        MemoryChunk.embedding.isnot(None),
        MemoryChunk.revision == MemoryItem.active_revision,
    )
    candidates = int(
        await db.scalar(
            select(func.count())
            .select_from(MemoryChunk)
            .join(MemoryItem, MemoryItem.id == MemoryChunk.memory_id)
            .where(*candidate_filter)
        )
        or 0
    )
    if candidates > 0:
        return _state("ok")

    mismatched = int(
        await db.scalar(
            select(func.count())
            .select_from(MemoryChunk)
            .join(MemoryItem, MemoryItem.id == MemoryChunk.memory_id)
            .where(
                *item_filter,
                MemoryChunk.embedding.isnot(None),
                MemoryChunk.revision == MemoryItem.active_revision,
                or_(
                    MemoryChunk.embedding_model != model,
                    MemoryItem.embedding_model != model,
                ),
            )
        )
        or 0
    )
    if mismatched > 0:
        return _state("model_mismatch", "embedding_model_mismatch")

    failed = int(
        await db.scalar(
            select(func.count())
            .select_from(MemoryItem)
            .where(*item_filter, MemoryItem.status == "failed")
        )
        or 0
    )
    if failed >= item_count:
        return _state("unavailable", "index_failed")
    return _state("pending", "index_pending")


async def _public_state(
    db: AsyncSession, model: str, cards: list[_Card]
) -> tuple[SourceStatus, str | None]:
    if not cards:
        return _state("index_empty", "index_empty")
    live_keys = [f"{CARD_SOURCE_PREFIX}{card.content_id}" for card in cards]
    docs = (
        await db.scalars(
            select(ReferenceDocument).where(
                ReferenceDocument.batch_id == WENSHU_CARDS_BATCH,
                ReferenceDocument.status == "active",
                ReferenceDocument.source_key.in_(live_keys),
            )
        )
    ).all()
    if not docs:
        return _state("index_empty", "index_empty")

    doc_ids = [doc.id for doc in docs]
    candidates = int(
        await db.scalar(
            select(func.count())
            .select_from(ReferenceChunk)
            .join(ReferenceDocument, ReferenceDocument.id == ReferenceChunk.document_id)
            .where(
                ReferenceDocument.id.in_(doc_ids),
                ReferenceDocument.embedding_model == model,
                ReferenceChunk.embedding_model == model,
                ReferenceChunk.embedding.isnot(None),
            )
        )
        or 0
    )
    if candidates > 0:
        return _state("ok")

    mismatched = int(
        await db.scalar(
            select(func.count())
            .select_from(ReferenceChunk)
            .join(ReferenceDocument, ReferenceDocument.id == ReferenceChunk.document_id)
            .where(
                ReferenceDocument.id.in_(doc_ids),
                ReferenceChunk.embedding.isnot(None),
                or_(
                    ReferenceDocument.embedding_model != model,
                    ReferenceChunk.embedding_model != model,
                ),
            )
        )
        or 0
    )
    if mismatched > 0:
        return _state("model_mismatch", "embedding_model_mismatch")

    failed = any((doc.meta or {}).get("index_status") == "failed" for doc in docs)
    if failed:
        return _state("unavailable", "index_failed")
    if any((doc.meta or {}).get("index_status") == "pending" or doc.embedding_model is None for doc in docs):
        return _state("pending", "index_pending")
    return _state("index_empty", "index_empty")


def _error_reason(exc: Exception) -> str:
    if isinstance(exc, asyncio.TimeoutError):
        return "timeout"
    if isinstance(exc, RetrievalError):
        return "embedding_unavailable"
    if isinstance(exc, MemoryProviderError):
        return "upstream_unavailable"
    return "upstream_unavailable"


async def _personal_semantic(
    db: AsyncSession, user_id: int, text: str, limit: int
) -> tuple[list[dict[str, Any]], str | None]:
    try:
        result = await asyncio.wait_for(
            search_memory(
                db,
                user_id,
                text,
                {"kind": "writing_material", "subject": "chinese"},
                limit,
            ),
            timeout=MATCH_TIMEOUT_S,
        )
    except (RetrievalError, MemoryProviderError, asyncio.TimeoutError) as exc:
        return [], _error_reason(exc)
    if result.get("meta", {}).get("degraded"):
        return [], result["meta"].get("degraded_reason") or "rerank_unavailable"
    return await _personal_semantic_rows(db, user_id, result), None


async def _personal_semantic_rows(
    db: AsyncSession, user_id: int, result: dict[str, Any]
) -> list[dict[str, Any]]:
    memory_ids = [
        item["memory_id"]
        for item in result.get("results", [])
        if isinstance(item.get("memory_id"), int)
    ]
    if not memory_ids:
        return []
    items = (
        await db.scalars(
            select(MemoryItem).where(
                MemoryItem.id.in_(memory_ids),
                MemoryItem.user_id == user_id,
                MemoryItem.kind == "writing_material",
                MemoryItem.subject == "chinese",
                MemoryItem.source_type == "writing_material",
            )
        )
    ).all()
    by_id = {item.id: item for item in items}
    source_ids = [
        int(item.source_id)
        for item in items
        if item.source_id and str(item.source_id).isdigit()
    ]
    materials = (
        await db.scalars(
            select(WritingMaterial).where(
                WritingMaterial.id.in_(source_ids),
                WritingMaterial.user_id == user_id,
                WritingMaterial.verification != "failed",
                WritingMaterial.uncollected_at.is_(None),
            )
        )
    ).all() if source_ids else []
    materials_by_id = {material.id: material for material in materials}

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for source in result.get("results", []):
        item = by_id.get(source.get("memory_id"))
        if item is None or not item.source_id or not str(item.source_id).isdigit():
            continue
        material = materials_by_id.get(int(item.source_id))
        if material is None or material.user_id != user_id:
            continue
        key = str(material.id)
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            _material_row(
                material,
                "semantic",
                dense=source.get("dense_score"),
                rerank=source.get("rerank_score"),
            )
        )
    return rows


async def _public_semantic(
    db: AsyncSession, text: str, limit: int, cards: list[_Card]
) -> tuple[list[dict[str, Any]], str | None]:
    try:
        result = await asyncio.wait_for(
            search_references(
                db,
                text,
                subject="chinese",
                top_k=limit,
                batch_id=WENSHU_CARDS_BATCH,
            ),
            timeout=MATCH_TIMEOUT_S,
        )
    except (MemoryProviderError, ValueError, asyncio.TimeoutError) as exc:
        return [], _error_reason(exc)
    if result.get("degraded"):
        return [], result.get("degraded_reason") or "rerank_unavailable"
    return await _public_semantic_rows(db, result, cards), None


async def _public_semantic_rows(
    db: AsyncSession, result: dict[str, Any], cards: list[_Card]
) -> list[dict[str, Any]]:
    document_ids = [
        item["documentId"]
        for item in result.get("results", [])
        if isinstance(item.get("documentId"), int)
    ]
    if not document_ids:
        return []
    docs = (
        await db.scalars(
            select(ReferenceDocument).where(
                ReferenceDocument.id.in_(document_ids),
                ReferenceDocument.batch_id == WENSHU_CARDS_BATCH,
                ReferenceDocument.status == "active",
            )
        )
    ).all()
    docs_by_id = {doc.id: doc for doc in docs}
    cards_by_content_id = {card.content_id: card for card in cards}

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for source in result.get("results", []):
        doc = docs_by_id.get(source.get("documentId"))
        if doc is None:
            continue
        key = doc.source_key or ""
        if not key.startswith(CARD_SOURCE_PREFIX):
            continue
        suffix = key[len(CARD_SOURCE_PREFIX):]
        if not suffix.isdigit():
            continue
        card = cards_by_content_id.get(int(suffix))
        if card is None or card.material_id in seen:
            continue
        seen.add(card.material_id)
        rows.append(
            _card_row(
                card,
                "semantic",
                dense=source.get("denseScore"),
                rerank=source.get("rerankScore"),
            )
        )
    return rows


def _merge(
    personal_literals: list[dict[str, Any]],
    public_literals: list[dict[str, Any]],
    personal_semantic: list[dict[str, Any]],
    public_semantic: list[dict[str, Any]],
    limit: int,
) -> list[dict[str, Any]]:
    rows = personal_literals + public_literals
    seen = {(row["scope"], row["material_id"]) for row in rows}
    semantic = personal_semantic + public_semantic
    semantic.sort(
        key=lambda row: (
            -(row["rerank_score"] if row["rerank_score"] is not None else float("-inf")),
            -(row["dense_score"] if row["dense_score"] is not None else float("-inf")),
        )
    )
    for row in semantic:
        key = (row["scope"], row["material_id"])
        if key in seen:
            continue
        seen.add(key)
        rows.append(row)
    merged: list[dict[str, Any]] = []
    for row in rows[:limit]:
        clean = {key: value for key, value in row.items() if key != "_score"}
        merged.append(clean)
    return merged


async def match_materials(
    db: AsyncSession,
    user_id: int,
    text: str,
    scope: Scope = "all",
    limit: int = 8,
) -> dict[str, Any]:
    text = (text or "").strip()
    want_personal = scope in ("all", "personal")
    want_public = scope in ("all", "public")

    personal_literals = await _personal_literals(db, user_id, text) if want_personal else []
    cards = await _live_cards(db) if want_public else []
    public_literals = _public_literals(cards, text) if want_public else []

    personal_state: tuple[SourceStatus, str | None] = _state("not_requested")
    public_state: tuple[SourceStatus, str | None] = _state("not_requested")
    personal_semantic: list[dict[str, Any]] = []
    public_semantic: list[dict[str, Any]] = []

    if _settings_ready():
        model = _embedding_model()
        if want_personal:
            personal_state = await _personal_state(db, user_id, model)
        if want_public:
            public_state = await _public_state(db, model, cards)
    else:
        if want_personal:
            personal_state = _state("unconfigured", "unconfigured")
        if want_public:
            public_state = _state("unconfigured", "unconfigured")

    if personal_state[0] == "ok":
        personal_semantic, reason = await _personal_semantic(db, user_id, text, limit)
        if reason:
            personal_state = _state("unavailable", reason)
    if public_state[0] == "ok":
        public_semantic, reason = await _public_semantic(db, text, limit, cards)
        if reason:
            public_state = _state("unavailable", reason)

    matches = _merge(personal_literals, public_literals, personal_semantic, public_semantic, limit)

    degraded_states = {
        "unconfigured",
        "model_mismatch",
        "unavailable",
        "index_empty",
        "pending",
    }
    ordered_states = [personal_state, public_state]
    degraded = any(state[0] in degraded_states for state in ordered_states)
    degraded_reason = next(
        (state[1] for state in ordered_states if state[0] in degraded_states), None
    )
    _logger.info(
        "material match user_id=%s scope=%s limit=%s matches=%s personal=%s public=%s degraded=%s",
        user_id,
        scope,
        limit,
        len(matches),
        personal_state[0],
        public_state[0],
        degraded,
    )
    return {
        "matches": matches,
        "meta": {
            "degraded": degraded,
            "degraded_reason": degraded_reason,
            "personal_status": personal_state[0],
            "public_status": public_state[0],
        },
    }
