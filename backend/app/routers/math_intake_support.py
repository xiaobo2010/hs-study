from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
import weakref
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Response, UploadFile
from pydantic import ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import Principal
from app.ai.ocr import OcrError, recognize
from app.core import idempotency, storage_quota
from app.core.idempotency import IdempotencyConflict
from app.core.deps import CurrentUser, get_current_user
from app.db.engine import get_db
from app.models import LibraryResource, User
from app.routers.coach import _resolve_chat_controls
from app.schemas.coach import CoachChatIn
from app.schemas.common import APIModel
from app.services.library import lock_resource_write
from app.services import math_intake_ai, web_captures
from app.services.web_fetch import WebFetchError

router = APIRouter(prefix="/math/intake", tags=["math"])
_request_locks = weakref.WeakValueDictionary()


@asynccontextmanager
async def _request_lock(user_id: int, action: str):
    key = (id(asyncio.get_running_loop()), user_id, action)
    lock = _request_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _request_locks[key] = lock
    async with lock:
        yield


class IntakeInput(APIModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class FetchIn(IntakeInput):
    url: str = Field(min_length=8, max_length=2048)


class ExtractIn(IntakeInput):
    capture_ids: list[int] = Field(min_length=1, max_length=3)
    title: str = Field(min_length=1, max_length=255)
    revision: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
    query: str = Field(default="", max_length=2000)
    year: int = Field(ge=2022, le=2030)
    paper: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=100)
    paper_name: str | None = Field(default=None, max_length=255)
    license: Literal["CC BY 4.0", "CC BY-SA 4.0", "public-domain", "permission-granted"] | None = None
    permission_evidence: str = Field(default="", max_length=1000)
    model: str | None = Field(default=None, max_length=128)
    reasoning_enabled: bool | None = None
    reasoning_effort: str | None = Field(default=None, max_length=32)


@router.post("/fetch")
async def fetch_source(
    payload: FetchIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await web_captures.capture_url(db, user, payload.url)
    except WebFetchError as exc:
        raise HTTPException(exc.status_code, exc.code) from None


@router.post("/uploads")
async def upload_source(
    file: UploadFile = File(...),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    limit = min(8 * 1024 * 1024, storage_quota.max_upload_bytes(user.plan))
    chunks: list[bytes] = []
    size = 0
    try:
        while chunk := await file.read(65536):
            size += len(chunk)
            if size > limit:
                raise HTTPException(413, "WEB_FETCH_TOO_LARGE")
            chunks.append(chunk)
        mime = (file.content_type or "application/octet-stream").split(";")[0].strip().lower()
        return await web_captures.capture_upload(
            db, user, b"".join(chunks), mime, file.filename or "source",
        )
    except HTTPException as exc:
        if exc.status_code == 413:
            raise HTTPException(413, "WEB_CAPTURE_TOO_LARGE") from None
        raise
    except WebFetchError as exc:
        raise HTTPException(exc.status_code, exc.code) from None
    finally:
        await file.close()


@router.get("/captures/{capture_id}")
async def read_source(
    capture_id: int,
    offset: int = Query(default=0, ge=0, le=80000),
    limit: int = Query(default=20000, ge=1, le=20000),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await web_captures.read_capture(db, user, capture_id, offset=offset, limit=limit)


@router.get("/captures")
async def list_sources(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    ids = await db.scalars(
        select(LibraryResource.id).where(
            LibraryResource.user_id == user.id, LibraryResource.kind == "web_capture",
        ).order_by(LibraryResource.id.desc()).limit(20),
    )
    return {"items": [
        await web_captures.read_capture(db, user, capture_id, limit=8000)
        for capture_id in ids
    ]}


@router.get("/captures/{capture_id}/download")
async def download_source(
    capture_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    content, mime, _filename = await web_captures.capture_bytes(db, user, capture_id)
    return Response(
        content=content,
        media_type=mime,
        headers={
            "Content-Disposition": f'attachment; filename="source-{capture_id}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "sandbox; default-src 'none'",
        },
    )


@router.post("/captures/{capture_id}/ocr")
async def ocr_source(
    capture_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    async with _request_lock(user.id, f"ocr:{capture_id}"):
        return await _ocr_source(db, user, capture_id)


async def _ocr_source(db: AsyncSession, user: CurrentUser, capture_id: int) -> dict:
    source = await web_captures.capture_source(db, user, capture_id)
    if source.get("extraction_status") == "ready" and source.get("text"):
        return await web_captures.read_capture(db, user, capture_id)
    content, mime, _filename = await web_captures.capture_bytes(db, user, capture_id)
    if mime not in {"image/jpeg", "image/png", "image/webp"}:
        raise HTTPException(415, "math_intake_ocr_requires_image")
    try:
        result = await recognize(
            db, Principal(user_id=user.id, role=user.role, plan=user.plan),
            content, mime, uuid.uuid4().hex,
        )
    except OcrError as exc:
        raise HTTPException(exc.status_code, exc.code) from None
    text = str(result.get("text") or "").strip()
    if not text or len(text) > 80000:
        raise HTTPException(422, "math_intake_ocr_text_invalid")
    await lock_resource_write(db, User, user.id)
    row = await db.get(LibraryResource, capture_id, populate_existing=True)
    if row is None or row.user_id != user.id or row.kind != "web_capture":
        raise HTTPException(404, "web_capture_not_found")
    payload = dict(row.payload or {})
    payload.update(text=text, extraction_status="ready", ocr_engine=result.get("engine"))
    payload["warnings"] = [
        value for value in payload.get("warnings", [])
        if isinstance(value, str) and value not in {"needs_ocr", "image_requires_ocr", "image_ocr_required", "ocr_text_pending_review"}
    ] + ["ocr_text_pending_review"]
    payload["truncated"] = False
    size = len(json.dumps(payload, ensure_ascii=False).encode())
    usage = await storage_quota.storage_usage(db, user.id)
    if storage_quota.total_bytes(usage) - row.size_bytes + size > storage_quota.storage_limit_bytes(user.plan):
        await db.rollback()
        raise HTTPException(413, "storage_quota_exceeded")
    row.payload = payload
    row.size_bytes = size
    row.status = "ready"
    await db.commit()
    return await web_captures.read_capture(db, user, capture_id)


@router.post("/extract")
async def extract_questions(
    payload: ExtractIn,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=128),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    fingerprint = payload.model_dump(mode="json")
    request_key = idempotency_key or hashlib.sha256(
        json.dumps(fingerprint, ensure_ascii=False, sort_keys=True).encode(),
    ).hexdigest()
    scope = f"math_intake_extract:{user.id}"
    async with _request_lock(user.id, "extract"):
        try:
            cached = await idempotency.replay(scope, request_key, fingerprint)
        except IdempotencyConflict:
            raise HTTPException(422, "idempotency_key_conflict") from None
        if cached is not None:
            from app.services.math_intake import read_draft

            return await read_draft(db, user, cached["id"])
        model, options = await _resolve_chat_controls(db, user, CoachChatIn(
            model=payload.model,
            reasoning_enabled=payload.reasoning_enabled,
            reasoning_effort=payload.reasoning_effort,
        ))
        values = payload.model_dump(exclude={"model", "reasoning_enabled", "reasoning_effort"})
        result = await math_intake_ai.extract_draft(db, user, model=model, options=options, **values)
        await idempotency.store(scope, request_key, fingerprint, result)
        return result
