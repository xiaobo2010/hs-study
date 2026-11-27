from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import quota as quota_service
from app.core import idempotency
from app.core.deps import CurrentUser, get_current_user
from app.core.grants import as_utc, best_grant, effective_plan, grant_view, hash_code
from app.core.idempotency import IdempotencyConflict
from app.db.engine import get_db
from app.models.ai import AiQuota
from app.models.redeem import RedeemCode, Redemption, UserPlanGrant
from app.models.user import User

router = APIRouter(prefix="/sponsor", tags=["sponsor"])


class RedeemIn(BaseModel):
    code: str


async def _claim(db: AsyncSession, row: RedeemCode, now: datetime) -> dict | None:
    result = await db.execute(
        update(RedeemCode)
        .where(
            RedeemCode.id == row.id,
            RedeemCode.enabled.is_(True),
            or_(RedeemCode.expires_at.is_(None), RedeemCode.expires_at > now),
            RedeemCode.used_count < RedeemCode.max_uses,
        )
        .values(used_count=RedeemCode.used_count + 1)
        .returning(RedeemCode.id, RedeemCode.grants)
        .execution_options(synchronize_session=False)
    )
    claimed = result.first()
    return dict(claimed.grants or {}) if claimed is not None else None


async def _claim_error(db: AsyncSession, code_id: int, now: datetime) -> HTTPException:
    await db.rollback()
    fresh = await db.scalar(
        select(RedeemCode)
        .where(RedeemCode.id == code_id)
        .execution_options(populate_existing=True)
    )
    if fresh is None:
        return HTTPException(status_code=404, detail="redeem_invalid_code")
    if not fresh.enabled:
        return HTTPException(status_code=422, detail="redeem_code_disabled")
    if fresh.expires_at is not None and as_utc(fresh.expires_at) <= now:
        return HTTPException(status_code=422, detail="redeem_code_expired")
    return HTTPException(status_code=422, detail="redeem_code_exhausted")


async def _redeem(db: AsyncSession, user: CurrentUser, code: str) -> dict:
    row = await db.scalar(select(RedeemCode).where(RedeemCode.code_hash == hash_code(code)))
    if row is None:
        raise HTTPException(status_code=404, detail="redeem_invalid_code")
    now = datetime.now(timezone.utc)
    merged = await effective_plan(db, user.id, user.plan)
    grants = dict(row.grants or {})
    claimable = (
        row.enabled
        and (row.expires_at is None or as_utc(row.expires_at) > now)
        and row.used_count < row.max_uses
    )
    if "af" in grants and claimable:
        await quota_service.prepare_rows(db, user.id, merged)
    code_id = row.id
    claimed = await _claim(db, row, now)
    if claimed is None:
        raise await _claim_error(db, code_id, now)
    try:
        db.add(
            Redemption(
                code_id=row.id,
                user_id=user.id,
                granted=claimed,
            )
        )
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(status_code=422, detail="redeem_already_used") from None
        granted_out: dict = {}
        plan_name = str(claimed["plan"]) if claimed.get("plan") else None
        expires_at: datetime | None = None
        if plan_name is not None:
            days = claimed.get("planDays")
            expires_at = now + timedelta(days=int(days)) if days else None
            db.add(
                UserPlanGrant(
                    user_id=user.id,
                    plan=plan_name,
                    expires_at=expires_at,
                    source="redeem",
                    source_code_id=row.id,
                )
            )
            await db.flush()
        after_plan = await effective_plan(db, user.id, user.plan)
        await quota_service.sync_plan_budget(db, user.id, merged, after_plan)
        if "af" in claimed:
            amount = int(claimed["af"])
            await db.execute(
                update(AiQuota)
                .where(
                    AiQuota.user_id == user.id,
                    AiQuota.period == quota_service.period_now(),
                    AiQuota.kind == quota_service.KIND,
                )
                .values(
                    limit_count=AiQuota.limit_count + amount,
                    budget_source=quota_service.BUDGET_OVERRIDE,
                    budget_plan=None,
                )
            )
            granted_out["af"] = amount
        if plan_name is not None:
            granted_out["plan"] = plan_name
            if expires_at is not None:
                granted_out["planExpiresAt"] = expires_at.isoformat()
        await db.commit()
    except HTTPException:
        raise
    except Exception:
        await db.rollback()
        raise
    return {"granted": granted_out}


@router.post("/redeem")
async def redeem(
    body: RedeemIn,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    scope = f"redeem:{user.id}"
    payload = {"code": body.code}
    if idempotency_key:
        try:
            cached = await idempotency.replay(scope, idempotency_key, payload)
        except IdempotencyConflict:
            raise HTTPException(status_code=422, detail="idempotency_key_conflict") from None
        if cached is not None:
            return cached
    result = await _redeem(db, user, body.code)
    if idempotency_key:
        await idempotency.store(scope, idempotency_key, payload, result)
    return result


@router.get("/status")
async def sponsor_status(
    user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    stored = await db.get(User, user.id)
    group_plan = (stored.plan if stored else None) or "free"
    merged = await effective_plan(db, user.id, group_plan)
    grant = await best_grant(db, user.id)
    snap = await quota_service.snapshot(db, user.id, merged)
    rows = (
        await db.execute(
            select(Redemption, RedeemCode)
            .outerjoin(RedeemCode, Redemption.code_id == RedeemCode.id)
            .where(Redemption.user_id == user.id)
            .order_by(Redemption.id.desc())
            .limit(10)
        )
    ).all()
    return {
        "effectivePlan": merged,
        "groupPlan": group_plan,
        "grant": grant_view(grant) if grant is not None else None,
        "fuel": snap["fuel"],
        "redeemHistory": [
            {
                "codeHint": code.code_hint if code is not None else None,
                "granted": redemption.granted or {},
                "createdAt": redemption.created_at.isoformat()
                if redemption.created_at
                else None,
            }
            for redemption, code in rows
        ],
    }
