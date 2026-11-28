from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import gateway, registry
from app.ai.gateway import Principal
from app.ai.quota import PLAN_RANK
from app.ai.usage import answer_text
from app.core import idempotency, storage_quota
from app.core.deps import CurrentUser, get_current_user
from app.core.idempotency import IdempotencyConflict
from app.db.engine import get_db
from app.models.library import Courseware, LibraryResource
from app.routers.library import (
    decode_library_id,
    encode_library_id,
    storage_error_response,
)
from app.schemas.library import (
    CoursewareAnswerOut,
    CoursewareAskIn,
    CoursewareHeadingOut,
    CoursewareMetaOut,
    CoursewareOutlineOut,
    CoursewareOutlinePageOut,
    CoursewarePageOut,
    CoursewareUploadOut,
)
from app.services import courseware as courseware_service
from app.services import courseware_ask
from app.services.courseware import CoursewareError
from app.services.courseware_html import text_to_reading_html

router = APIRouter(prefix="/courseware", tags=["courseware"])

_SUFFIX_BY_MIME = {
    "text/html": ".html",
    "application/xhtml+xml": ".html",
    "application/vnd.ms-powerpoint": ".ppt",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
}


def _error_response(code: str, message: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        {
            "error": {
                "code": code,
                "message": message,
                "request_id": uuid.uuid4().hex,
            }
        },
        status_code=status_code,
    )


def _courseware_row_id(value: str) -> int:
    if value.isdigit() and len(value) <= 19 and int(value) > 0:
        return int(value)
    kind, row_id = decode_library_id(value)
    if kind != "courseware":
        raise HTTPException(status_code=404, detail="courseware_not_found")
    return row_id


def _source_name(filename: str | None, content_type: str | None) -> str:
    name = (filename or "").replace("\\", "/").split("/")[-1][:255]
    if not name:
        name = "courseware"
    if not Path(name).suffix:
        mime = (content_type or "").split(";")[0].strip().lower()
        name += _SUFFIX_BY_MIME.get(mime, "")
    return name


def _title_for(title: str | None, filename: str) -> str:
    value = (title or "").strip()
    if value:
        return value[:255]
    stem = Path(filename).stem.strip()
    return (stem or "未命名课件")[:255]


def _iso(value: datetime) -> str:
    resolved = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return resolved.astimezone(timezone.utc).isoformat()


def _meta(
    resource: LibraryResource, courseware: Courseware, pages: list[dict] | None = None
) -> dict[str, Any]:
    has_fonts = any(
        isinstance(page, dict) and bool(page.get("fontFamilies"))
        for page in (pages or [])
    )
    return {
        "id": encode_library_id("courseware", resource.id),
        "title": resource.title,
        "status": courseware.status,
        "pageCount": courseware.page_count,
        "sourceType": courseware.source_type,
        "sourceName": courseware.original_name,
        "sizeBytes": resource.size_bytes,
        "convertedBytes": courseware.converted_bytes,
        "errorCode": courseware.error_code,
        "formatPreserved": courseware.source_type in {"ppt", "pptx"},
        "hasFonts": has_fonts,
        "createdAt": _iso(resource.created_at),
        "updatedAt": _iso(resource.updated_at),
    }


def _headings(value: Any) -> list[CoursewareHeadingOut]:
    result: list[CoursewareHeadingOut] = []
    if not isinstance(value, list):
        return result
    for item in value[:20]:
        if not isinstance(item, dict):
            continue
        level = item.get("level")
        text = item.get("text")
        if not isinstance(level, int) or not 1 <= level <= 6:
            continue
        if not isinstance(text, str) or not text.strip():
            continue
        result.append(CoursewareHeadingOut(level=level, text=text.strip()[:120]))
    return result


def _font_families(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [
        str(item)[:80]
        for item in value[:12]
        if isinstance(item, str) and item.strip()
    ]


async def _owned_courseware(
    db: AsyncSession, row_id: int, user: CurrentUser
) -> tuple[LibraryResource, Courseware]:
    resource = await db.scalar(
        select(LibraryResource).where(
            LibraryResource.id == row_id,
            LibraryResource.kind == "courseware",
            LibraryResource.user_id == user.id,
        )
    )
    if resource is None:
        raise HTTPException(status_code=404, detail="courseware_not_found")
    courseware = await db.scalar(
        select(Courseware).where(
            Courseware.resource_id == resource.id, Courseware.user_id == user.id
        )
    )
    if courseware is None:
        raise HTTPException(status_code=404, detail="courseware_not_found")
    return resource, courseware


async def _pages(db: AsyncSession, courseware_id: int) -> list[dict]:
    rows = await db.scalar(select(Courseware.pages).where(Courseware.id == courseware_id))
    return rows if isinstance(rows, list) else []


@router.post("", status_code=201, response_model=CoursewareUploadOut)
async def upload_courseware(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    limit_bytes = storage_quota.max_upload_bytes(user.plan)
    content = await file.read(limit_bytes + 1)
    if len(content) > limit_bytes:
        return _error_response(
            "courseware_too_large",
            f"file exceeds {limit_bytes // (1024 * 1024)} MB limit",
            413,
        )
    if not content:
        return _error_response("courseware_empty_file", "uploaded file is empty", 422)
    filename = _source_name(file.filename, file.content_type)
    resolved_title = _title_for(title, filename)
    usage = await storage_quota.storage_usage(db, user.id)
    used_bytes = storage_quota.total_bytes(usage)
    total_limit = storage_quota.storage_limit_bytes(user.plan)
    if used_bytes + len(content) > total_limit:
        return storage_error_response(used_bytes, total_limit)

    try:
        built = await asyncio.wait_for(
            asyncio.to_thread(
                courseware_service.convert_courseware, filename, content, resolved_title
            ),
            timeout=courseware_service.CONVERSION_TIMEOUT_S + 5,
        )
    except asyncio.TimeoutError:
        return _error_response("courseware_timeout", "courseware conversion timed out", 504)
    except CoursewareError as exc:
        return _error_response(exc.code, exc.message, exc.status_code)

    size_bytes = len(content) + int(built["converted_bytes"])
    if used_bytes + size_bytes > total_limit:
        return storage_error_response(used_bytes, total_limit)

    resource = LibraryResource(
        user_id=user.id,
        kind="courseware",
        title=resolved_title,
        summary=f"{built['source_type'].upper()} · {built['page_count']} 页",
        status="ready",
        size_bytes=size_bytes,
        source_type=built["source_type"],
        payload=None,
    )
    db.add(resource)
    await db.flush()
    courseware = Courseware(
        resource_id=resource.id,
        user_id=user.id,
        source_type=built["source_type"],
        original_name=filename,
        original_size=len(content),
        original_bytes=content,
        status="ready",
        page_count=int(built["page_count"]),
        converted_bytes=int(built["converted_bytes"]),
        pages=built["pages"],
    )
    db.add(courseware)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        return _error_response("courseware_save_failed", "courseware could not be saved", 500)
    await db.refresh(resource)
    await db.refresh(courseware)
    return {"courseware": _meta(resource, courseware, built["pages"])}


@router.get("/{courseware_id}", response_model=CoursewareMetaOut)
async def get_courseware(
    courseware_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CoursewareMetaOut:
    resource, courseware = await _owned_courseware(db, _courseware_row_id(courseware_id), user)
    pages = await _pages(db, courseware.id)
    return CoursewareMetaOut(**_meta(resource, courseware, pages))


@router.get(
    "/{courseware_id}/outline",
    response_model=CoursewareOutlineOut,
    response_model_exclude_none=True,
)
async def get_courseware_outline(
    courseware_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CoursewareOutlineOut:
    resource, courseware = await _owned_courseware(
        db, _courseware_row_id(courseware_id), user
    )
    pages = await _pages(db, courseware.id)
    entries: list[CoursewareOutlinePageOut] = []
    for position, item in enumerate(pages, start=1):
        if not isinstance(item, dict):
            continue
        raw_number = item.get("number")
        number = raw_number if isinstance(raw_number, int) and raw_number > 0 else position
        title = item.get("title")
        headings = _headings(item.get("headings"))
        entries.append(
            CoursewareOutlinePageOut(
                page=number,
                title=title.strip()[:120] if isinstance(title, str) and title.strip() else f"第 {number} 页",
                headings=headings or None,
            )
        )
    return CoursewareOutlineOut(
        courseware_id=encode_library_id("courseware", resource.id),
        title=resource.title,
        page_count=courseware.page_count,
        pages=entries,
    )


@router.get("/{courseware_id}/pages/{page}", response_model=CoursewarePageOut)
async def get_courseware_page(
    courseware_id: str,
    page: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CoursewarePageOut:
    _resource, courseware = await _owned_courseware(
        db, _courseware_row_id(courseware_id), user
    )
    pages = await _pages(db, courseware.id)
    if page < 1 or page > len(pages):
        raise HTTPException(status_code=404, detail="courseware_page_not_found")
    item = pages[page - 1]
    if not isinstance(item, dict):
        raise HTTPException(status_code=404, detail="courseware_page_not_found")
    return CoursewarePageOut(
        number=int(item.get("number") or page),
        title=str(item.get("title") or f"第 {page} 页"),
        text=str(item.get("text") or ""),
        html=str(item.get("html") or ""),
        reading_html=text_to_reading_html(
            str(item.get("title") or f"第 {page} 页"), str(item.get("text") or "")
        ),
        font_families=_font_families(item.get("fontFamilies")),
        headings=_headings(item.get("headings")),
    )


@router.post("/{courseware_id}/ask", response_model=CoursewareAnswerOut)
async def ask_courseware(
    courseware_id: str,
    body: CoursewareAskIn,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    resource, courseware = await _owned_courseware(
        db, _courseware_row_id(courseware_id), user
    )
    pages = await _pages(db, courseware.id)
    if body.page < 1 or body.page > len(pages):
        raise HTTPException(status_code=404, detail="courseware_page_not_found")
    page = pages[body.page - 1]
    if not isinstance(page, dict):
        raise HTTPException(status_code=404, detail="courseware_page_not_found")
    page_text = str(page.get("text") or "")
    if body.selected_text and not courseware_ask.selected_text_is_valid(
        page_text, body.selected_text
    ):
        raise HTTPException(status_code=422, detail="courseware_selected_text_invalid")

    scope_pages = sorted(set(body.scope.pages if body.scope else []))
    if any(number < 1 or number > len(pages) for number in scope_pages):
        raise HTTPException(status_code=422, detail="courseware_scope_invalid")
    if len({body.page, *scope_pages}) > 10:
        raise HTTPException(status_code=422, detail="courseware_scope_invalid")
    extra_pages = [
        pages[number - 1]
        for number in scope_pages
        if number != body.page and isinstance(pages[number - 1], dict)
    ]
    outline = [
        {
            "page": int(item.get("number") or position),
            "title": str(item.get("title") or f"第 {position} 页"),
        }
        for position, item in enumerate(pages, start=1)
        if isinstance(item, dict)
    ]

    fingerprint_payload = body.model_dump(by_alias=True, mode="json")
    scope = f"courseware.ask:{user.id}"
    if idempotency_key:
        try:
            cached = await idempotency.replay(scope, idempotency_key, fingerprint_payload)
        except IdempotencyConflict:
            raise HTTPException(status_code=422, detail="idempotency_key_conflict") from None
        if cached is not None:
            return JSONResponse(content=cached)

    model = await registry.resolve_default_model(db, plan=user.plan)
    if not model:
        return _error_response(
            "AI_MODEL_UNAVAILABLE", "no enabled AI model is available for this plan", 503
        )
    if not await registry.model_allowed(db, model):
        return _error_response("AI_MODEL_NOT_ALLOWED", "model is not in the allowlist", 400)
    required_plan = await registry.model_min_plan(db, model)
    if required_plan and PLAN_RANK.get(user.plan, 0) < PLAN_RANK.get(required_plan, 0):
        return _error_response("plan_required", "plan required", 403)

    payload, sent_texts = courseware_ask.build_payload(
        model,
        resource.title,
        page,
        body.question,
        body.selected_text,
        outline=outline,
        extra_pages=extra_pages,
    )
    principal = Principal(user_id=user.id, role=user.role, plan=user.plan)
    response = await gateway.handle_chat(db, principal, payload, uuid.uuid4().hex)
    if response.status_code != 200:
        try:
            content = json.loads(response.body)
        except (ValueError, AttributeError):
            content = {
                "error": {
                    "code": "AI_UPSTREAM_ERROR",
                    "message": "upstream error",
                    "request_id": uuid.uuid4().hex,
                }
            }
        return JSONResponse(content=content, status_code=response.status_code)

    try:
        upstream = json.loads(response.body)
        parsed = courseware_ask.parse_answer(
            answer_text(upstream), pages, {body.page, *scope_pages}, sent_texts
        )
    except (ValueError, courseware_ask.CoursewareAnswerError):
        return _error_response("courseware_answer_invalid", "model answer is unusable", 502)
    result = parsed.model_dump(by_alias=True, mode="json")
    if idempotency_key:
        await idempotency.store(scope, idempotency_key, fingerprint_payload, result)
    return JSONResponse(content=result)
