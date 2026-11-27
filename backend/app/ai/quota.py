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
PLAN_RANK = {"free": 0, "premium": 1, "ultra": 2, "owner": 3}
BUDGET_PLAN = "plan"
BUDGET_OVERRIDE = "override"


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
    if plan == "ultra":
        return settings.monthly_af_ultra
    if plan == "premium":
        return settings.monthly_af_premium
    return settings.monthly_af_free


def daily_limit_for(plan: str | None) -> int:
    settings = ai_settings()
    if plan == "owner":
        return 0
    if plan == "ultra":
        return settings.daily_af_ultra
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
    db: AsyncSession,
    user_id: int,
    period: str,
    kind: str,
    limit_count: int,
    plan: str | None = None,
) -> AiQuota:
    row = await _get_row(db, user_id, period, kind)
    if row is not None:
        return row
    row = AiQuota(
        user_id=user_id,
        period=period,
        kind=kind,
        used=0,
        limit_count=limit_count,
        budget_source=BUDGET_PLAN if plan is not None else None,
        budget_plan=plan,
    )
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


def _default_for(plan: str | None, daily: bool) -> int:
    return daily_limit_for(plan) if daily else default_limit_for(plan)


async def _reconcile(
    db: AsyncSession, row: AiQuota | None, plan: str | None, *, daily: bool = False
) -> bool:
    if row is None or plan is None or row.budget_source != BUDGET_PLAN:
        return False
    if row.budget_plan == plan:
        return False
    old_plan = row.budget_plan
    old_limit = row.limit_count
    new_limit = _default_for(plan, daily)
    result = await db.execute(
        update(AiQuota)
        .where(
            AiQuota.id == row.id,
            AiQuota.budget_source == BUDGET_PLAN,
            AiQuota.budget_plan == old_plan,
            AiQuota.limit_count == old_limit,
        )
        .values(limit_count=new_limit, budget_plan=plan)
        .execution_options(synchronize_session=False)
    )
    if not result.rowcount:
        await db.refresh(row)
        return False
    row.limit_count = new_limit
    row.budget_plan = plan
    return True


async def _rewrite_plan_row(
    db: AsyncSession,
    row: AiQuota,
    before_plan: str | None,
    after_plan: str | None,
    *,
    daily: bool,
) -> None:
    new_limit = _default_for(after_plan, daily)
    if row.budget_source == BUDGET_PLAN:
        old_plan = row.budget_plan
        if old_plan == after_plan:
            return
        result = await db.execute(
            update(AiQuota)
            .where(
                AiQuota.id == row.id,
                AiQuota.budget_source == BUDGET_PLAN,
                AiQuota.budget_plan == old_plan,
            )
            .values(limit_count=new_limit, budget_plan=after_plan)
            .execution_options(synchronize_session=False)
        )
    elif row.budget_source is None:
        previous = _default_for(before_plan, daily)
        if row.limit_count != previous:
            return
        result = await db.execute(
            update(AiQuota)
            .where(
                AiQuota.id == row.id,
                AiQuota.budget_source.is_(None),
                AiQuota.limit_count == previous,
            )
            .values(
                limit_count=new_limit,
                budget_source=BUDGET_PLAN,
                budget_plan=after_plan,
            )
            .execution_options(synchronize_session=False)
        )
    else:
        return
    if not result.rowcount:
        await db.refresh(row)
        return
    row.limit_count = new_limit
    row.budget_plan = after_plan
    if row.budget_source is None:
        row.budget_source = BUDGET_PLAN


async def prepare_rows(db: AsyncSession, user_id: int, plan: str | None) -> None:
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    await db.execute(
        insert(AiQuota)
        .values(
            user_id=user_id,
            period=period_now(),
            kind=KIND,
            used=0,
            limit_count=default_limit_for(plan),
            budget_source=BUDGET_PLAN,
            budget_plan=plan,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "period", "kind"])
    )
    if plan == "owner":
        return
    await db.execute(
        insert(AiQuota)
        .values(
            user_id=user_id,
            period=day_period_now(),
            kind=DAILY_KIND,
            used=0,
            limit_count=daily_limit_for(plan),
            budget_source=BUDGET_PLAN,
            budget_plan=plan,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "period", "kind"])
    )


async def sync_plan_budget(
    db: AsyncSession, user_id: int, before_plan: str | None, after_plan: str | None
) -> None:
    if before_plan == after_plan:
        return
    monthly = await _get_row(db, user_id, period_now(), KIND)
    if monthly is not None:
        await _rewrite_plan_row(db, monthly, before_plan, after_plan, daily=False)
    daily = await _get_row(db, user_id, day_period_now(), DAILY_KIND)
    if daily is not None:
        await _rewrite_plan_row(db, daily, before_plan, after_plan, daily=True)


def _state(row: AiQuota | None, plan: str | None) -> tuple[int, int, str]:
    if row is None:
        return 0, default_limit_for(plan), "plan_default"
    if plan == "owner":
        return row.used, 0, "explicit"
    if row.limit_count == default_limit_for(plan):
        return row.used, row.limit_count, "explicit"
    return row.used, row.limit_count, "override"


def _daily_values(row: AiQuota | None, plan: str | None) -> tuple[int, int] | None:
    if plan == "owner":
        return None
    if row is None:
        return 0, daily_limit_for(plan)
    return row.used, row.limit_count


async def peek(
    db: AsyncSession, user_id: int, plan: str | None, amount: int = 1
) -> tuple[bool, int, int]:
    units = max(0, int(amount))
    row = await _get_row(db, user_id, period_now())
    monthly_changed = await _reconcile(db, row, plan)
    daily_row = await _get_row(db, user_id, day_period_now(), DAILY_KIND)
    daily_changed = await _reconcile(db, daily_row, plan, daily=True)
    if monthly_changed or daily_changed:
        await db.commit()
    used, limit, _ = _state(row, plan)
    if plan == "owner":
        return True, used, limit
    if used + units > limit:
        return False, used, limit
    daily = _daily_values(daily_row, plan)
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
    daily_tracked = plan != "owner"
    try:
        row = await _ensure_row(db, user_id, period, KIND, default_limit_for(plan), plan)
        daily_row = None
        if daily_tracked:
            daily_row = await _ensure_row(db, user_id, day_period, DAILY_KIND, cap, plan)
        monthly_changed = await _reconcile(db, row, plan)
        daily_changed = False
        if daily_tracked:
            daily_changed = await _reconcile(db, daily_row, plan, daily=True)
        if monthly_changed or daily_changed:
            await db.commit()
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
        if daily_tracked:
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
    monthly_changed = await _reconcile(db, row, plan)
    daily_row = await _get_row(db, user_id, day_period_now(), DAILY_KIND)
    daily_changed = await _reconcile(db, daily_row, plan, daily=True)
    if monthly_changed or daily_changed:
        await db.commit()
    used, limit, source = _state(row, plan)
    fuel: dict = {
        "period": period,
        "used": used,
        "limit": limit,
        "plan": plan or "free",
        "source": source,
        "unlimited": plan == "owner",
    }
    daily = _daily_values(daily_row, plan)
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
        user_id=user_id, period=period, kind=KIND, used=0,
        limit_count=default_limit_for(plan), budget_source=BUDGET_PLAN, budget_plan=plan,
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
        if "limit_count" in values:
            row.budget_source = BUDGET_OVERRIDE
            row.budget_plan = None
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
