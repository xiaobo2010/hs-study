from __future__ import annotations

import json
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import keys as key_service
from app.ai import quota as quota_service
from app.ai import registry
from app.ai.config import ai_settings
from app.ai.gateway import Principal, handle_chat
from app.ai.keys import ApiKeyError
from app.ai.quota import PLAN_RANK, QuotaError
from app.core import idempotency
from app.core.admin_audit import quota_audit
from app.core.deps import get_current_user, require_owner
from app.core.grants import effective_plan
from app.core.idempotency import IdempotencyConflict
from app.db.engine import get_db
from app.models.ai import AiUsageLog
from app.models.user import User

router = APIRouter(prefix="/ai", tags=["ai"])


class KeyCreate(BaseModel):
    name: str
    expires_at: str | None = None


class KeyUpdate(BaseModel):
    name: str | None = None
    enabled: bool | None = None
    expires_at: str | None = None

    def fields(self) -> dict:
        return self.model_dump(exclude_unset=True)


class LimitUpdate(BaseModel):
    limit_count: int


async def get_principal(request: Request, db: AsyncSession = Depends(get_db)) -> Principal:
    authorization = request.headers.get("Authorization") or ""
    if authorization.startswith("Bearer "):
        token = authorization[len("Bearer ") :].strip()
        if key_service.is_api_key(token):
            try:
                identity = await key_service.authenticate(db, token)
            except ApiKeyError as exc:
                raise HTTPException(exc.status_code, {"code": exc.code, "message": exc.message}) from None
            return Principal(
                user_id=identity.user_id,
                role=identity.role,
                api_key_id=identity.api_key_id,
                plan=identity.plan,
            )
    user = await get_current_user(request, db)
    return Principal(user_id=user.id, role=user.role, plan=user.plan)


def _translate(exc: ApiKeyError | QuotaError) -> HTTPException:
    return HTTPException(exc.status_code, {"code": exc.code, "message": exc.message})


@router.post("/chat/completions")
async def chat_completions(
    request: Request,
    payload: dict = Body(...),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: Principal = Depends(get_principal),
    db: AsyncSession = Depends(get_db),
):
    scope = f"chat:{principal.user_id}"
    cacheable = bool(idempotency_key) and not payload.get("stream")
    if cacheable:
        try:
            cached = await idempotency.replay(scope, idempotency_key, payload)
        except IdempotencyConflict:
            raise HTTPException(status_code=422, detail="idempotency_key_conflict") from None
        if cached is not None:
            return JSONResponse(status_code=200, content=cached)
    await _require_plan_for_model(db, payload.get("model"), principal.plan)
    response = await handle_chat(db, principal, payload, uuid.uuid4().hex)
    if cacheable and response.status_code == 200:
        try:
            body = json.loads(response.body)
        except (ValueError, AttributeError):
            body = None
        if isinstance(body, dict):
            await idempotency.store(scope, idempotency_key, payload, body)
    return response


async def _require_plan_for_model(db: AsyncSession, model: object, plan: str) -> None:
    requested = model.strip() if isinstance(model, str) and model.strip() else None
    if requested is None:
        requested = await registry.resolve_default_model(db, plan=plan)
        if not requested:
            raise HTTPException(status_code=503, detail="AI_NO_MODEL_CONFIGURED")
    required = await registry.model_min_plan(db, requested)
    if required is None:
        return
    if PLAN_RANK.get(plan, 0) < PLAN_RANK.get(required, 0):
        raise HTTPException(status_code=403, detail="plan_required")


@router.get("/models")
async def list_models(
    principal: Principal = Depends(get_principal), db: AsyncSession = Depends(get_db)
):
    rows = await registry.enabled_models(db)
    default = await registry.resolve_default_model(db, plan=principal.plan)
    return {
        "models": [row.name for row in rows],
        "default": default,
        "modelGate": {row.name: row.min_plan for row in rows if row.min_plan is not None},
        "modelInfo": {
            row.name: {
                "displayName": row.display_name,
                "logoUrl": getattr(row, "logo_url", None),
                "contextWindow": getattr(row, "context_window", None),
                "maxOutputTokens": getattr(row, "max_output_tokens", None),
                "capabilities": list(getattr(row, "capabilities", None) or []),
                "reasoningEfforts": list(getattr(row, "reasoning_efforts", None) or []),
                "defaultReasoningEffort": getattr(row, "default_reasoning_effort", None),
                "thinkingToggle": "thinking_toggle" in set(getattr(row, "capabilities", None) or []),
            }
            for row in rows
        },
    }


@router.get("/pricing")
async def pricing(principal: Principal = Depends(get_principal), db: AsyncSession = Depends(get_db)):
    settings = ai_settings()
    rows = await registry.enabled_models(db)
    return {
        "unit": "1 AF = ceil(total_tokens/1000 × rate)",
        "defaultModel": await registry.resolve_default_model(db, plan=principal.plan),
        "models": {row.name: float(row.rate) for row in rows},
        "ocrFixedAf": settings.af_ocr_fixed,
        "modelGate": {row.name: row.min_plan for row in rows if row.min_plan is not None},
    }


@router.get("/keys")
async def list_keys(user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return {"keys": await key_service.list_for(db, user.id)}


@router.post("/keys", status_code=201)
async def create_key(
    body: KeyCreate, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    try:
        return await key_service.create(db, user.id, body.name, body.expires_at)
    except ApiKeyError as exc:
        raise _translate(exc) from None


@router.patch("/keys/{key_id}")
async def update_key(
    key_id: int,
    body: KeyUpdate,
    user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await key_service.update_key(db, key_id, user.id, user.is_owner, body.fields())
    except ApiKeyError as exc:
        raise _translate(exc) from None


@router.delete("/keys/{key_id}", status_code=204)
async def delete_key(
    key_id: int, user=Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    try:
        await key_service.delete_key(db, key_id, user.id, user.is_owner)
    except ApiKeyError as exc:
        raise _translate(exc) from None


@router.get("/quota")
async def my_quota(principal: Principal = Depends(get_principal), db: AsyncSession = Depends(get_db)):
    return await quota_service.snapshot(db, principal.user_id, principal.plan)


@router.get("/quota/{user_id}", deprecated=True)
async def user_quota(
    user_id: int, owner=Depends(require_owner), db: AsyncSession = Depends(get_db)
):
    target = await db.get(User, user_id)
    plan = await effective_plan(db, user_id, target.plan if target else "free")
    return await quota_service.snapshot(db, user_id, plan)


@router.put("/quota/{user_id}/limit", deprecated=True)
async def set_quota_limit(
    user_id: int,
    body: LimitUpdate,
    request: Request,
    owner=Depends(require_owner),
    db: AsyncSession = Depends(get_db),
):
    target = await db.get(User, user_id)
    plan = await effective_plan(db, user_id, target.plan if target else "free")
    try:
        return await quota_service.set_user_limit(
            db, user_id, body.limit_count, plan, audit=quota_audit(db, request, owner, "quota.limit", user_id),
        )
    except QuotaError as exc:
        raise _translate(exc) from None


@router.post("/quota/{user_id}/reset", deprecated=True)
async def reset_quota(
    user_id: int, request: Request, owner=Depends(require_owner), db: AsyncSession = Depends(get_db)
):
    target = await db.get(User, user_id)
    plan = await effective_plan(db, user_id, target.plan if target else "free")
    return await quota_service.reset_used(db, user_id, plan, audit=quota_audit(db, request, owner, "quota.reset", user_id))


@router.get("/usage/summary")
async def usage_summary(
    principal: Principal = Depends(get_principal), db: AsyncSession = Depends(get_db)
):
    period = quota_service.period_now()
    tz = ZoneInfo(ai_settings().quota_tz)
    start = datetime.strptime(period, "%Y%m").replace(tzinfo=tz)
    end = datetime(start.year + (start.month == 12), start.month % 12 + 1, 1, tzinfo=tz)
    result = await db.execute(
        select(
            func.count().label("calls"),
            func.coalesce(func.sum(AiUsageLog.units), 0).label("units"),
            func.coalesce(func.sum(AiUsageLog.prompt_tokens), 0).label("prompt_tokens"),
            func.coalesce(func.sum(AiUsageLog.completion_tokens), 0).label("completion_tokens"),
        ).where(
            AiUsageLog.user_id == principal.user_id,
            AiUsageLog.created_at >= start,
            AiUsageLog.created_at < end,
        )
    )
    row = result.one()
    return {
        "period": period,
        "calls": int(row.calls),
        "units": int(row.units),
        "prompt_tokens": int(row.prompt_tokens),
        "completion_tokens": int(row.completion_tokens),
    }
