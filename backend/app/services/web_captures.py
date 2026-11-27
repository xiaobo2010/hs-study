from __future__ import annotations

import base64
import binascii
import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import storage_quota
from app.models.library import LibraryResource
from app.models.user import User
from app.services import web_fetch
from app.services.library import lock_resource_write
from app.services.web_fetch import (
    MAX_BYTES,
    FetchedDocument,
    WebFetchError,
)

CAPTURE_KIND = "web_capture"
SOURCE_WEB = "web_fetch"
SOURCE_UPLOAD = "upload"
PAYLOAD_VERSION = 1
DEFAULT_TEXT_LIMIT = 20_000
MAX_TEXT_LIMIT = 20_000
DOWNLOAD_URL = "/api/v1/math/intake/captures/{id}/download"


def _payload_bytes(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def _build_payload(document: FetchedDocument, source_type: str) -> dict:
    return {
        "version": PAYLOAD_VERSION,
        "source_type": source_type,
        "requested_url": document.requested_url,
        "final_url": document.url,
        "title": document.title,
        "mime": document.mime,
        "filename": document.filename,
        "content_b64": base64.b64encode(document.content).decode("ascii"),
        "text": document.text,
        "links": [dict(link) for link in document.links],
        "sha256": document.sha256,
        "size_bytes": len(document.content),
        "fetched_at": document.fetched_at,
        "truncated": bool(document.truncated),
        "extraction_status": document.extraction_status,
        "warnings": list(document.warnings),
    }


def _links(payload: dict) -> list[dict]:
    raw = payload.get("links")
    if not isinstance(raw, list):
        return []
    links = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        url = entry.get("url")
        title = entry.get("title")
        if not isinstance(url, str) or not url:
            continue
        links.append({"url": url, "title": title if isinstance(title, str) else ""})
    return links


def _clamp(value: int, *, lower: int, upper: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return lower
    return max(lower, min(value, upper))


def serialize_capture(
    resource: LibraryResource, *, offset: int = 0, limit: int = DEFAULT_TEXT_LIMIT
) -> dict:
    payload = resource.payload if isinstance(resource.payload, dict) else {}
    text = payload.get("text") if isinstance(payload.get("text"), str) else ""
    text_length = len(text)
    start = _clamp(offset, lower=0, upper=text_length)
    size = _clamp(limit, lower=1, upper=MAX_TEXT_LIMIT)
    end = min(start + size, text_length)
    warnings = payload.get("warnings")
    return {
        "id": resource.id,
        "title": resource.title,
        "url": payload.get("final_url"),
        "requested_url": payload.get("requested_url"),
        "mime": payload.get("mime") or "application/octet-stream",
        "sha256": payload.get("sha256") or "",
        "size_bytes": int(payload.get("size_bytes") or 0),
        "fetched_at": payload.get("fetched_at") or "",
        "text": text[start:end],
        "truncated": bool(payload.get("truncated")),
        "extraction_status": payload.get("extraction_status") or "unavailable",
        "warnings": [value for value in warnings if isinstance(value, str)]
        if isinstance(warnings, list)
        else [],
        "links": _links(payload),
        "download_url": DOWNLOAD_URL.format(id=resource.id),
        "text_length": text_length,
        "offset": start,
        "next_offset": end if end < text_length else None,
    }


async def _owned(db: AsyncSession, user: User, capture_id: int) -> LibraryResource:
    resource = await db.scalar(
        select(LibraryResource).where(
            LibraryResource.id == capture_id,
            LibraryResource.user_id == user.id,
            LibraryResource.kind == CAPTURE_KIND,
        )
    )
    if resource is None:
        raise WebFetchError("WEB_CAPTURE_NOT_FOUND", 404)
    return resource


async def _existing_capture(
    db: AsyncSession, user_id: int, document: FetchedDocument
) -> LibraryResource | None:
    rows = (
        await db.scalars(
            select(LibraryResource).where(
                LibraryResource.user_id == user_id,
                LibraryResource.kind == CAPTURE_KIND,
                LibraryResource.payload["sha256"].as_string() == document.sha256,
            )
        )
    ).all()
    for row in rows:
        payload = row.payload if isinstance(row.payload, dict) else {}
        if document.url is None:
            return row
        if document.url in {payload.get("final_url"), payload.get("requested_url")}:
            return row
    return None


async def _enforce_quota(db: AsyncSession, user: User, added_bytes: int) -> None:
    usage = await storage_quota.storage_usage(db, user.id)
    used = storage_quota.total_bytes(usage)
    limit = storage_quota.storage_limit_bytes(user.plan)
    if used + added_bytes > limit:
        raise WebFetchError("WEB_CAPTURE_QUOTA", 413)


async def _persist(db: AsyncSession, user: User, document: FetchedDocument, source_type: str) -> dict:
    await lock_resource_write(db, User, user.id)
    existing = await _existing_capture(db, user.id, document)
    if existing is not None:
        return serialize_capture(existing)
    payload = _build_payload(document, source_type)
    encoded = len(_payload_bytes(payload))
    await _enforce_quota(db, user, encoded)
    summary = document.text[:500] if document.text else None
    resource = LibraryResource(
        user_id=user.id,
        kind=CAPTURE_KIND,
        title=document.title[:255],
        summary=summary,
        status="ready",
        size_bytes=encoded,
        source_type=source_type,
        payload=payload,
    )
    db.add(resource)
    await db.commit()
    await db.refresh(resource)
    return serialize_capture(resource)


async def capture_url(db: AsyncSession, user: User, url: str) -> dict:
    limit = min(MAX_BYTES, storage_quota.max_upload_bytes(user.plan))
    document = await web_fetch.fetch_document(url, user_id=user.id, max_bytes=limit)
    return await _persist(db, user, document, SOURCE_WEB)


async def capture_upload(
    db: AsyncSession, user: User, content: bytes, mime: str, filename: str
) -> dict:
    if not content:
        raise WebFetchError("WEB_CAPTURE_EMPTY", 422)
    if len(content) > min(MAX_BYTES, storage_quota.max_upload_bytes(user.plan)):
        raise WebFetchError("WEB_CAPTURE_TOO_LARGE", 413)
    if not isinstance(mime, str) or not isinstance(filename, str):
        raise WebFetchError("WEB_CAPTURE_UNSUPPORTED", 422)
    if not await web_fetch.check_search_rate(user.id):
        raise WebFetchError("WEB_FETCH_RATE_LIMITED", 429)
    resolved_mime = web_fetch.resolve_upload_mime(content, mime, filename)
    document = await web_fetch.parse_upload(content, resolved_mime, filename)
    return await _persist(db, user, document, SOURCE_UPLOAD)


async def read_capture(
    db: AsyncSession, user: User, capture_id: int, *, offset: int = 0, limit: int = DEFAULT_TEXT_LIMIT
) -> dict:
    resource = await _owned(db, user, capture_id)
    return serialize_capture(resource, offset=offset, limit=limit)


async def capture_bytes(db: AsyncSession, user: User, capture_id: int) -> tuple[bytes, str, str]:
    resource = await _owned(db, user, capture_id)
    payload = resource.payload if isinstance(resource.payload, dict) else {}
    encoded = payload.get("content_b64")
    try:
        content = base64.b64decode(encoded, validate=True) if isinstance(encoded, str) else b""
    except (binascii.Error, ValueError):
        raise WebFetchError("WEB_CAPTURE_CORRUPT", 500) from None
    if hashlib.sha256(content).hexdigest() != payload.get("sha256"):
        raise WebFetchError("WEB_CAPTURE_CORRUPT", 500)
    mime = payload.get("mime") if isinstance(payload.get("mime"), str) else "application/octet-stream"
    filename = payload.get("filename") if isinstance(payload.get("filename"), str) else "capture"
    return content, mime, filename


async def capture_source(db: AsyncSession, user: User, capture_id: int) -> dict[str, Any]:
    resource = await _owned(db, user, capture_id)
    payload = resource.payload if isinstance(resource.payload, dict) else {}
    source = json.loads(json.dumps(payload))
    source["url"] = source.get("final_url")
    return source
