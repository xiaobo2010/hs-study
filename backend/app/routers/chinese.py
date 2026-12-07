from __future__ import annotations

import io
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Any
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import quota
from app.core import idempotency, pdf_export, storage_quota
from app.core.deps import CurrentUser, apply_cursor, apply_user_scope, get_current_user
from app.core.idempotency import IdempotencyConflict
from app.core.text import anomaly_count, lcs_diff, normalize_text
from app.db.engine import get_db
from app.models import (
    Attempt,
    ContentItem,
    ReviewTask,
    WritingFeedback,
    WritingMaterial,
    WritingVersion,
    WritingWork,
)
from app.routers.jobs import create_job
from app.schemas.chinese import (
    CompositionSubmitIn,
    CompositionTopicOut,
    DictationAttemptIn,
    DictationAttemptOut,
    DictationCatalogEntryOut,
    DictationDueItemOut,
    DictationGenreClass,
    DictationItemOut,
    FrameworkReviewIn,
    MaterialGenerateIn,
    MaterialCollectIn,
    MaterialIn,
    MaterialOut,
    MaterialPatchIn,
    OutlineIn,
    WritingFeedbackOut,
    WritingVersionOut,
    WritingWorkOut,
)
from app.schemas.jobs import JobAccepted
from app.services.dictation_catalog import build_catalog, classify
from app.services.library import lock_resource_write
from app.services.material_collect import (
    MaterialCardInvalid,
    MaterialCardNotFound,
    MaterialCollectConflict,
    MaterialStorageExceeded,
    collect_card,
    uncollect_card,
)
from app.services.memory_sync import (
    MATERIAL_SOURCE_TYPE,
    delete_source_memory,
    sync_material_memory,
)
from app.services.today_cache import invalidate as invalidate_today_cache
from app.services.web_search import WebSearchError, validate_public_url

router = APIRouter(prefix="/chinese", tags=["chinese"])

DICTATION_KINDS = ("dictation", "context", "word_meaning", "translation")
PHENOMENON_KINDS = ("word_meaning", "translation")


def _expected_text(item: ContentItem) -> str:
    answer = item.answer or {}
    text = answer.get("text") or answer.get("reference") or ""
    if not text and answer.get("meanings"):
        text = "；".join(str(meaning) for meaning in answer["meanings"])
    return text


def _item_source(item: ContentItem) -> str:
    stem = item.stem or {}
    return stem.get("source") or stem.get("title") or ""


def _material_out(material: WritingMaterial) -> MaterialOut:
    return MaterialOut(
        id=material.id,
        kind=material.kind,
        title=material.title,
        content=material.content,
        themes=material.themes or [],
        angles=material.angles or [],
        origin=material.origin,
        source=material.source,
        verification=material.verification,
        note=material.note,
        linked_work_ids=material.linked_work_ids or [],
        wenshu_card_id=material.wenshu_card_id,
        created_at=material.created_at,
    )


def _storage_error_response(used_bytes: int, limit_bytes: int) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {
            "code": "storage_quota_exceeded",
            "message": "storage quota exceeded",
            "request_id": uuid.uuid4().hex,
            "detail": {"usedBytes": used_bytes, "limitBytes": limit_bytes},
        }
    }
    return JSONResponse(body, status_code=413)


async def _used_bytes(db: AsyncSession, user_id: int) -> int:
    usage = await storage_quota.storage_usage(db, user_id)
    return storage_quota.total_bytes(usage)


def _versions_grouped(versions: list[WritingVersion]) -> dict[int, list[WritingVersion]]:
    grouped: dict[int, list[WritingVersion]] = {}
    for version in versions:
        grouped.setdefault(version.work_id, []).append(version)
    return grouped


async def _load_versions(db: AsyncSession, work_ids: list[int]) -> dict[int, list[WritingVersion]]:
    if not work_ids:
        return {}
    rows = (
        await db.execute(
            select(WritingVersion)
            .where(WritingVersion.work_id.in_(work_ids))
            .order_by(WritingVersion.version_no)
        )
    ).scalars().all()
    return _versions_grouped(list(rows))


def _feedback_out(feedback: WritingFeedback) -> WritingFeedbackOut:
    return WritingFeedbackOut(
        score=feedback.score,
        dimensions=feedback.dimensions or [],
        paragraph_notes=feedback.paragraph_notes or [],
        overall=feedback.overall,
    )


async def _load_feedbacks(db: AsyncSession, version_ids: list[int]) -> dict[int, WritingFeedbackOut]:
    if not version_ids:
        return {}
    rows = (
        await db.execute(
            select(WritingFeedback)
            .where(WritingFeedback.version_id.in_(version_ids))
            .order_by(WritingFeedback.created_at.desc(), WritingFeedback.id.desc())
        )
    ).scalars().all()
    feedbacks: dict[int, WritingFeedbackOut] = {}
    for row in rows:
        feedbacks.setdefault(row.version_id, _feedback_out(row))
    return feedbacks


def _work_out(
    work: WritingWork,
    versions: list[WritingVersion],
    feedbacks: dict[int, WritingFeedbackOut],
) -> WritingWorkOut:
    version_outs: list[WritingVersionOut] = []
    for version in versions:
        version_out = WritingVersionOut.model_validate(version)
        version_out.feedback = feedbacks.get(version.id)
        version_outs.append(version_out)
    return WritingWorkOut(
        id=work.id,
        subject=work.subject,
        work_type=work.work_type,
        title=work.title,
        created_at=work.created_at,
        versions=version_outs,
    )


async def _enqueue(
    db: AsyncSession,
    user: CurrentUser,
    kind: str,
    params: dict,
    scope: str,
    idempotency_key: str | None,
) -> JobAccepted:
    allowed, _, _ = await quota.peek(db, user.id, user.plan)
    if not allowed:
        raise HTTPException(status_code=429, detail="AI_QUOTA_EXCEEDED")
    if idempotency_key:
        try:
            cached = await idempotency.replay(scope, idempotency_key, params)
        except IdempotencyConflict:
            raise HTTPException(status_code=422, detail="idempotency_key_conflict") from None
        if cached is not None:
            return JobAccepted(job_id=cached["jobId"], status=cached["status"])
    job = await create_job(db, user, kind, params)
    accepted = JobAccepted(job_id=job.id, status=job.status)
    if idempotency_key:
        await idempotency.store(
            scope, idempotency_key, params, {"jobId": job.id, "status": job.status}
        )
    return accepted


@router.get("/composition/topics", response_model=list[CompositionTopicOut])
async def list_topics(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[CompositionTopicOut]:
    stmt = select(ContentItem).where(ContentItem.subject == "chinese", ContentItem.kind == "writing_prompt", ContentItem.verification_status != "failed")
    stmt = apply_cursor(stmt, ContentItem, cursor, limit)
    items = (await db.execute(stmt)).scalars().all()
    result: list[CompositionTopicOut] = []
    for item in items:
        stem = item.stem or {}
        result.append(
            CompositionTopicOut(
                id=str(item.id),
                material=stem.get("material", ""),
                requirements=stem.get("requirements", []),
                angle_hints=stem.get("angle_hints", []),
                ai_generated=item.source_type == "ai_generated",
            )
        )
    return result


@router.post("/composition/framework-review", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED)
async def framework_review(
    payload: FrameworkReviewIn,
    user: CurrentUser = Depends(get_current_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
) -> JobAccepted:
    params = payload.model_dump(by_alias=True)
    await _reject_removed_materials(db, user, payload.material_ids)
    return await _enqueue(
        db,
        user,
        "composition.framework_review",
        params,
        f"composition_framework_review:{user.id}",
        idempotency_key,
    )


@router.post("/composition/outline", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED)
async def composition_outline(
    payload: OutlineIn,
    user: CurrentUser = Depends(get_current_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
) -> JobAccepted:
    params = payload.model_dump(by_alias=True)
    await _reject_removed_materials(db, user, payload.material_ids)
    return await _enqueue(
        db,
        user,
        "composition.outline",
        params,
        f"composition_outline:{user.id}",
        idempotency_key,
    )


async def _reject_removed_materials(
    db: AsyncSession, user: CurrentUser, material_ids: list[int] | None
) -> None:
    if not material_ids:
        return
    stmt = apply_user_scope(select(WritingMaterial.id), WritingMaterial, user).where(
        WritingMaterial.id.in_(material_ids), WritingMaterial.verification == "failed"
    )
    if await db.scalar(stmt) is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="material_not_found")


async def _review_material_summaries(
    db: AsyncSession, user: CurrentUser, material_ids: list[int] | None
) -> list[dict[str, Any]] | None:
    if not material_ids:
        return None
    stmt = apply_user_scope(select(WritingMaterial), WritingMaterial, user).where(
        WritingMaterial.id.in_(material_ids), WritingMaterial.verification != "failed"
    )
    rows = (await db.execute(stmt)).scalars().all()
    found = {row.id: row for row in rows}
    if len(found) != len(set(material_ids)):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="material_not_found")
    return [
        {
            "id": material_id,
            "title": found[material_id].title,
            "source": found[material_id].source,
            "verification": found[material_id].verification,
        }
        for material_id in material_ids
    ]


@router.post("/composition/submit", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED)
async def composition_submit(
    payload: CompositionSubmitIn,
    user: CurrentUser = Depends(get_current_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
) -> JobAccepted:
    params = payload.model_dump(by_alias=True)
    materials = await _review_material_summaries(db, user, payload.material_ids)
    if materials is not None:
        params["materials"] = materials
    return await _enqueue(
        db,
        user,
        "composition.review",
        params,
        f"composition_submit:{user.id}",
        idempotency_key,
    )


@router.get("/materials", response_model=list[MaterialOut])
async def list_materials(
    theme: str | None = Query(default=None),
    kind: str | None = Query(default=None),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MaterialOut]:
    stmt = apply_user_scope(select(WritingMaterial), WritingMaterial, user).where(
        WritingMaterial.verification != "failed",
        WritingMaterial.uncollected_at.is_(None),
    )
    if kind:
        stmt = stmt.where(WritingMaterial.kind == kind)
    if not theme:
        materials = (await db.execute(apply_cursor(stmt, WritingMaterial, cursor, limit))).scalars().all()
        return [_material_out(material) for material in materials]
    result: list[MaterialOut] = []
    page_cursor = cursor
    while len(result) < limit:
        chunk = (await db.execute(apply_cursor(stmt, WritingMaterial, page_cursor, 100))).scalars().all()
        if not chunk:
            break
        for material in chunk:
            if theme in (material.themes or []):
                result.append(_material_out(material))
                if len(result) == limit:
                    break
        page_cursor = str(chunk[-1].id)
    return result


@router.get("/materials/collected", response_model=list[MaterialOut])
async def list_collected_materials(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MaterialOut]:
    stmt = apply_user_scope(select(WritingMaterial), WritingMaterial, user).where(
        WritingMaterial.wenshu_card_id.is_not(None),
        WritingMaterial.verification != "failed",
        WritingMaterial.uncollected_at.is_(None),
    ).order_by(WritingMaterial.id)
    materials = (await db.execute(stmt)).scalars().all()
    return [_material_out(material) for material in materials]


@router.post("/materials/collect", response_model=MaterialOut)
async def collect_material_card(
    payload: MaterialCollectIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MaterialOut:
    _validate_web_source(payload)
    try:
        material = await collect_card(db, user, payload)
    except MaterialCardNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="material_card_not_found"
        ) from None
    except MaterialCardInvalid:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="material_card_invalid"
        ) from None
    except MaterialCollectConflict:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="material_legacy_conflict"
        ) from None
    except MaterialStorageExceeded as exc:
        return _storage_error_response(exc.used, exc.limit)
    return _material_out(material)


@router.delete("/materials/collect/{card_id}", status_code=status.HTTP_204_NO_CONTENT)
async def uncollect_material_card(
    card_id: str = Path(min_length=1, max_length=128),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await uncollect_card(db, user.id, card_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _validate_web_source(payload: MaterialIn) -> None:
    if payload.origin != "web":
        return
    if not payload.title.strip() or not payload.content.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="material_content_required"
        )
    try:
        payload.source = validate_public_url(payload.source or "")
    except WebSearchError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="material_source_invalid"
        ) from None


@router.post("/materials", response_model=MaterialOut)
async def create_material(
    payload: MaterialIn,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MaterialOut:
    _validate_web_source(payload)
    await lock_resource_write(db, WritingMaterial, user.id)
    scope = f"material.save:{user.id}"
    fingerprint_payload = payload.model_dump(by_alias=True, mode="json")
    if idempotency_key:
        try:
            cached = await idempotency.replay(scope, idempotency_key, fingerprint_payload)
        except IdempotencyConflict:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="idempotency_key_conflict"
            ) from None
        if cached is not None:
            return JSONResponse(content=cached, status_code=status.HTTP_200_OK)
    if payload.origin == "web":
        existing = (
            await db.execute(
                select(WritingMaterial)
                .where(
                    WritingMaterial.user_id == user.id,
                    WritingMaterial.origin == "web",
                    WritingMaterial.source == payload.source,
                    WritingMaterial.content == payload.content,
                    WritingMaterial.verification != "failed",
                )
                .order_by(WritingMaterial.id)
                .limit(1)
            )
        ).scalar_one_or_none()
        if existing is not None:
            if idempotency_key:
                await idempotency.store(
                    scope,
                    idempotency_key,
                    fingerprint_payload,
                    _material_out(existing).model_dump(mode="json", by_alias=True),
                )
            return _material_out(existing)
    write_bytes = len(payload.content.encode("utf-8"))
    used_bytes = await _used_bytes(db, user.id)
    limit_bytes = storage_quota.storage_limit_bytes(user.plan)
    if used_bytes + write_bytes > limit_bytes:
        return _storage_error_response(used_bytes, limit_bytes)
    material = WritingMaterial(
        user_id=user.id,
        kind=payload.kind,
        title=payload.title,
        content=payload.content,
        themes=payload.themes,
        angles=payload.angles,
        origin=payload.origin,
        source=payload.source,
        verification="unverified",
        note=payload.note,
    )
    db.add(material)
    await db.flush()
    await sync_material_memory(db, user, material)
    await db.commit()
    await db.refresh(material)
    if idempotency_key:
        await idempotency.store(
            scope,
            idempotency_key,
            fingerprint_payload,
            _material_out(material).model_dump(mode="json", by_alias=True),
        )
    return _material_out(material)


@router.post("/materials/generate", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED)
async def generate_material(
    payload: MaterialGenerateIn,
    user: CurrentUser = Depends(get_current_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
) -> JobAccepted:
    params = {"theme": payload.theme, "angle": payload.angle}
    return await _enqueue(
        db,
        user,
        "composition.material_generate",
        params,
        f"material_generate:{user.id}",
        idempotency_key,
    )


async def _own_material(db: AsyncSession, user: CurrentUser, material_id: int) -> WritingMaterial:
    stmt = apply_user_scope(select(WritingMaterial), WritingMaterial, user).where(
        WritingMaterial.id == material_id, WritingMaterial.verification != "failed"
    )
    material = (await db.execute(stmt)).scalar_one_or_none()
    if material is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="material_not_found")
    return material


@router.patch("/materials/{material_id}", response_model=MaterialOut)
async def update_material(
    material_id: int,
    payload: MaterialPatchIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MaterialOut:
    await lock_resource_write(db, WritingMaterial, user.id)
    material = await _own_material(db, user, material_id)
    fields = payload.model_dump(exclude_unset=True)
    new_content = fields.get("content")
    old_content = material.content
    old_themes = list(material.themes or [])
    if new_content is not None and new_content != material.content:
        delta = len(new_content.encode("utf-8")) - len((material.content or "").encode("utf-8"))
        if delta > 0:
            used_bytes = await _used_bytes(db, user.id)
            limit_bytes = storage_quota.storage_limit_bytes(user.plan)
            if used_bytes + delta > limit_bytes:
                return _storage_error_response(used_bytes, limit_bytes)
    for key, value in fields.items():
        setattr(material, key, value)
    content_changed = fields.get("content") is not None and fields["content"] != old_content
    themes_changed = fields.get("themes") is not None and list(fields["themes"]) != old_themes
    if (content_changed or themes_changed) and material.uncollected_at is None:
        await sync_material_memory(db, user, material)
    await db.commit()
    await db.refresh(material)
    return _material_out(material)


@router.delete("/materials/{material_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_material(
    material_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await lock_resource_write(db, WritingMaterial, user.id)
    material = await _own_material(db, user, material_id)
    await delete_source_memory(db, user.id, MATERIAL_SOURCE_TYPE, material.id)
    await db.delete(material)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/materials/{material_id}/verify", response_model=JobAccepted, status_code=status.HTTP_202_ACCEPTED)
async def verify_material(
    material_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JobAccepted:
    await _own_material(db, user, material_id)
    job = await create_job(db, user, "composition.material_verify", {"materialId": material_id})
    return JobAccepted(job_id=job.id, status=job.status)


@router.get("/works", response_model=list[WritingWorkOut])
async def list_works(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[WritingWorkOut]:
    stmt = apply_user_scope(select(WritingWork), WritingWork, user)
    stmt = apply_cursor(stmt, WritingWork, cursor, limit)
    works = (await db.execute(stmt)).scalars().all()
    grouped = await _load_versions(db, [work.id for work in works])
    version_ids = [version.id for versions in grouped.values() for version in versions]
    feedbacks = await _load_feedbacks(db, version_ids)
    return [_work_out(work, grouped.get(work.id, []), feedbacks) for work in works]


@router.get("/works/{work_id}/export")
async def export_work(
    work_id: int,
    format: str = Query(default="docx"),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    stmt = apply_user_scope(select(WritingWork), WritingWork, user).where(WritingWork.id == work_id)
    work = (await db.execute(stmt)).scalar_one_or_none()
    if work is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="work_not_found")
    versions = (
        await db.execute(
            select(WritingVersion)
            .where(WritingVersion.work_id == work.id)
            .order_by(WritingVersion.version_no)
        )
    ).scalars().all()
    if format == "md":
        blocks = [f"# {work.title}"]
        for version in versions:
            blocks.append(f"## 第 {version.version_no} 版\n\n{version.text or ''}")
        return Response(
            content="\n\n".join(blocks) + "\n",
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="work-{work.id}.md"'},
        )
    if format == "docx":
        return Response(
            content=_build_docx(work, list(versions)),
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={"Content-Disposition": f'attachment; filename="work-{work.id}.docx"'},
        )
    if format == "pdf":
        try:
            content = pdf_export.build_work_pdf(
                work.title, [(v.version_no, v.text) for v in versions]
            )
        except pdf_export.PdfFontUnavailable:
            raise HTTPException(status_code=400, detail="pdf_font_unavailable") from None
        return Response(
            content=content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="work-{work.id}.pdf"'},
        )
    raise HTTPException(status_code=400, detail="export_unsupported_format")


def _paragraph(text: str) -> str:
    return f'<w:p><w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'


def _build_docx(work: WritingWork, versions: list[WritingVersion]) -> bytes:
    paragraphs = [_paragraph(work.title)]
    for version in versions:
        paragraphs.append(_paragraph(f"第 {version.version_no} 版"))
        for line in (version.text or "").splitlines() or [""]:
            paragraphs.append(_paragraph(line))
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(paragraphs)}"
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr>'
        "</w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    relationships = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", relationships)
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


@router.get("/works/{work_id}", response_model=WritingWorkOut)
async def read_work(
    work_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> WritingWorkOut:
    stmt = apply_user_scope(select(WritingWork), WritingWork, user).where(WritingWork.id == work_id)
    work = (await db.execute(stmt)).scalar_one_or_none()
    if work is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="work_not_found")
    versions = (
        await db.execute(
            select(WritingVersion)
            .where(WritingVersion.work_id == work.id)
            .order_by(WritingVersion.version_no)
        )
    ).scalars().all()
    feedbacks = await _load_feedbacks(db, [version.id for version in versions])
    return _work_out(work, list(versions), feedbacks)


def _dictation_item_out(item: ContentItem) -> DictationItemOut:
    stem = item.stem or {}
    answer = item.answer or {}
    category = classify(stem)
    return DictationItemOut(
        id=str(item.id),
        source=stem.get("source", ""),
        hint=stem.get("hint", ""),
        answer=answer.get("text", "") or _expected_text(item),
        common_errors=answer.get("common_errors", []),
        difficulty=item.difficulty,
        piece=category.piece,
        volume=category.volume,
        module=category.volume,
        unit=category.unit,
        lesson=category.lesson,
        genre_class=category.genre_class,
    )


@router.get("/dictation/catalog", response_model=list[DictationCatalogEntryOut])
async def dictation_catalog(
    kind: str = Query(default="context"),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DictationCatalogEntryOut]:
    if kind not in DICTATION_KINDS:
        raise HTTPException(status_code=422, detail="invalid_dictation_kind")
    stmt = (
        select(
            ContentItem.stem["title"].as_string(),
            ContentItem.stem["module"].as_string(),
            ContentItem.stem["genre"].as_string(),
        )
        .where(
            ContentItem.subject == "chinese",
            ContentItem.kind == kind,
            ContentItem.verification_status != "failed",
        )
        .distinct()
    )
    rows = (await db.execute(stmt)).all()
    return [
        DictationCatalogEntryOut(
            piece=entry.piece,
            author=entry.author,
            volume=entry.volume,
            module=entry.volume,
            unit=entry.unit,
            lesson=entry.lesson,
            genre_class=entry.genre_class,
        )
        for entry in build_catalog((row[0], row[1], row[2]) for row in rows)
    ]


async def _classified_queue_items(
    db: AsyncSession,
    stmt,
    cursor: str | None,
    limit: int,
    module: str | None,
    genre: str | None,
    piece: str | None,
) -> list[ContentItem]:
    selected: list[ContentItem] = []
    page_cursor = cursor
    while len(selected) < limit:
        chunk = (await db.execute(apply_cursor(stmt, ContentItem, page_cursor, 100))).scalars().all()
        if not chunk:
            break
        for item in chunk:
            category = classify(item.stem)
            if module is not None and category.volume != module:
                continue
            if genre is not None and category.genre_class != genre:
                continue
            if piece is not None and category.piece != piece:
                continue
            selected.append(item)
            if len(selected) == limit:
                break
        page_cursor = str(chunk[-1].id)
    return selected


@router.get("/dictation/queue", response_model=list[DictationItemOut])
async def dictation_queue(
    kind: str = Query(default="dictation"),
    scope: str | None = Query(default=None),
    phenomenon: str | None = Query(default=None),
    difficulty: int | None = Query(default=None, ge=1, le=3),
    volume: str | None = Query(default=None),
    module: str | None = Query(default=None),
    genre: DictationGenreClass | None = Query(default=None),
    piece: str | None = Query(default=None),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DictationItemOut]:
    if kind not in DICTATION_KINDS:
        raise HTTPException(status_code=422, detail="invalid_dictation_kind")
    stmt = select(ContentItem).where(ContentItem.subject == "chinese", ContentItem.kind == kind, ContentItem.verification_status != "failed")
    if difficulty is not None:
        stmt = stmt.where(ContentItem.difficulty == difficulty)
    if scope:
        stmt = stmt.where(or_(ContentItem.stem["scope"].as_string() == scope, ContentItem.stem["module"].as_string() == scope))
    if phenomenon and kind in PHENOMENON_KINDS:
        stmt = stmt.where(ContentItem.stem["phenomenon"].as_string() == phenomenon)
    module = volume or module or None
    piece = piece or None
    if module is None and genre is None and piece is None:
        items = (await db.execute(apply_cursor(stmt, ContentItem, cursor, limit))).scalars().all()
    else:
        items = await _classified_queue_items(db, stmt, cursor, limit, module, genre, piece)
    return [_dictation_item_out(item) for item in items]


@router.get("/dictation/due", response_model=list[DictationDueItemOut])
async def dictation_due(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DictationDueItemOut]:
    now = datetime.now(timezone.utc)
    stmt = apply_user_scope(select(ReviewTask), ReviewTask, user).where(
        ReviewTask.subject == "chinese",
        ReviewTask.origin == "dictation",
        ReviewTask.status == "pending",
        ReviewTask.content_item_id.is_not(None),
        ReviewTask.due_at.is_not(None),
        ReviewTask.due_at <= now,
    )
    stmt = apply_cursor(stmt, ReviewTask, cursor, limit)
    tasks = (await db.execute(stmt)).scalars().all()
    if not tasks:
        return []
    items = {
        row.id: row
        for row in (
            await db.execute(
                select(ContentItem).where(ContentItem.id.in_([task.content_item_id for task in tasks]), ContentItem.verification_status != "failed")
            )
        ).scalars()
    }
    result: list[DictationDueItemOut] = []
    seen: set[int] = set()
    for task in tasks:
        item = items.get(task.content_item_id)
        if item is None or item.id in seen:
            continue
        seen.add(item.id)
        due_at = task.due_at
        if due_at.tzinfo is None:
            due_at = due_at.replace(tzinfo=timezone.utc)
        item_out = _dictation_item_out(item)
        result.append(
            DictationDueItemOut(
                **item_out.model_dump(),
                task_id=task.id,
                due_at=due_at,
            )
        )
    return result


@router.post("/dictation/attempt", response_model=DictationAttemptOut)
async def dictation_attempt(
    payload: DictationAttemptIn,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DictationAttemptOut:
    item = await db.get(ContentItem, payload.item_id)
    if item is None or item.subject != "chinese" or item.kind not in DICTATION_KINDS or item.verification_status == "failed":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="content_not_found")
    if payload.kind and payload.kind != item.kind:
        raise HTTPException(status_code=400, detail="kind_mismatch")
    raw_kind = payload.kind or item.kind
    kind = "context" if raw_kind in ("dictation", "context") else raw_kind

    expected = _expected_text(item)
    expected_norm = normalize_text(expected)
    actual_norm = normalize_text(payload.text)
    correct = bool(expected_norm) and expected_norm == actual_norm
    diff = [] if correct else lcs_diff(expected_norm, actual_norm)

    error_type: str | None = None
    if not correct:
        if kind == "word_meaning":
            error_type = "meaning_incomplete"
        elif kind == "translation":
            error_type = "keypoint_missed"
        else:
            error_type = "typo" if anomaly_count(diff) <= 2 else "context_misread"

    next_review_at = None
    if not correct:
        next_review_at = datetime.now(timezone.utc) + timedelta(days=1)
    db.add(
        Attempt(
            user_id=user.id,
            content_item_id=item.id,
            raw_answer={"kind": raw_kind, "text": payload.text},
            correct=correct,
            error_tags=[error_type] if error_type else [],
        )
    )
    if next_review_at is not None:
        existing = await db.scalar(
            select(ReviewTask.id).where(
                ReviewTask.user_id == user.id,
                ReviewTask.content_item_id == item.id,
                ReviewTask.origin == "dictation",
                ReviewTask.status == "pending",
            )
        )
        if existing is None:
            db.add(
                ReviewTask(
                    user_id=user.id,
                    subject="chinese",
                    content_item_id=item.id,
                    due_at=next_review_at,
                    origin="dictation",
                )
            )
        else:
            await db.execute(
                update(ReviewTask)
                .where(
                    ReviewTask.user_id == user.id,
                    ReviewTask.content_item_id == item.id,
                    ReviewTask.origin == "dictation",
                    ReviewTask.status == "pending",
                )
                .values(due_at=next_review_at)
            )
    else:
        await db.execute(
            update(ReviewTask)
            .where(
                ReviewTask.user_id == user.id,
                ReviewTask.content_item_id == item.id,
                ReviewTask.origin == "dictation",
                ReviewTask.status == "pending",
            )
            .values(status="done")
        )
    await db.commit()
    invalidate_today_cache(user.id)
    return DictationAttemptOut(
        item_id=item.id,
        correct=correct,
        answer=expected or None,
        source=_item_source(item),
        diff=diff,
        error_type=error_type,
        next_review_at=next_review_at,
    )
