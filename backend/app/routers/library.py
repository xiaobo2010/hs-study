from __future__ import annotations

import base64
import json
import math
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import LargeBinary, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import idempotency, storage, storage_quota
from app.core.deps import CurrentUser, get_current_user
from app.core.idempotency import IdempotencyConflict
from app.db.engine import get_db
from app.models.asset import Asset
from app.models.coach import CoachMessage, CoachSession
from app.models.jobs import Job
from app.models.library import Courseware, LibraryResource
from app.models.memory import MemoryItem
from app.models.note import MathNote
from app.models.writing import WritingFeedback, WritingMaterial, WritingVersion, WritingWork
from app.models.user import User
from app.schemas.library import (
    CalculationPayload,
    FunctionPlotPayload,
    LibraryCreateIn,
    LibraryItemOut,
    LibraryListOut,
    LibraryPatchIn,
    WritingPracticePayload,
)
from app.services.courseware_html import SanitizeError, sanitize_svg
from app.services.library import lock_resource_write
from app.services.memory_sync import (
    MATERIAL_SOURCE_TYPE,
    delete_source_memory,
    sync_material_memory,
)

router = APIRouter(prefix="/me/library", tags=["library"])

LIBRARY_KINDS = frozenset(
    {
        "courseware",
        "function_plot",
        "calculation",
        "asset",
        "writing_practice",
        "writing_material",
        "writing_work",
        "math_note",
        "memory",
        "coach_session",
        "web_capture",
        "math_bank_draft",
    }
)
RESOURCE_KINDS = frozenset({"courseware", "function_plot", "calculation", "writing_practice", "web_capture", "math_bank_draft"})
RENAMABLE_KINDS = frozenset(
    {
        "courseware",
        "function_plot",
        "calculation",
        "writing_practice",
        "writing_material",
        "writing_work",
    }
)
DELETABLE_KINDS = frozenset(
    {
        "web_capture",
        "math_bank_draft",
        "courseware",
        "function_plot",
        "calculation",
        "writing_practice",
        "writing_material",
        "writing_work",
    }
)
PATCHABLE_FIELDS = {
    "courseware": frozenset({"title", "updated_at"}),
    "function_plot": frozenset({"title", "updated_at"}),
    "calculation": frozenset({"title", "updated_at"}),
    "writing_practice": frozenset({"title", "payload", "updated_at"}),
    "writing_material": frozenset(
        {"title", "content", "themes", "angles", "source", "note", "updated_at"}
    ),
    "writing_work": frozenset({"title", "updated_at"}),
}
DOWNLOADABLE_KINDS = frozenset({"asset", "function_plot"})
MAX_RESOURCE_PAYLOAD_BYTES = 1024 * 1024
MAX_ANNOTATION_BYTES = 512 * 1024


def encode_library_id(kind: str, row_id: int) -> str:
    return f"{kind}:{row_id}"


def decode_library_id(value: str) -> tuple[str, int]:
    kind, separator, raw_id = value.partition(":")
    if not separator or kind not in LIBRARY_KINDS or not raw_id.isdigit():
        raise HTTPException(status_code=404, detail="library_not_found")
    if len(raw_id) > 19:
        raise HTTPException(status_code=404, detail="library_not_found")
    row_id = int(raw_id)
    if row_id <= 0:
        raise HTTPException(status_code=404, detail="library_not_found")
    return kind, row_id


def storage_error_response(
    used_bytes: int, limit_bytes: int, request_id: str | None = None
) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {
            "code": "storage_quota_exceeded",
            "message": "storage quota exceeded",
            "request_id": request_id or uuid.uuid4().hex,
            "detail": {"usedBytes": used_bytes, "limitBytes": limit_bytes},
        }
    }
    return JSONResponse(body, status_code=413)


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _iso(value: datetime | None) -> str:
    resolved = _utc(value) or datetime.now(timezone.utc)
    return resolved.astimezone(timezone.utc).isoformat()


def _timestamp(value: datetime | None) -> float:
    resolved = _utc(value) or datetime.now(timezone.utc)
    return resolved.timestamp()


def _text_bytes(value: str | None) -> int:
    return len((value or "").encode("utf-8"))


def _short(value: str | None, limit: int = 180) -> str | None:
    if not value:
        return None
    text = " ".join(str(value).split())
    return text[:limit] if text else None


@dataclass
class _Entry:
    kind: str
    row_id: int
    view: dict[str, Any]
    sort_key: tuple[float, str, str]


def _entry(
    kind: str,
    row_id: int,
    title: str,
    summary: str | None,
    status: str,
    size_bytes: int,
    created_at: datetime | None,
    updated_at: datetime | None,
    *,
    deletable: bool | None = None,
    downloadable: bool | None = None,
    purpose: str | None = None,
) -> _Entry:
    token = encode_library_id(kind, row_id)
    resolved_updated = updated_at or created_at
    if kind == "courseware":
        href = f"/courseware/{token}"
    elif kind in {"function_plot", "calculation"}:
        mode = "plot" if kind == "function_plot" else "calculator"
        href = f"/math/lab?mode={mode}&resource={token}"
    elif kind == "writing_practice":
        if purpose == "outline":
            href = f"/chinese/composition/outline?practice={token}"
        else:
            href = f"/library?tab=practice&item={token}"
    elif kind == "writing_material":
        href = "/chinese/materials"
    elif kind == "writing_work":
        href = "/chinese/composition/essay"
    elif kind == "coach_session":
        href = "/coach"
    elif kind == "math_note":
        href = "/math/mistakes"
    elif kind == "memory":
        href = f"/library/memories?memory={row_id}"
    elif kind == "web_capture":
        href = f"/math/bank/intake?captureId={row_id}"
    elif kind == "math_bank_draft":
        href = f"/math/bank/intake?draftId={row_id}"
    else:
        href = "/library"
    view = {
        "id": token,
        "kind": kind,
        "title": title,
        "summary": _short(summary) or "",
        "status": status,
        "sizeBytes": max(0, int(size_bytes)),
        "createdAt": _iso(created_at),
        "updatedAt": _iso(resolved_updated),
        "href": href,
        "downloadUrl": (
            f"/api/v1/me/library/{token}/download"
            if (kind in DOWNLOADABLE_KINDS if downloadable is None else downloadable)
            else None
        ),
        "deletable": kind in DELETABLE_KINDS if deletable is None else deletable,
        "downloadable": kind in DOWNLOADABLE_KINDS if downloadable is None else downloadable,
        "renamable": kind in RENAMABLE_KINDS,
        "purpose": purpose,
    }
    return _Entry(kind, row_id, view, (_timestamp(resolved_updated), kind, str(row_id)))


def _encode_cursor(entry: _Entry) -> str:
    payload = {
        "t": entry.sort_key[0],
        "k": entry.sort_key[1],
        "i": entry.sort_key[2],
    }
    return base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")


def _decode_cursor(cursor: str) -> tuple[float, str, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii"))
        payload = json.loads(raw)
        timestamp = float(payload["t"])
        if not math.isfinite(timestamp):
            raise ValueError("invalid cursor timestamp")
        return (timestamp, str(payload["k"]), str(payload["i"]))
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=422, detail="invalid_cursor") from exc


async def _coach_sizes(db: AsyncSession, user_id: int) -> dict[int, int]:
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        length = func.octet_length(CoachMessage.content)
    else:
        length = func.length(func.cast(CoachMessage.content, LargeBinary))
    rows = (
        await db.execute(
            select(
                CoachMessage.session_id,
                func.coalesce(func.sum(length), 0),
            )
            .where(CoachMessage.user_id == user_id)
            .group_by(CoachMessage.session_id)
        )
    ).all()
    return {int(row[0]): int(row[1] or 0) for row in rows}


async def _work_sizes(db: AsyncSession, user_id: int) -> dict[int, int]:
    rows = (
        await db.execute(
            select(WritingVersion.work_id, WritingVersion.text)
            .join(WritingWork, WritingWork.id == WritingVersion.work_id)
            .where(WritingWork.user_id == user_id)
        )
    ).all()
    sizes: dict[int, int] = {}
    for work_id, text in rows:
        sizes[int(work_id)] = sizes.get(int(work_id), 0) + _text_bytes(text)
    return sizes


async def _collect_entries(
    db: AsyncSession, user_id: int, kind: str | None, query: str | None
) -> list[_Entry]:
    entries: list[_Entry] = []
    wanted = kind is not None
    needle = query.casefold() if query else None

    if not wanted or kind in {"courseware", "function_plot", "calculation", "web_capture", "math_bank_draft"}:
        rows = (
            await db.execute(
                select(
                    LibraryResource.id,
                    LibraryResource.kind,
                    LibraryResource.title,
                    LibraryResource.summary,
                    LibraryResource.status,
                    LibraryResource.size_bytes,
                    LibraryResource.created_at,
                    LibraryResource.updated_at,
                ).where(LibraryResource.user_id == user_id)
            )
        ).all()
        for row in rows:
            if row.kind == "writing_practice":
                continue
            if not wanted or row.kind == kind:
                entries.append(
                    _entry(
                        row.kind,
                        row.id,
                        row.title,
                        row.summary,
                        row.status,
                        row.size_bytes,
                        row.created_at,
                        row.updated_at,
                    )
                )

    if not wanted or kind == "writing_practice":
        practices = (
            await db.scalars(
                select(LibraryResource)
                .where(
                    LibraryResource.user_id == user_id,
                    LibraryResource.kind == "writing_practice",
                )
                .order_by(LibraryResource.id)
            )
        ).all()
        for row in practices:
            payload = row.payload if isinstance(row.payload, dict) else {}
            purpose = payload.get("kind")
            if not isinstance(purpose, str):
                purpose = None
            entries.append(
                _entry(
                    "writing_practice",
                    row.id,
                    row.title,
                    row.summary,
                    row.status,
                    row.size_bytes,
                    row.created_at,
                    row.updated_at,
                    purpose=purpose,
                )
            )

    if not wanted or kind == "asset":
        assets = (
            await db.scalars(select(Asset).where(Asset.user_id == user_id).order_by(Asset.id))
        ).all()
        for row in assets:
            entries.append(
                _entry(
                    "asset",
                    row.id,
                    row.original_name or f"图片 {row.id}",
                    f"{row.mime} · {row.size_bytes} 字节",
                    row.ocr_status,
                    row.size_bytes,
                    row.created_at,
                    row.created_at,
                )
            )

    if not wanted or kind == "writing_material":
        materials = (
            await db.scalars(
                select(WritingMaterial)
                .where(WritingMaterial.user_id == user_id)
                .order_by(WritingMaterial.id)
            )
        ).all()
        for row in materials:
            entries.append(
                _entry(
                    "writing_material",
                    row.id,
                    row.title,
                    row.content,
                    row.verification,
                    _text_bytes(row.content),
                    row.created_at,
                    row.created_at,
                )
            )

    if not wanted or kind == "writing_work":
        works = (
            await db.scalars(
                select(WritingWork).where(WritingWork.user_id == user_id).order_by(WritingWork.id)
            )
        ).all()
        sizes = await _work_sizes(db, user_id)
        for row in works:
            entries.append(
                _entry(
                    "writing_work",
                    row.id,
                    row.title,
                    f"{row.subject} · {row.work_type}",
                    "ready",
                    sizes.get(row.id, 0),
                    row.created_at,
                    row.created_at,
                )
            )

    if not wanted or kind == "math_note":
        notes = (
            await db.scalars(select(MathNote).where(MathNote.user_id == user_id).order_by(MathNote.id))
        ).all()
        for row in notes:
            entries.append(
                _entry(
                    "math_note",
                    row.id,
                    row.title,
                    row.content,
                    "saved",
                    _text_bytes(row.content),
                    row.created_at,
                    row.updated_at,
                )
            )

    if not wanted or kind == "memory":
        memories = (
            await db.scalars(
                select(MemoryItem).where(MemoryItem.user_id == user_id).order_by(MemoryItem.id)
            )
        ).all()
        for row in memories:
            entries.append(
                _entry(
                    "memory",
                    row.id,
                    row.title,
                    row.content,
                    row.status,
                    _text_bytes(row.content),
                    row.created_at,
                    row.updated_at,
                )
            )

    if not wanted or kind == "coach_session":
        sessions = (
            await db.scalars(
                select(CoachSession)
                .where(CoachSession.user_id == user_id)
                .order_by(CoachSession.id)
            )
        ).all()
        sizes = await _coach_sizes(db, user_id)
        for row in sessions:
            entries.append(
                _entry(
                    "coach_session",
                    row.id,
                    row.title,
                    None,
                    "active",
                    sizes.get(row.id, 0),
                    row.created_at,
                    row.updated_at,
                )
            )

    if needle:
        entries = [
            entry
            for entry in entries
            if needle
            in " ".join(
                str(entry.view.get(key) or "") for key in ("title", "summary", "kind")
            ).casefold()
        ]
    entries.sort(key=lambda entry: entry.sort_key, reverse=True)
    return entries


def _storage_view(usage: dict, plan: str) -> dict[str, Any]:
    return {
        "plan": plan,
        "usedBytes": storage_quota.total_bytes(usage),
        "limitBytes": storage_quota.storage_limit_bytes(plan),
        "assets": usage["assets"],
        "texts": usage["texts"],
        "library": usage["library"],
    }


@router.get("", response_model=LibraryListOut)
async def list_library(
    kind: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=100),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LibraryListOut:
    if kind is not None and kind not in LIBRARY_KINDS:
        raise HTTPException(status_code=422, detail="invalid_library_kind")
    cursor_key = _decode_cursor(cursor) if cursor else None
    entries = await _collect_entries(db, user.id, kind, q)
    if cursor_key is not None:
        entries = [entry for entry in entries if entry.sort_key < cursor_key]
    page = entries[:limit]
    next_cursor = _encode_cursor(page[-1]) if len(entries) > len(page) and page else None
    usage = await storage_quota.storage_usage(db, user.id)
    return LibraryListOut(
        items=[LibraryItemOut(**entry.view) for entry in page],
        next_cursor=next_cursor,
        storage=_storage_view(usage, user.plan),
    )


def _courseware_meta(resource: LibraryResource, courseware: Courseware) -> dict[str, Any]:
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
        "createdAt": _iso(resource.created_at),
        "updatedAt": _iso(resource.updated_at),
    }


async def _owned_resource(
    db: AsyncSession, kind: str, row_id: int, user: CurrentUser
) -> LibraryResource:
    row = await db.scalar(
        select(LibraryResource).where(
            LibraryResource.id == row_id,
            LibraryResource.kind == kind,
            LibraryResource.user_id == user.id,
        )
    )
    if row is None:
        raise HTTPException(status_code=404, detail="library_not_found")
    return row


async def library_detail(db: AsyncSession, user: CurrentUser, kind: str, row_id: int) -> dict[str, Any]:
    if kind in RESOURCE_KINDS:
        row = await _owned_resource(db, kind, row_id, user)
    else:
        row = None
    if row is not None:
        purpose = None
        if kind == "writing_practice" and isinstance(row.payload, dict):
            raw_purpose = row.payload.get("kind")
            purpose = raw_purpose if isinstance(raw_purpose, str) else None
        entry = _entry(
            row.kind,
            row.id,
            row.title,
            row.summary,
            row.status,
            row.size_bytes,
            row.created_at,
            row.updated_at,
            purpose=purpose,
        )
        detail = dict(entry.view)
        detail["sourceType"] = row.source_type
        if row.kind == "courseware":
            courseware = await db.scalar(
                select(Courseware).where(
                    Courseware.resource_id == row.id, Courseware.user_id == user.id
                )
            )
            if courseware is None:
                raise HTTPException(status_code=404, detail="courseware_not_found")
            pages = await db.scalar(
                select(Courseware.pages).where(Courseware.id == courseware.id)
            )
            detail["courseware"] = _courseware_meta(row, courseware)
            detail["pages"] = pages or []
            detail["payload"] = None
        elif row.kind in {"web_capture", "math_bank_draft"}:
            detail["payload"] = None
        else:
            detail["payload"] = row.payload or {}
        return detail

    if kind == "asset":
        asset = await db.scalar(
            select(Asset).where(Asset.id == row_id, Asset.user_id == user.id)
        )
        if asset is None:
            raise HTTPException(status_code=404, detail="library_not_found")
        entry = _entry(
            "asset",
            asset.id,
            asset.original_name or f"图片 {asset.id}",
            f"{asset.mime} · {asset.size_bytes} 字节",
            asset.ocr_status,
            asset.size_bytes,
            asset.created_at,
            asset.created_at,
        )
        detail = dict(entry.view)
        detail["asset"] = {
            "mime": asset.mime,
            "sizeBytes": asset.size_bytes,
            "sha256": asset.sha256,
            "originalName": asset.original_name,
            "ocrStatus": asset.ocr_status,
            "ocrEngine": asset.ocr_engine,
            "ocrText": asset.ocr_text,
            "ocrAt": _iso(asset.ocr_at) if asset.ocr_at else None,
        }
        return detail

    if kind == "writing_material":
        material = await db.scalar(
            select(WritingMaterial).where(
                WritingMaterial.id == row_id, WritingMaterial.user_id == user.id
            )
        )
        if material is None:
            raise HTTPException(status_code=404, detail="library_not_found")
        entry = _entry(
            "writing_material",
            material.id,
            material.title,
            material.content,
            material.verification,
            _text_bytes(material.content),
            material.created_at,
            material.created_at,
        )
        detail = dict(entry.view)
        detail["material"] = {
            "kind": material.kind,
            "title": material.title,
            "content": material.content,
            "themes": material.themes or [],
            "angles": material.angles or [],
            "origin": material.origin,
            "source": material.source,
            "verification": material.verification,
            "note": material.note,
            "linkedWorkIds": material.linked_work_ids or [],
            "createdAt": _iso(material.created_at),
        }
        return detail

    if kind == "writing_work":
        work = await db.scalar(
            select(WritingWork).where(WritingWork.id == row_id, WritingWork.user_id == user.id)
        )
        if work is None:
            raise HTTPException(status_code=404, detail="library_not_found")
        versions = (
            await db.scalars(
                select(WritingVersion)
                .where(WritingVersion.work_id == work.id)
                .order_by(WritingVersion.version_no)
            )
        ).all()
        size = sum(_text_bytes(version.text) for version in versions)
        entry = _entry(
            "writing_work",
            work.id,
            work.title,
            f"{work.subject} · {work.work_type}",
            "ready",
            size,
            work.created_at,
            work.created_at,
        )
        detail = dict(entry.view)
        detail["work"] = {
            "subject": work.subject,
            "workType": work.work_type,
            "title": work.title,
            "createdAt": _iso(work.created_at),
            "versions": [
                {
                    "id": version.id,
                    "versionNo": version.version_no,
                    "framework": version.framework,
                    "text": version.text,
                    "createdAt": _iso(version.created_at),
                }
                for version in versions
            ],
        }
        return detail

    if kind == "math_note":
        note = await db.scalar(
            select(MathNote).where(MathNote.id == row_id, MathNote.user_id == user.id)
        )
        if note is None:
            raise HTTPException(status_code=404, detail="library_not_found")
        entry = _entry(
            "math_note",
            note.id,
            note.title,
            note.content,
            "saved",
            _text_bytes(note.content),
            note.created_at,
            note.updated_at,
        )
        detail = dict(entry.view)
        detail["note"] = {
            "knowledgeCode": note.knowledge_code,
            "title": note.title,
            "content": note.content,
        }
        return detail

    if kind == "memory":
        memory = await db.scalar(
            select(MemoryItem).where(MemoryItem.id == row_id, MemoryItem.user_id == user.id)
        )
        if memory is None:
            raise HTTPException(status_code=404, detail="library_not_found")
        entry = _entry(
            "memory",
            memory.id,
            memory.title,
            memory.content,
            memory.status,
            _text_bytes(memory.content),
            memory.created_at,
            memory.updated_at,
        )
        detail = dict(entry.view)
        detail["memory"] = {
            "kind": memory.kind,
            "subject": memory.subject,
            "title": memory.title,
            "content": memory.content,
            "metadata": memory.meta,
            "sourceType": memory.source_type,
            "sourceId": memory.source_id,
            "status": memory.status,
            "lastErrorCode": memory.last_error_code,
        }
        return detail

    if kind == "coach_session":
        session = await db.scalar(
            select(CoachSession).where(
                CoachSession.id == row_id, CoachSession.user_id == user.id
            )
        )
        if session is None:
            raise HTTPException(status_code=404, detail="library_not_found")
        messages = (
            await db.scalars(
                select(CoachMessage)
                .where(CoachMessage.session_id == session.id, CoachMessage.user_id == user.id)
                .order_by(CoachMessage.id)
            )
        ).all()
        size = sum(_text_bytes(message.content) for message in messages)
        entry = _entry(
            "coach_session",
            session.id,
            session.title,
            None,
            "active",
            size,
            session.created_at,
            session.updated_at,
        )
        detail = dict(entry.view)
        detail["session"] = {
            "title": session.title,
            "createdAt": _iso(session.created_at),
            "updatedAt": _iso(session.updated_at),
            "messages": [
                {
                    "id": message.id,
                    "role": message.role,
                    "content": message.content,
                    "meta": message.meta or {},
                    "createdAt": _iso(message.created_at),
                }
                for message in messages
            ],
        }
        return detail

    raise HTTPException(status_code=404, detail="library_not_found")


def _download_name(value: str | None, fallback: str, extension: str) -> str:
    cleaned = "".join(
        character
        for character in (value or "").strip()
        if character >= " " and character not in '"\\/;'
    ).strip(". ")
    if not cleaned:
        cleaned = fallback
    if not cleaned.lower().endswith(extension):
        cleaned += extension
    return cleaned[:180]


def _content_disposition(filename: str, fallback: str) -> str:
    ascii_name = "".join(
        character
        if character.isascii() and (character.isalnum() or character in "._-")
        else "_"
        for character in filename
    ).strip("._-")
    if not ascii_name:
        ascii_name = fallback
    return (
        f'attachment; filename="{ascii_name}"; '
        f"filename*=UTF-8''{quote(filename, safe='')}"
    )


def _download_headers(filename: str, fallback: str, *, svg: bool = False) -> dict[str, str]:
    headers = {
        "Cache-Control": "private, max-age=3600",
        "Content-Disposition": _content_disposition(filename, fallback),
        "X-Content-Type-Options": "nosniff",
    }
    if svg:
        headers["Content-Security-Policy"] = "sandbox"
    return headers


@router.get("/{resource_id}/download")
async def download_library_item(
    resource_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    kind, row_id = decode_library_id(resource_id)
    if kind not in DOWNLOADABLE_KINDS:
        raise HTTPException(status_code=422, detail="library_download_unsupported")
    if kind == "asset":
        asset = await db.scalar(
            select(Asset).where(Asset.id == row_id, Asset.user_id == user.id)
        )
        if asset is None:
            raise HTTPException(status_code=404, detail="library_not_found")
        try:
            content = await storage.get_blob(db, asset.id)
        except storage.StorageError:
            raise HTTPException(status_code=404, detail="library_not_found") from None
        filename = _download_name(
            asset.original_name,
            f"asset-{asset.id}{storage.ALLOWED_MIME.get(asset.mime, '.bin')}",
            storage.ALLOWED_MIME.get(asset.mime, ".bin"),
        )
        return Response(
            content=content,
            media_type=asset.mime,
            headers=_download_headers(filename, f"asset-{asset.id}"),
        )
    row = await _owned_resource(db, "function_plot", row_id, user)
    svg = (row.payload or {}).get("svg") if isinstance(row.payload, dict) else None
    if not isinstance(svg, str) or not svg.strip():
        raise HTTPException(status_code=404, detail="library_download_unavailable")
    try:
        sanitized = sanitize_svg(svg)
    except SanitizeError:
        raise HTTPException(status_code=404, detail="library_download_unavailable") from None
    filename = _download_name(row.title, f"function-plot-{row.id}.svg", ".svg")
    return Response(
        content=sanitized.encode("utf-8"),
        media_type="image/svg+xml",
        headers=_download_headers(filename, f"function-plot-{row.id}.svg", svg=True),
    )


@router.get("/{resource_id}")
async def get_library_item(
    resource_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    kind, row_id = decode_library_id(resource_id)
    return await library_detail(db, user, kind, row_id)


def _payload_model(kind: str, payload: dict[str, Any]):
    if kind == "function_plot":
        model = FunctionPlotPayload
    elif kind == "calculation":
        model = CalculationPayload
    else:
        model = WritingPracticePayload
    try:
        return model.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="library_payload_invalid") from exc


def _payload_summary(kind: str, payload: dict[str, Any]) -> str:
    if kind == "function_plot":
        return "f(x): " + "；".join(payload.get("functions") or [])
    if kind == "writing_practice":
        return _short(str(payload.get("content") or "")) or ""
    return f"{payload.get('expression', '')} = {payload.get('result', '')}"


def _canonical_annotation(document: dict[str, Any]) -> dict[str, Any]:
    items = document.get("items")
    if not isinstance(items, list):
        return document
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("step") is None:
            item.pop("step", None)
        for key in ("start", "end"):
            point = item.get(key)
            if isinstance(point, dict) and point.get("pointerType") is None:
                point.pop("pointerType", None)
        points = item.get("points")
        if isinstance(points, list):
            for point in points:
                if isinstance(point, dict) and point.get("pointerType") is None:
                    point.pop("pointerType", None)
    return document


@router.post("", status_code=201)
async def create_library_item(
    body: LibraryCreateIn,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    payload_model = _payload_model(body.kind, body.payload)
    payload = payload_model.model_dump(by_alias=True, mode="json")
    if body.kind == "function_plot":
        state = payload.get("state")
        if isinstance(state, dict) and state.get("annotation") is None:
            state.pop("annotation", None)
        annotation = state.get("annotation") if isinstance(state, dict) else None
        if annotation is not None:
            annotation = _canonical_annotation(annotation)
            state["annotation"] = annotation
            annotation_bytes = len(
                json.dumps(annotation, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            )
            if annotation_bytes > MAX_ANNOTATION_BYTES:
                raise HTTPException(status_code=413, detail="library_annotation_too_large")
    if body.kind == "function_plot" and payload.get("svg"):
        try:
            payload["svg"] = sanitize_svg(payload["svg"])
        except SanitizeError as exc:
            raise HTTPException(status_code=422, detail="library_svg_unsafe") from exc
    size_bytes = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    if size_bytes > MAX_RESOURCE_PAYLOAD_BYTES:
        raise HTTPException(status_code=413, detail="library_payload_too_large")
    summary = _payload_summary(body.kind, payload)

    scope = f"library.save:{user.id}"
    fingerprint_payload = body.model_dump(by_alias=True, mode="json")
    if idempotency_key:
        try:
            cached = await idempotency.replay(scope, idempotency_key, fingerprint_payload)
        except IdempotencyConflict:
            raise HTTPException(status_code=422, detail="idempotency_key_conflict") from None
        if cached is not None:
            return JSONResponse(content=cached, status_code=201)

    usage = await storage_quota.storage_usage(db, user.id)
    used_bytes = storage_quota.total_bytes(usage)
    limit_bytes = storage_quota.storage_limit_bytes(user.plan)
    if used_bytes + size_bytes > limit_bytes:
        return storage_error_response(used_bytes, limit_bytes)

    row = LibraryResource(
        user_id=user.id,
        kind=body.kind,
        title=body.title,
        summary=summary,
        status="ready",
        size_bytes=size_bytes,
        source_type="manual",
        payload=payload,
        updated_at=datetime.now(timezone.utc),
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    detail = await library_detail(db, user, body.kind, row.id)
    if idempotency_key:
        await idempotency.store(scope, idempotency_key, fingerprint_payload, detail)
    return detail


def _check_updated_at(row: LibraryResource, client_value: str | None) -> None:
    if client_value is not None and client_value != _iso(row.updated_at):
        raise HTTPException(status_code=409, detail="library_version_conflict")


def _version_conflict() -> HTTPException:
    return HTTPException(status_code=409, detail="library_version_conflict")


async def _ensure_content_quota(
    db: AsyncSession, user: CurrentUser, delta: int
) -> JSONResponse | None:
    if delta <= 0:
        return None
    usage = await storage_quota.storage_usage(db, user.id)
    used_bytes = storage_quota.total_bytes(usage)
    limit_bytes = storage_quota.storage_limit_bytes(user.plan)
    if used_bytes + delta > limit_bytes:
        return storage_error_response(used_bytes, limit_bytes)
    return None


@router.patch("/{resource_id}")
async def patch_library_item(
    resource_id: str,
    body: LibraryPatchIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Any:
    kind, row_id = decode_library_id(resource_id)
    if kind not in RENAMABLE_KINDS:
        raise HTTPException(status_code=422, detail="library_not_renamable")
    provided = body.model_dump(exclude_unset=True)
    if not provided:
        raise HTTPException(status_code=422, detail="library_patch_empty")
    allowed = PATCHABLE_FIELDS[kind]
    if set(provided) - allowed:
        raise HTTPException(status_code=422, detail="library_patch_unsupported")
    if not set(provided) - {"updated_at"}:
        raise HTTPException(status_code=422, detail="library_patch_empty")
    if provided.get("title", "kept") is None:
        raise HTTPException(status_code=422, detail="library_patch_unsupported")
    if provided.get("content", "kept") is None:
        raise HTTPException(status_code=422, detail="library_patch_unsupported")
    if provided.get("payload", "kept") is None:
        raise HTTPException(status_code=422, detail="library_patch_unsupported")

    if kind in RESOURCE_KINDS:
        row = await _owned_resource(db, kind, row_id, user)
        client_version = provided.get("updated_at")
        if kind == "writing_practice" and "payload" in provided and client_version is None:
            raise HTTPException(status_code=409, detail="library_version_required")
        _check_updated_at(row, client_version)
        if kind == "writing_practice" and "payload" in provided:
            payload = body.payload.model_dump(by_alias=True, mode="json")
            size_bytes = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
            if size_bytes > MAX_RESOURCE_PAYLOAD_BYTES:
                raise HTTPException(status_code=413, detail="library_payload_too_large")
            quota_error = await _ensure_content_quota(
                db, user, size_bytes - int(row.size_bytes or 0)
            )
            if quota_error is not None:
                return quota_error
            values: dict[str, Any] = {
                "payload": payload,
                "summary": _payload_summary(kind, payload),
                "size_bytes": size_bytes,
                "updated_at": datetime.now(timezone.utc),
            }
            if "title" in provided:
                values["title"] = provided["title"]
            result = await db.execute(
                update(LibraryResource)
                .where(
                    LibraryResource.id == row.id,
                    LibraryResource.user_id == user.id,
                    LibraryResource.kind == "writing_practice",
                    LibraryResource.updated_at == row.updated_at,
                )
                .values(**values)
            )
            if result.rowcount != 1:
                await db.rollback()
                raise _version_conflict()
            await db.commit()
            await db.refresh(row)
            return await library_detail(db, user, kind, row_id)
        if "title" in provided:
            row.title = provided["title"]
        row.updated_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(row)
        return await library_detail(db, user, kind, row_id)

    if kind == "writing_material":
        material = await db.scalar(
            select(WritingMaterial).where(
                WritingMaterial.id == row_id,
                WritingMaterial.user_id == user.id,
                WritingMaterial.verification != "failed",
            )
        )
        if material is None:
            raise HTTPException(status_code=404, detail="library_not_found")
        old_content = material.content or ""
        old_themes = list(material.themes or [])
        if "content" in provided:
            quota_error = await _ensure_content_quota(
                db,
                user,
                len(provided["content"].encode("utf-8")) - len(old_content.encode("utf-8")),
            )
            if quota_error is not None:
                return quota_error
        values = {
            key: provided[key]
            for key in ("title", "content", "themes", "angles", "source", "note")
            if key in provided
        }
        result = await db.execute(
            update(WritingMaterial)
            .where(
                WritingMaterial.id == material.id,
                WritingMaterial.user_id == user.id,
                WritingMaterial.verification != "failed",
                WritingMaterial.content == old_content,
            )
            .values(**values)
        )
        if result.rowcount != 1:
            await db.rollback()
            raise _version_conflict()
        await db.refresh(material)
        content_changed = "content" in provided and provided["content"] != old_content
        themes_changed = "themes" in provided and list(provided["themes"] or []) != old_themes
        if content_changed or themes_changed:
            await sync_material_memory(db, user, material)
        await db.commit()
        await db.refresh(material)
        return await library_detail(db, user, kind, row_id)

    work = await db.scalar(
        select(WritingWork).where(WritingWork.id == row_id, WritingWork.user_id == user.id)
    )
    if work is None:
        raise HTTPException(status_code=404, detail="library_not_found")
    old_title = work.title
    result = await db.execute(
        update(WritingWork)
        .where(
            WritingWork.id == work.id,
            WritingWork.user_id == user.id,
            WritingWork.title == old_title,
        )
        .values(title=provided["title"])
    )
    if result.rowcount != 1:
        await db.rollback()
        raise _version_conflict()
    await db.commit()
    await db.refresh(work)
    return await library_detail(db, user, kind, row_id)


@router.delete("/{resource_id}", status_code=204)
async def delete_library_item(
    resource_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    kind, row_id = decode_library_id(resource_id)
    if kind not in DELETABLE_KINDS:
        raise HTTPException(status_code=422, detail="library_not_deletable")
    if kind in {"web_capture", "math_bank_draft"}:
        await lock_resource_write(db, User, user.id)
    if kind == "writing_material":
        material = await db.scalar(
            select(WritingMaterial).where(
                WritingMaterial.id == row_id,
                WritingMaterial.user_id == user.id,
                WritingMaterial.verification != "failed",
            )
        )
        if material is None:
            raise HTTPException(status_code=404, detail="library_not_found")
        await delete_source_memory(db, user.id, MATERIAL_SOURCE_TYPE, material.id)
        await db.delete(material)
        await db.commit()
        return
    if kind == "writing_work":
        work = await db.scalar(
            select(WritingWork).where(WritingWork.id == row_id, WritingWork.user_id == user.id)
        )
        if work is None:
            raise HTTPException(status_code=404, detail="library_not_found")
        active_jobs = (
            await db.scalars(
                select(Job).where(
                    Job.user_id == user.id,
                    Job.status.in_(("pending", "running")),
                )
            )
        ).all()
        for job in active_jobs:
            params = job.params if isinstance(job.params, dict) else {}
            if params.get("workId") == work.id or params.get("work_id") == work.id:
                raise HTTPException(status_code=409, detail="work_has_active_job")
        version_ids = list(
            await db.scalars(
                select(WritingVersion.id).where(WritingVersion.work_id == work.id)
            )
        )
        if version_ids:
            await db.execute(
                delete(WritingFeedback).where(WritingFeedback.version_id.in_(version_ids))
            )
            await db.execute(
                delete(WritingVersion).where(WritingVersion.work_id == work.id)
            )
        await db.delete(work)
        await db.commit()
        return
    row = await _owned_resource(db, kind, row_id, user)
    if kind == "web_capture":
        drafts = (await db.scalars(select(LibraryResource).where(
            LibraryResource.user_id == user.id, LibraryResource.kind == "math_bank_draft",
        ))).all()
        if any(
            row.id in (draft.payload or {}).get("capture_ids", [])
            and not (
                (draft.payload or {}).get("submitted_at") is not None
                and (draft.payload or {}).get("review_draft_id") is not None
            )
            for draft in drafts
        ):
            raise HTTPException(409, "web_capture_used_by_draft")
    if kind == "math_bank_draft" and (row.payload or {}).get("submitted_at") is not None and (row.payload or {}).get("review_draft_id") is None:
        raise HTTPException(409, "intake_draft_submitted")
    if kind == "courseware":
        await db.execute(
            delete(Courseware).where(
                Courseware.resource_id == row.id, Courseware.user_id == user.id
            )
        )
    await db.delete(row)
    await db.commit()
