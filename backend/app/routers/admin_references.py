import hashlib
from datetime import datetime, timezone
from typing import Annotated
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Path, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import delete, false, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.core.admin_audit import record_audit
from app.ai import quota
from app.core import idempotency
from app.core.idempotency import IdempotencyConflict
from app.core.deps import CurrentUser, require_owner
from app.db.engine import get_db
from app.models.reference import ReferenceChunk, ReferenceDocument, ReferenceFile
from app.models.jobs import Job
from app.routers.jobs import _enqueue_job
from app.schemas.jobs import JobAccepted
from app.schemas.reference import ReferenceCreate, ReferencePatch, ReferenceReindex, ReferenceReview, Subject

router = APIRouter(prefix="/admin/references", tags=["admin"])
Owner = Annotated[CurrentUser, Depends(require_owner)]
Db = Annotated[AsyncSession, Depends(get_db)]
Id = Annotated[int, Path(ge=1, le=2_147_483_647)]
MAX_PDF_SIZE = 20 * 1024 * 1024


def _iso(value):
    return value.replace(tzinfo=value.tzinfo or timezone.utc).isoformat() if value else None


def _view(row, file=None, full=False):
    meta = row.meta or {}
    result = {
        "id": row.id, "title": row.title, "subject": row.subject, "sourceUrl": row.source_url or "",
        "status": row.status, "reviewStatus": row.review_status, "reviewNote": row.review_note,
        "version": row.version, "contentPreview": row.content[:300], "hasFile": file is not None,
        "fileName": file.file_name if file else None, "fileSize": file.file_size if file else None,
        "createdAt": _iso(row.created_at), "updatedAt": _iso(row.updated_at),
        "indexStatus": meta.get("index_status", "ready" if row.embedding_model else "unindexed"),
        "indexError": meta.get("last_index_error"),
    }
    if full:
        result.update(content=row.content, sourceKey=row.source_key, contentHash=row.content_hash,
                      embeddingModel=row.embedding_model, reviewedAt=_iso(row.reviewed_at), reviewedBy=row.reviewed_by)
    return result


async def _file_info(db, document_id):
    return (await db.execute(select(ReferenceFile.file_name, ReferenceFile.file_size).where(
        ReferenceFile.document_id == document_id
    ))).first()


async def _document(db, document_id, lock=False):
    if lock and db.get_bind().dialect.name == "sqlite":
        await db.execute(update(ReferenceDocument).where(false()).values(id=ReferenceDocument.id))
    stmt = select(ReferenceDocument).where(ReferenceDocument.id == document_id)
    row = await db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise HTTPException(404, "reference_not_found")
    return row


async def _commit(db):
    try:
        await db.commit()
    except (IntegrityError, StaleDataError):
        await db.rollback()
        raise HTTPException(409, "reference_write_conflict") from None


def _check_version(row, expected):
    if expected is not None and row.version != expected:
        raise HTTPException(409, "reference_version_conflict")


def _invalidate_pending(row, clear=False):
    meta = dict(row.meta or {})
    if clear or meta.get("index_status") == "pending":
        for key in ("index_status", "last_index_error", "index_job_id", "index_version"):
            meta.pop(key, None)
        row.meta = meta


@router.get("")
async def list_references(
    request: Request, owner: Owner, db: Db,
    q: Annotated[str | None, Query(max_length=200)] = None,
    subject: Subject | None = None,
    cursor: Annotated[str | None, Query(max_length=10)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    stmt = select(ReferenceDocument, ReferenceFile.file_name, ReferenceFile.file_size).outerjoin(
        ReferenceFile, ReferenceFile.document_id == ReferenceDocument.id
    )
    if subject:
        stmt = stmt.where(ReferenceDocument.subject == subject)
    if q and q.strip():
        stmt = stmt.where(or_(*(column.icontains(q.strip(), autoescape=True) for column in (
            ReferenceDocument.title, ReferenceDocument.content, ReferenceDocument.source_key,
        ))))
    if cursor is not None:
        if not cursor.isascii() or not cursor.isdecimal() or not 1 <= int(cursor) <= 2_147_483_647:
            raise HTTPException(422, "invalid_cursor")
        stmt = stmt.where(ReferenceDocument.id < int(cursor))
    rows = (await db.execute(stmt.order_by(ReferenceDocument.id.desc()).limit(limit + 1))).all()
    items = [_view(row[0], row if row.file_name is not None else None) for row in rows[:limit]]
    record_audit(db, request, owner, "reference.list", "reference_document", "collection", after={"count": len(items)})
    await _commit(db)
    return {"items": items, "nextCursor": str(rows[limit - 1][0].id) if len(rows) > limit else None}


@router.post("", status_code=201)
async def create_reference(body: ReferenceCreate, request: Request, owner: Owner, db: Db):
    row = ReferenceDocument(
        source_key=body.source_key or uuid4().hex, batch_id="owner", subject=body.subject,
        title=body.title, source_url=body.source_url or "", content=body.content,
        content_hash=hashlib.sha256(body.content.encode()).hexdigest(), status="active", review_status="pending",
    )
    db.add(row)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "reference_source_key_conflict") from None
    await db.refresh(row)
    result = _view(row, full=True)
    record_audit(db, request, owner, "reference.create", "reference_document", row.id, after=result)
    await _commit(db)
    return result


@router.get("/{document_id}")
async def reference_detail(document_id: Id, request: Request, owner: Owner, db: Db):
    row = await _document(db, document_id)
    result = _view(row, await _file_info(db, row.id), full=True)
    record_audit(db, request, owner, "reference.read", "reference_document", row.id)
    await _commit(db)
    return result


@router.patch("/{document_id}")
async def patch_reference(document_id: Id, body: ReferencePatch, request: Request, owner: Owner, db: Db):
    row = await _document(db, document_id, lock=True)
    _check_version(row, body.expected_version)
    file = await _file_info(db, row.id)
    before = _view(row, file, full=True)
    values = body.model_dump(exclude_unset=True, exclude={"expected_version"})
    if "source_url" in values:
        values["source_url"] = values["source_url"] or ""
    content_changed = "content" in values and values["content"] != row.content
    index_changed = content_changed or any(key in values and values[key] != getattr(row, key) for key in ("title", "subject"))
    changed = any(value != getattr(row, key) for key, value in values.items())
    if index_changed:
        await db.execute(delete(ReferenceChunk).where(ReferenceChunk.document_id == row.id))
    for key, value in values.items():
        setattr(row, key, value)
    if changed:
        _invalidate_pending(row, clear=index_changed)
    if index_changed:
        row.embedding_model = None
    if content_changed:
        row.content_hash = hashlib.sha256(row.content.encode()).hexdigest()
        row.review_status, row.review_note, row.reviewed_at, row.reviewed_by = "pending", None, None, None
        row.meta = {**(row.meta or {}), "review_status": "pending", "review_note": None}
    try:
        await db.flush()
    except StaleDataError:
        await db.rollback()
        raise HTTPException(409, "reference_version_conflict") from None
    await db.refresh(row)
    result = _view(row, file, full=True)
    record_audit(db, request, owner, "reference.patch", "reference_document", row.id, before=before, after=result)
    await _commit(db)
    return result


@router.post("/{document_id}/review")
async def review_reference(document_id: Id, body: ReferenceReview, request: Request, owner: Owner, db: Db):
    row = await _document(db, document_id, lock=True)
    _check_version(row, body.expected_version)
    file = await _file_info(db, row.id)
    before = _view(row, file, full=True)
    _invalidate_pending(row)
    row.status = "active" if body.decision == "retain" else "quarantined"
    row.review_status = "retained" if body.decision == "retain" else "removed"
    row.review_note = body.note
    row.reviewed_at, row.reviewed_by = datetime.now(timezone.utc), owner.id
    row.meta = {**(row.meta or {}), "review_status": row.review_status, "review_note": body.note}
    try:
        await db.flush()
    except StaleDataError:
        await db.rollback()
        raise HTTPException(409, "reference_version_conflict") from None
    await db.refresh(row)
    result = _view(row, file, full=True)
    record_audit(db, request, owner, "reference.review", "reference_document", row.id, before=before, after=result)
    await _commit(db)
    return result


@router.post("/{document_id}/file")
async def upload_reference_file(
    document_id: Id, request: Request, owner: Owner, db: Db, file: UploadFile = File(...),
    expected_version: Annotated[int | None, Form(alias="expectedVersion", ge=1)] = None,
):
    row = await _document(db, document_id, lock=True)
    try:
        _check_version(row, expected_version)
        if file.content_type != "application/pdf":
            raise HTTPException(415, "reference_pdf_required")
        data = await file.read(MAX_PDF_SIZE + 1)
        if len(data) > MAX_PDF_SIZE:
            raise HTTPException(413, "reference_pdf_too_large")
        if not data.startswith(b"%PDF-"):
            raise HTTPException(415, "reference_invalid_pdf")
        name = (file.filename or "reference.pdf").replace("\\", "/").rsplit("/", 1)[-1]
        name = "".join(char for char in name if ord(char) >= 32 and ord(char) != 127).strip()
        if not name or len(name) > 255 or not name.lower().endswith(".pdf"):
            raise HTTPException(422, "reference_invalid_filename")
    finally:
        await file.close()
    before = _view(row, await _file_info(db, row.id))
    stored = await db.get(ReferenceFile, row.id)
    if stored is None:
        stored = ReferenceFile(document_id=row.id)
        db.add(stored)
    stored.file_name, stored.file_size, stored.content_type = name, len(data), "application/pdf"
    stored.data, stored.content_hash = data, hashlib.sha256(data).hexdigest()
    row.version += 1
    _invalidate_pending(row)
    row.review_status, row.review_note, row.reviewed_at, row.reviewed_by = "pending", None, None, None
    row.meta = {**(row.meta or {}), "review_status": "pending", "review_note": None}
    try:
        await db.flush()
    except StaleDataError:
        await db.rollback()
        raise HTTPException(409, "reference_version_conflict") from None
    await db.refresh(row)
    result = _view(row, stored, full=True)
    record_audit(db, request, owner, "reference.file.upload", "reference_document", row.id, before=before, after=_view(row, stored))
    await _commit(db)
    return result


@router.post("/{document_id}/reindex", response_model=JobAccepted, status_code=202)
async def reindex_reference(
    document_id: Id, body: ReferenceReindex, request: Request, owner: Owner, db: Db,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=255)] = None,
):
    scope = f"reference.reindex:{owner.id}:{document_id}"
    payload = body.model_dump(by_alias=True, exclude_unset=True)
    if idempotency_key:
        try:
            cached = await idempotency.replay(scope, idempotency_key, payload)
        except IdempotencyConflict:
            raise HTTPException(422, "idempotency_key_conflict") from None
        if cached is not None:
            record_audit(db, request, owner, "reference.reindex", "reference_document", document_id, after={"jobId": cached["jobId"], "replayed": True})
            await _commit(db)
            return JobAccepted(job_id=cached["jobId"], status=cached["status"])
    row = await _document(db, document_id, lock=True)
    _check_version(row, body.expected_version)
    if row.status != "active" or row.review_status == "removed":
        raise HTTPException(409, "reference_not_active")
    meta = row.meta or {}
    job = await db.get(Job, meta["index_job_id"]) if meta.get("index_job_id") else None
    if not (job and job.kind == "reference.index" and job.status in {"pending", "running"}
            and job.params.get("version") == row.version and job.params.get("contentHash") == row.content_hash):
        allowed, _, _ = await quota.peek(db, owner.id, owner.plan)
        if not allowed:
            raise HTTPException(429, "AI_QUOTA_EXCEEDED")
        job = await _enqueue_job(db, owner, "reference.index", {}, "reference-index-v1")
        row.meta = {**meta, "index_status": "pending", "last_index_error": None, "index_job_id": job.id}
        await db.flush()
        job.params = {"documentId": row.id, "contentHash": row.content_hash, "version": row.version}
    accepted = JobAccepted(job_id=job.id, status=job.status)
    record_audit(db, request, owner, "reference.reindex", "reference_document", row.id, after={"jobId": job.id, "version": row.version})
    await _commit(db)
    if idempotency_key:
        await idempotency.store(scope, idempotency_key, payload, accepted.model_dump(by_alias=True))
    return accepted


@router.get("/{document_id}/file")
async def get_reference_file(
    document_id: Id, request: Request, owner: Owner, db: Db, download: bool = False,
):
    await _document(db, document_id)
    file = await db.get(ReferenceFile, document_id)
    if file is None:
        raise HTTPException(404, "reference_file_not_found")
    disposition = "attachment" if download else "inline"
    response = Response(file.data, media_type="application/pdf", headers={
        "Content-Disposition": f"{disposition}; filename=\"reference.pdf\"; filename*=UTF-8''{quote(file.file_name, safe='')}",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store",
    })
    record_audit(db, request, owner, "reference.file.download" if download else "reference.file.preview", "reference_document", document_id)
    await _commit(db)
    return response
