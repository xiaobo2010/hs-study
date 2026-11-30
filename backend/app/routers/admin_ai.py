from __future__ import annotations

import base64
import binascii
import math
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import billing, gateway, keys as key_service, providers, quota, registry
from app.ai.config import ai_settings
from app.ai.keys import ApiKeyError
from app.ai.ocr import OcrError, resolve_engine_for
from app.ai.provider_crypto import ProviderKeyError, encrypt_key, provider_key_hint
from app.ai.providers import UpstreamError
from app.core.admin_audit import record_audit
from app.core.deps import require_owner
from app.db.engine import get_db
from app.models.ai import AiApiKey, AiModel, AiProvider, AiQuotaReservation, AiUsageLog
from app.models.user import User
from app.schemas.admin_ai import (
    AiKeyPatch,
    AiModelCreate,
    AiModelPatch,
    AiProviderCreate,
    AiProviderKeyRotate,
    AiProviderPatch,
)

router = APIRouter(prefix="/admin/ai", tags=["admin-ai"])


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _period_range(period: str | None) -> tuple[str, datetime, datetime]:
    value = period or quota.period_now()
    if not re.fullmatch(r"\d{6}", value):
        raise HTTPException(status_code=422, detail="invalid_period")
    tz = ZoneInfo(ai_settings().quota_tz)
    try:
        start = datetime.strptime(value, "%Y%m").replace(tzinfo=tz)
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid_period") from None
    end = datetime(start.year + (start.month == 12), start.month % 12 + 1, 1, tzinfo=tz)
    return value, start, end


def _usage_view(row) -> dict:
    return {"calls": int(row.calls), "units": int(row.units)}


def _model_view(
    row: AiModel, usage: dict | None = None, provider: AiProvider | None = None
) -> dict:
    provider = provider if row.provider_id is not None else None
    return {
        "id": row.id,
        "name": row.name,
        "displayName": row.display_name,
        "logoUrl": row.logo_url,
        "providerId": row.provider_id,
        "providerName": provider.name if provider is not None else None,
        "upstreamName": row.upstream_name,
        "bindingStatus": "bound" if provider is not None else "pending",
        "contextWindow": row.context_window,
        "maxOutputTokens": row.max_output_tokens,
        "capabilities": list(row.capabilities or []),
        "reasoningEfforts": list(row.reasoning_efforts or []),
        "defaultReasoningEffort": row.default_reasoning_effort,
        "rate": float(row.rate),
        "minPlan": row.min_plan,
        "enabled": row.enabled,
        "updatedBy": row.updated_by,
        "updatedAt": _iso(row.updated_at),
        "usage": usage,
    }


def _logo_audit_value(value: str | None) -> str | None:
    if value is None:
        return None
    header, _, payload = value.partition(",")
    try:
        size = len(base64.b64decode(payload, validate=True))
    except (binascii.Error, ValueError):
        size = 0
    return f"{header},<{size} bytes>"


def _audit_model_view(row: AiModel, provider: AiProvider | None = None) -> dict:
    view = _model_view(row, provider=provider)
    view["logoUrl"] = _logo_audit_value(row.logo_url)
    return view


def _provider_view(row: AiProvider) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "baseUrlHost": urlsplit(row.base_url).hostname or "",
        "keyHint": row.key_hint,
        "enabled": row.enabled,
        "priority": row.priority,
        "lastUsedAt": _iso(row.last_used_at),
        "lastOkAt": _iso(row.last_ok_at),
        "lastErrorCode": row.last_error_code,
        "lastErrorAt": _iso(row.last_error_at),
        "createdAt": _iso(row.created_at),
    }


def _clean_base_url(value: str) -> str:
    value = value.strip().rstrip("/")
    parsed = urlsplit(value)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise HTTPException(status_code=422, detail="invalid_base_url")
    return value


def _key_view(row: AiApiKey, username: str, usage: dict | None) -> dict:
    return {
        "id": row.id,
        "userId": row.user_id,
        "username": username,
        "name": row.name,
        "keyHint": row.key_hint,
        "enabled": row.enabled,
        "expiresAt": _iso(row.expires_at),
        "lastUsedAt": _iso(row.last_used_at),
        "createdAt": _iso(row.created_at),
        "usage": usage,
    }


@router.get("/overview")
async def overview(
    period: str | None = None,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    value, start, end = _period_range(period)
    window = (AiUsageLog.created_at >= start, AiUsageLog.created_at < end)
    units_sum = func.coalesce(func.sum(AiUsageLog.units), 0)
    totals = (
        await db.execute(
            select(func.count().label("calls"), units_sum.label("units")).where(*window)
        )
    ).one()
    by_model = (
        await db.execute(
            select(
                AiUsageLog.model.label("model"),
                func.count().label("calls"),
                units_sum.label("units"),
                func.coalesce(func.sum(AiUsageLog.prompt_tokens), 0).label("prompt_tokens"),
                func.coalesce(func.sum(AiUsageLog.completion_tokens), 0).label("completion_tokens"),
            )
            .where(*window)
            .group_by(AiUsageLog.model)
            .order_by(func.count().desc(), AiUsageLog.model)
        )
    ).all()
    by_status = (
        await db.execute(
            select(AiUsageLog.status.label("status"), func.count().label("calls"))
            .where(*window)
            .group_by(AiUsageLog.status)
            .order_by(func.count().desc(), AiUsageLog.status)
        )
    ).all()
    by_error = (
        await db.execute(
            select(AiUsageLog.error_code.label("error_code"), func.count().label("calls"))
            .where(*window, AiUsageLog.status == "error")
            .group_by(AiUsageLog.error_code)
            .order_by(func.count().desc(), AiUsageLog.error_code)
        )
    ).all()
    latencies = list(
        (
            await db.scalars(
                select(AiUsageLog.latency_ms).where(*window, AiUsageLog.status == "success")
            )
        ).all()
    )
    latency = None
    if len(latencies) >= 10:
        ordered = sorted(int(item) for item in latencies)
        latency = {
            "avgMs": round(sum(ordered) / len(ordered)),
            "p50Ms": ordered[math.ceil(len(ordered) * 0.5) - 1],
            "p95Ms": ordered[math.ceil(len(ordered) * 0.95) - 1],
        }
    return {
        "period": value,
        "totals": _usage_view(totals),
        "byModel": [
            {
                "model": row.model,
                "calls": int(row.calls),
                "units": int(row.units),
                "promptTokens": int(row.prompt_tokens),
                "completionTokens": int(row.completion_tokens),
            }
            for row in by_model
        ],
        "byStatus": [{"status": row.status, "calls": int(row.calls)} for row in by_status],
        "byErrorCode": [
            {"errorCode": row.error_code, "calls": int(row.calls)} for row in by_error
        ],
        "latency": latency,
    }


@router.get("/status")
async def status_snapshot(owner=Depends(require_owner), db: AsyncSession = Depends(get_db)):
    try:
        ocr_engine = (await resolve_engine_for(db, owner.plan))[0]
    except OcrError:
        ocr_engine = "none"
    _, providers_enabled = await providers.provider_counts()
    slots = gateway._get_slots()
    active_reservations = await db.scalar(select(func.count()).select_from(AiQuotaReservation).where(
        AiQuotaReservation.status == "active"
    ))
    return {
        "upstreamConfigured": await providers.upstream_configured(),
        "defaultModel": await registry.resolve_default_model(db, plan=owner.plan),
        "ocrMode": ai_settings().ocr_mode,
        "ocrEngine": ocr_engine,
        "providersEnabled": providers_enabled,
        "modelCount": await registry.model_count(db),
        "rateLimitStore": billing.rate_store_kind(),
        "pendingSettlements": gateway.pending_settles(),
        "settlementFailures": gateway.settle_failures(),
        "activeReservations": int(active_reservations or 0),
        "slots": {"limit": slots.limit, "inUse": slots.in_use, "waiting": slots.waiting},
    }


@router.get("/models")
async def list_models(
    period: str | None = None,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    _, start, end = _period_range(period)
    rows = list((await db.scalars(select(AiModel).order_by(AiModel.name))).all())
    provider_rows = list((await db.scalars(select(AiProvider))).all())
    providers_by_id = {row.id: row for row in provider_rows}
    usage_rows = (
        await db.execute(
            select(
                AiUsageLog.model.label("model"),
                func.count().label("calls"),
                func.coalesce(func.sum(AiUsageLog.units), 0).label("units"),
            )
            .where(AiUsageLog.created_at >= start, AiUsageLog.created_at < end)
            .group_by(AiUsageLog.model)
        )
    ).all()
    usages = {row.model: _usage_view(row) for row in usage_rows}
    return {
        "items": [
            _model_view(
                row,
                usages.get(row.name),
                providers_by_id.get(row.provider_id) if row.provider_id is not None else None,
            )
            for row in rows
        ],
        "nextCursor": None,
    }


@router.post("/models", status_code=201)
async def create_model(
    body: AiModelCreate,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    provider = await db.get(AiProvider, body.provider_id)
    if provider is None:
        raise HTTPException(status_code=422, detail="provider_not_found")
    row = AiModel(**body.model_dump(), updated_by=owner.id)
    db.add(row)
    try:
        await db.flush()
        record_audit(
            db,
            request,
            owner,
            "ai_model.create",
            "ai_model",
            row.id,
            after=_audit_model_view(row, provider),
        )
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="model_already_exists") from None
    await db.refresh(row)
    return {"model": _model_view(row, provider=provider)}


def _validate_model_state(
    *,
    provider_id: int | None,
    upstream_name: str | None,
    capabilities: list[str] | None,
    reasoning_efforts: list[str] | None,
    default_reasoning_effort: str | None,
) -> None:
    if (provider_id is None) != (upstream_name is None):
        raise HTTPException(status_code=422, detail="binding_incomplete")
    if provider_id is not None and not upstream_name.strip():
        raise HTTPException(status_code=422, detail="binding_incomplete")
    if default_reasoning_effort is not None:
        if "reasoning" not in (capabilities or []):
            raise HTTPException(status_code=422, detail="reasoning_capability_required")
        if reasoning_efforts and default_reasoning_effort not in reasoning_efforts:
            raise HTTPException(status_code=422, detail="default_reasoning_effort_not_allowed")


@router.patch("/models/{model_id}")
async def update_model(
    model_id: int,
    body: AiModelPatch,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=422, detail="empty_patch")
    row = await db.get(AiModel, model_id)
    if row is None:
        raise HTTPException(status_code=404, detail="model_not_found")
    provider_id = fields.get("provider_id", row.provider_id)
    upstream_name = fields.get("upstream_name", row.upstream_name)
    capabilities = fields.get("capabilities", row.capabilities)
    reasoning_efforts = fields.get("reasoning_efforts", row.reasoning_efforts)
    default_effort = fields.get("default_reasoning_effort", row.default_reasoning_effort)
    _validate_model_state(
        provider_id=provider_id,
        upstream_name=upstream_name,
        capabilities=capabilities,
        reasoning_efforts=reasoning_efforts,
        default_reasoning_effort=default_effort,
    )
    provider = None
    if provider_id is not None:
        provider = await db.get(AiProvider, provider_id)
        if provider is None:
            raise HTTPException(status_code=422, detail="provider_not_found")
    before_provider = (
        await db.get(AiProvider, row.provider_id) if row.provider_id is not None else None
    )
    before = _audit_model_view(row, before_provider)
    for key, value in fields.items():
        setattr(row, key, value)
    row.updated_by = owner.id
    row.updated_at = datetime.now(timezone.utc)
    record_audit(
        db,
        request,
        owner,
        "ai_model.patch",
        "ai_model",
        row.id,
        before=before,
        after=_audit_model_view(row, provider),
    )
    await db.commit()
    await db.refresh(row)
    return {"model": _model_view(row, provider=provider)}


@router.get("/providers")
async def list_providers(owner=Depends(require_owner), db: AsyncSession = Depends(get_db)):
    rows = list((await db.scalars(select(AiProvider).order_by(AiProvider.priority, AiProvider.id))).all())
    return {"items": [_provider_view(row) for row in rows], "nextCursor": None}


@router.post("/providers", status_code=201)
async def create_provider(
    body: AiProviderCreate,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    try:
        encrypted = encrypt_key(body.api_key)
    except ProviderKeyError as exc:
        raise HTTPException(status_code=503, detail="ai_master_key_required") from exc
    row = AiProvider(
        name=body.name,
        base_url=_clean_base_url(body.base_url),
        key_encrypted=encrypted,
        key_hint=provider_key_hint(body.api_key),
        enabled=True,
        priority=0,
        updated_by=owner.id,
    )
    db.add(row)
    try:
        await db.flush()
        record_audit(db, request, owner, "ai_provider.create", "ai_provider", row.id,
                     after=_provider_view(row))
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="provider_already_exists") from None
    await db.refresh(row)
    return {"provider": _provider_view(row)}


@router.patch("/providers/{provider_id}")
async def update_provider(
    provider_id: int,
    body: AiProviderPatch,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=422, detail="empty_patch")
    row = await db.get(AiProvider, provider_id)
    if row is None:
        raise HTTPException(status_code=404, detail="provider_not_found")
    before = _provider_view(row)
    for key, value in fields.items():
        setattr(row, key, value)
    row.updated_by = owner.id
    row.updated_at = datetime.now(timezone.utc)
    try:
        record_audit(db, request, owner, "ai_provider.patch", "ai_provider", row.id,
                     before=before, after=_provider_view(row))
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="provider_already_exists") from None
    await db.refresh(row)
    return {"provider": _provider_view(row)}


@router.post("/providers/{provider_id}/key")
async def rotate_provider_key(
    provider_id: int,
    body: AiProviderKeyRotate,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    row = await db.get(AiProvider, provider_id)
    if row is None:
        raise HTTPException(status_code=404, detail="provider_not_found")
    before = _provider_view(row)
    try:
        row.key_encrypted = encrypt_key(body.api_key)
    except ProviderKeyError as exc:
        raise HTTPException(status_code=503, detail="ai_master_key_required") from exc
    row.key_hint = provider_key_hint(body.api_key)
    row.updated_by = owner.id
    row.updated_at = datetime.now(timezone.utc)
    record_audit(db, request, owner, "ai_provider.rotate_key", "ai_provider", row.id,
                 before=before, after=_provider_view(row))
    await db.commit()
    await db.refresh(row)
    return {"provider": _provider_view(row)}


@router.post("/providers/{provider_id}/test")
async def check_provider(
    provider_id: int,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    row = await db.get(AiProvider, provider_id)
    if row is None:
        raise HTTPException(status_code=404, detail="provider_not_found")
    return await providers.test_provider(row)


@router.post("/providers/{provider_id}/discover-models")
async def discover_provider_models(
    provider_id: int,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    row = await db.get(AiProvider, provider_id)
    if row is None:
        raise HTTPException(status_code=404, detail="provider_not_found")
    try:
        items = await providers.discover_models(row)
    except UpstreamError as exc:
        return gateway.error_response(exc, uuid.uuid4().hex)
    return {"items": items}


@router.delete("/providers/{provider_id}", status_code=204)
async def delete_provider(
    provider_id: int,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    row = await db.get(AiProvider, provider_id)
    if row is None:
        raise HTTPException(status_code=404, detail="provider_not_found")
    from app.models.ai import AiRatingTarget

    before = _provider_view(row)
    referenced = await db.scalar(select(AiRatingTarget.id).where(
        AiRatingTarget.provider_id == provider_id
    ).limit(1))
    if referenced is not None:
        row.enabled = False
        row.updated_by = owner.id
        row.updated_at = datetime.now(timezone.utc)
        record_audit(db, request, owner, "ai_provider.disable", "ai_provider", row.id,
                     before=before, after=_provider_view(row))
        await db.commit()
        return
    await db.execute(
        update(AiModel).where(AiModel.provider_id == provider_id).values(provider_id=None, enabled=False)
    )
    record_audit(db, request, owner, "ai_provider.delete", "ai_provider", row.id, before=before)
    await db.delete(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "provider_in_use") from None


@router.get("/keys")
async def list_keys(
    user_id: int | None = Query(default=None, gt=0),
    cursor: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(AiApiKey, User.username).join(User, User.id == AiApiKey.user_id)
    if user_id is not None:
        stmt = stmt.where(AiApiKey.user_id == user_id)
    if cursor is not None:
        try:
            cursor_id = int(cursor)
        except ValueError:
            raise HTTPException(status_code=422, detail="invalid_cursor") from None
        stmt = stmt.where(AiApiKey.id < cursor_id)
    rows = list((await db.execute(stmt.order_by(AiApiKey.id.desc()).limit(limit + 1))).all())
    has_more = len(rows) > limit
    rows = rows[:limit]
    ids = [row[0].id for row in rows]
    usages = {}
    if ids:
        _, start, end = _period_range(None)
        usage_rows = (
            await db.execute(
                select(
                    AiUsageLog.api_key_id.label("api_key_id"),
                    func.count().label("calls"),
                    func.coalesce(func.sum(AiUsageLog.units), 0).label("units"),
                )
                .where(
                    AiUsageLog.api_key_id.in_(ids),
                    AiUsageLog.created_at >= start,
                    AiUsageLog.created_at < end,
                )
                .group_by(AiUsageLog.api_key_id)
            )
        ).all()
        usages = {row.api_key_id: _usage_view(row) for row in usage_rows}
    return {
        "items": [_key_view(row[0], row[1], usages.get(row[0].id)) for row in rows],
        "nextCursor": str(rows[-1][0].id) if has_more and rows else None,
    }


@router.patch("/keys/{key_id}")
async def update_key(
    key_id: int,
    body: AiKeyPatch,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(status_code=422, detail="empty_patch")
    try:
        return await key_service.update_key(db, key_id, owner.id, True, fields)
    except ApiKeyError as exc:
        raise HTTPException(exc.status_code, {"code": exc.code, "message": exc.message}) from None


@router.delete("/keys/{key_id}", status_code=204)
async def revoke_key(
    key_id: int,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    try:
        await key_service.delete_key(db, key_id, owner.id, True)
    except ApiKeyError as exc:
        raise HTTPException(exc.status_code, {"code": exc.code, "message": exc.message}) from None
