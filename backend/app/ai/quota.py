from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.config import ai_settings
from app.models.ai import AiQuota

KIND = "af"
DAILY_KIND = "af_daily"
PLAN_RANK = {"free": 0, "premium": 1, "owner": 2}


class QuotaError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _now(now: datetime | None = None) -> datetime:
    tz = ZoneInfo(ai_settings().quota_tz)
    return now.astimezone(tz) if now else datetime.now(tz)


def period_now(now: datetime | None = None) -> str:
    return _now(now).strftime("%Y%m")


def day_period_now(now: datetime | None = None) -> str:
    return _now(now).strftime("%Y%m%d")


def default_limit_for(plan: str | None) -> int:
    settings = ai_settings()
    if plan == "owner":
        return 0
    if plan == "premium":
        return settings.monthly_af_premium
    return settings.monthly_af_free


def daily_limit_for(plan: str | None) -> int:
    settings = ai_settings()
    if plan == "owner":
        return 0
    if plan == "premium":
        return settings.daily_af_premium
    return settings.daily_af_free


def check_limit(limit_count: object) -> int:
    if isinstance(limit_count, bool) or not isinstance(limit_count, int) or limit_count < 0:
        raise QuotaError("AI_QUOTA_BAD_LIMIT", "limit_count must be a non-negative integer")
    return limit_count


async def _get_row(db: AsyncSession, user_id: int, period: str, kind: str = KIND) -> AiQuota | None:
    return await db.scalar(
        select(AiQuota).where(
            AiQuota.user_id == user_id, AiQuota.period == period, AiQuota.kind == kind
        )
    )


async def _ensure_row(
    db: AsyncSession, user_id: int, period: str, kind: str, limit_count: int
) -> AiQuota:
    row = await _get_row(db, user_id, period, kind)
    if row is not None:
        return row
    row = AiQuota(user_id=user_id, period=period, kind=kind, used=0, limit_count=limit_count)
    db.add(row)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        row = await _get_row(db, user_id, period, kind)
        if row is None:
            raise
        return row
    await db.refresh(row)
    return row


def _state(row: AiQuota | None, plan: str | None) -> tuple[int, int, str]:
    if row is None:
        return 0, default_limit_for(plan), "plan_default"
    if plan == "owner":
        return row.used, 0, "explicit"
    if row.limit_count == default_limit_for(plan):
        return row.used, row.limit_count, "explicit"
    return row.used, row.limit_count, "override"


async def _daily_state(db: AsyncSession, user_id: int, plan: str | None) -> tuple[int, int] | None:
    cap = daily_limit_for(plan)
    if cap <= 0:
        return None
    row = await _get_row(db, user_id, day_period_now(), DAILY_KIND)
    if row is None:
        return 0, cap
    return row.used, row.limit_count


async def peek(
    db: AsyncSession, user_id: int, plan: str | None, amount: int = 1
) -> tuple[bool, int, int]:
    units = max(0, int(amount))
    row = await _get_row(db, user_id, period_now())
    used, limit, _ = _state(row, plan)
    if plan == "owner":
        return True, used, limit
    if used + units > limit:
        return False, used, limit
    daily = await _daily_state(db, user_id, plan)
    if daily is not None and daily[0] + units > daily[1]:
        return False, used, limit
    return True, used, limit


async def consume(
    db: AsyncSession, user_id: int, plan: str | None, amount: int
) -> tuple[bool, int, int]:
    units = max(0, int(amount))
    period = period_now()
    day_period = day_period_now()
    cap = daily_limit_for(plan)
    try:
        await _ensure_row(db, user_id, period, KIND, default_limit_for(plan))
        if cap > 0:
            await _ensure_row(db, user_id, day_period, DAILY_KIND, cap)
        monthly_update = (
            update(AiQuota)
            .where(
                AiQuota.user_id == user_id,
                AiQuota.period == period,
                AiQuota.kind == KIND,
            )
            .values(used=AiQuota.used + units)
            .returning(AiQuota.used, AiQuota.limit_count)
        )
        if plan != "owner":
            monthly_update = monthly_update.where(AiQuota.used + units <= AiQuota.limit_count)
        monthly = await db.execute(monthly_update)
        row = monthly.first()
        if row is None:
            await db.rollback()
            return await _denied(db, user_id, period, plan)
        if cap > 0:
            daily = await db.execute(
                update(AiQuota)
                .where(
                    AiQuota.user_id == user_id,
                    AiQuota.period == day_period,
                    AiQuota.kind == DAILY_KIND,
                    AiQuota.used + units <= AiQuota.limit_count,
                )
                .values(used=AiQuota.used + units)
                .returning(AiQuota.used)
            )
            if daily.first() is None:
                await db.rollback()
                return await _denied(db, user_id, period, plan)
        used, limit = int(row[0]), int(row[1])
        await db.commit()
        return True, used, 0 if plan == "owner" else limit
    except Exception:
        await db.rollback()
        raise


async def _denied(
    db: AsyncSession, user_id: int, period: str, plan: str | None
) -> tuple[bool, int, int]:
    existing = await _get_row(db, user_id, period)
    used, limit, _ = _state(existing, plan)
    return False, used, limit


async def snapshot(db: AsyncSession, user_id: int, plan: str | None) -> dict:
    period = period_now()
    row = await _get_row(db, user_id, period)
    used, limit, source = _state(row, plan)
    fuel: dict = {
        "period": period,
        "used": used,
        "limit": limit,
        "plan": plan or "free",
        "source": source,
        "unlimited": plan == "owner",
    }
    daily = await _daily_state(db, user_id, plan)
    if daily is not None:
        fuel["daily"] = {"period": day_period_now(), "used": daily[0], "limit": daily[1]}
    return {"fuel": fuel}


async def set_user_limit(
    db: AsyncSession, user_id: int, limit_count: object, plan: str = "free", *,
    audit: Callable[[dict, dict], None] | None = None,
) -> dict:
    target = check_limit(limit_count)
    period = period_now()
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    await db.execute(insert(AiQuota).values(
        user_id=user_id, period=period, kind=KIND, used=0, limit_count=default_limit_for(plan),
    ).on_conflict_do_nothing(index_elements=["user_id", "period", "kind"]))
    return await _change_monthly(db, user_id, period, plan, {"limit_count": target}, audit)


async def _change_monthly(db, user_id, period, plan, values, audit) -> dict:
    conditions = (AiQuota.user_id == user_id, AiQuota.period == period, AiQuota.kind == KIND)
    if db.get_bind().dialect.name == "sqlite":
        await db.execute(update(AiQuota).where(*conditions).where(False).values(used=AiQuota.used))
    row = await db.scalar(
        select(AiQuota).where(*conditions).with_for_update().execution_options(populate_existing=True)
    )
    used, limit, _ = _state(row, plan)
    before = {"period": period, "kind": KIND, "used": used, "limit": limit}
    after = before.copy()
    if row is not None:
        for key, value in values.items():
            setattr(row, key, value)
        after.update(used=row.used, limit=row.limit_count if "limit_count" in values or plan != "owner" else 0)
    if audit is not None:
        audit(before, after)
    await db.commit()
    return after


async def reset_used(
    db: AsyncSession, user_id: int, plan: str = "free", *,
    audit: Callable[[dict, dict], None] | None = None,
) -> dict:
    return await _change_monthly(db, user_id, period_now(), plan, {"used": 0}, audit)
