from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Response, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import ocr as ocr_service
from app.ai.gateway import Principal
from app.ai.ocr import OcrError
from app.core import idempotency, storage, storage_quota
from app.core.deps import CurrentUser, apply_cursor, apply_user_scope, get_current_user
from app.core.idempotency import IdempotencyConflict
from app.core.storage import StorageError
from app.db.engine import get_db
from app.models.asset import Asset
from app.models.user import User
from app.schemas.assets import AssetOut, OcrResultOut, OcrStoredOut
from app.services.library import lock_resource_write

router = APIRouter(prefix="/assets", tags=["assets"])


def _asset_out(row: Asset) -> AssetOut:
    return AssetOut(
        id=row.id,
        mime=row.mime,
        size_bytes=row.size_bytes,
        sha256=row.sha256,
        original_name=row.original_name,
        ocr_status=row.ocr_status,
        ocr_engine=row.ocr_engine,
        created_at=row.created_at,
    )


async def _owned_asset(db: AsyncSession, asset_id: int, user: CurrentUser) -> Asset:
    row = await db.scalar(
        select(Asset).where(Asset.id == asset_id, Asset.user_id == user.id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="asset_not_found")
    return row


def _ocr_error_response(exc: OcrError, request_id: str) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {"code": exc.code, "message": exc.message, "request_id": request_id}
    }
    if exc.used is not None:
        body["error"]["detail"] = {"used": exc.used, "limit": exc.limit}
    return JSONResponse(body, status_code=exc.status_code)


def _storage_error_response(used_bytes: int, limit_bytes: int, request_id: str) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {
            "code": "storage_quota_exceeded",
            "message": "storage quota exceeded",
            "request_id": request_id,
            "detail": {"usedBytes": used_bytes, "limitBytes": limit_bytes},
        }
    }
    return JSONResponse(body, status_code=413)


def _is_asset_sha_conflict(exc: IntegrityError) -> bool:
    origin = exc.orig
    code = getattr(origin, "sqlstate", None) or getattr(origin, "pgcode", None)
    message = str(origin)
    if code == "23505":
        return "uq_assets_user_sha256" in message
    return "UNIQUE constraint failed: assets.user_id, assets.sha256" in message


@router.post("")
async def upload_asset(
    file: UploadFile = File(...),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JSONResponse:
    mime = (file.content_type or "").split(";")[0].strip().lower()
    limit_upload = storage_quota.max_upload_bytes(user.plan)
    content = await file.read(limit_upload + 1)
    try:
        storage.check_upload(mime, content, max_bytes=limit_upload)
    except StorageError as exc:
        raise HTTPException(exc.status_code, exc.code) from None
    sha256 = storage.compute_sha256(content)
    size = len(content)
    original_name = storage.sanitize_name(file.filename)

    await db.rollback()
    await lock_resource_write(db, User, user.id)
    existing = await db.scalar(
        select(Asset).where(Asset.user_id == user.id, Asset.sha256 == sha256)
    )
    if existing is not None:
        return JSONResponse(_asset_out(existing).model_dump(by_alias=True, mode="json"), status_code=200)

    usage = await storage_quota.storage_usage(db, user.id)
    used_bytes = storage_quota.total_bytes(usage)
    limit_bytes = storage_quota.storage_limit_bytes(user.plan)
    if used_bytes + size > limit_bytes:
        return _storage_error_response(used_bytes, limit_bytes, uuid.uuid4().hex)

    row = Asset(
        user_id=user.id,
        mime=mime,
        size_bytes=size,
        sha256=sha256,
        filename=uuid.uuid4().hex + storage.ALLOWED_MIME[mime],
        original_name=original_name,
    )
    db.add(row)
    try:
        await db.flush()
        await storage.put_blob(db, row, content)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if not _is_asset_sha_conflict(exc):
            raise
        existing = await db.scalar(
            select(Asset).where(Asset.user_id == user.id, Asset.sha256 == sha256)
        )
        if existing is None:
            raise
        return JSONResponse(_asset_out(existing).model_dump(by_alias=True, mode="json"), status_code=200)
    await db.refresh(row)
    return JSONResponse(_asset_out(row).model_dump(by_alias=True, mode="json"), status_code=201)


@router.get("", response_model=list[AssetOut])
async def list_assets(
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AssetOut]:
    stmt = apply_cursor(apply_user_scope(select(Asset), Asset, user), Asset, cursor, limit)
    rows = (await db.scalars(stmt)).all()
    return [_asset_out(row) for row in rows]


@router.get("/{asset_id}")
async def get_asset_bytes(
    asset_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    row = await _owned_asset(db, asset_id, user)
    try:
        content = await storage.get_blob(db, row.id)
    except StorageError as exc:
        raise HTTPException(exc.status_code, exc.code) from None
    return Response(
        content,
        media_type=row.mime,
        headers={
            "Cache-Control": "private, max-age=86400",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'inline; filename="asset-{row.id}"',
        },
    )


@router.get("/{asset_id}/meta", response_model=AssetOut)
async def get_asset_meta(
    asset_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AssetOut:
    row = await _owned_asset(db, asset_id, user)
    return _asset_out(row)


@router.delete("/{asset_id}", status_code=204)
async def delete_asset(
    asset_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    row = await _owned_asset(db, asset_id, user)
    await storage.drop_blob(db, row.id)
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)


@router.post("/{asset_id}/ocr", response_model=OcrResultOut)
async def run_asset_ocr(
    asset_id: int,
    user: CurrentUser = Depends(get_current_user),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: AsyncSession = Depends(get_db),
) -> Any:
    row = await _owned_asset(db, asset_id, user)
    try:
        content = await storage.get_blob(db, row.id)
    except StorageError as exc:
        raise HTTPException(exc.status_code, exc.code) from None

    scope = f"ocr:{user.id}"
    idem_payload = {"asset_id": asset_id}
    if idempotency_key:
        try:
            cached = await idempotency.replay(scope, idempotency_key, idem_payload)
        except IdempotencyConflict:
            raise HTTPException(status_code=422, detail="idempotency_key_conflict") from None
        if cached is not None:
            return OcrResultOut.model_validate(cached)

    request_id = uuid.uuid4().hex
    principal = Principal(user_id=user.id, role=user.role, plan=user.plan)
    try:
        result = await ocr_service.recognize(db, principal, content, row.mime, request_id)
    except OcrError as exc:
        return _ocr_error_response(exc, request_id)

    row.ocr_status = "done"
    row.ocr_text = result["text"]
    row.ocr_engine = result["engine"]
    row.ocr_at = datetime.now(timezone.utc)
    await db.commit()
    outcome = OcrResultOut(
        status="done",
        text=result["text"],
        engine=result["engine"],
        units=result["units"],
        request_id=request_id,
    )
    if idempotency_key:
        await idempotency.store(scope, idempotency_key, idem_payload, outcome.model_dump(by_alias=True))
    return outcome


@router.get("/{asset_id}/ocr", response_model=OcrStoredOut)
async def get_asset_ocr(
    asset_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> OcrStoredOut:
    row = await _owned_asset(db, asset_id, user)
    return OcrStoredOut(
        status=row.ocr_status,
        text=row.ocr_text,
        engine=row.ocr_engine,
        ocr_at=row.ocr_at,
    )
