from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import case, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.config import ai_settings
from app.models.ai import AiQuota, AiQuotaReservation

KIND = "af"
DAILY_KIND = "af_daily"
PLAN_RANK = {"free": 0, "premium": 1, "ultra": 2, "owner": 3}
BUDGET_PLAN = "plan"
BUDGET_OVERRIDE = "override"


class QuotaError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        *,
        used: int | None = None,
        limit: int | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.used = used
        self.limit = limit

    @property
    def detail(self) -> dict:
        if self.used is None or self.limit is None:
            return {}
        return {"used": self.used, "limit": self.limit}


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


async def _ensure_row_pending(
    db: AsyncSession,
    user_id: int,
    period: str,
    kind: str,
    limit_count: int,
    plan: str | None = None,
) -> AiQuota:
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    await db.execute(
        insert(AiQuota)
        .values(
            user_id=user_id,
            period=period,
            kind=kind,
            used=0,
            reserved=0,
            limit_count=limit_count,
            budget_source=BUDGET_PLAN if plan is not None else None,
            budget_plan=plan,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "period", "kind"])
    )
    row = await _get_row(db, user_id, period, kind)
    if row is None:
        raise QuotaError("AI_QUOTA_UNAVAILABLE", "quota row unavailable", 503)
    return row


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
    if used + (row.reserved if row is not None else 0) + units > limit:
        return False, used, limit
    daily = _daily_values(daily_row, plan)
    if (
        daily is not None
        and daily[0] + (daily_row.reserved if daily_row is not None else 0) + units > daily[1]
    ):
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
        row = await _ensure_row_pending(db, user_id, period, KIND, default_limit_for(plan), plan)
        daily_row = None
        if daily_tracked:
            daily_row = await _ensure_row_pending(db, user_id, day_period, DAILY_KIND, cap, plan)
        await _reconcile(db, row, plan)
        if daily_tracked:
            await _reconcile(db, daily_row, plan, daily=True)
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
            monthly_update = monthly_update.where(
                AiQuota.used + AiQuota.reserved + units <= AiQuota.limit_count
            )
        monthly = await db.execute(monthly_update)
        charged = monthly.first()
        if charged is None:
            await db.rollback()
            return await _denied(db, user_id, period, plan)
        if daily_tracked:
            daily = await db.execute(
                update(AiQuota)
                .where(
                    AiQuota.user_id == user_id,
                    AiQuota.period == day_period,
                    AiQuota.kind == DAILY_KIND,
                    AiQuota.used + AiQuota.reserved + units <= AiQuota.limit_count,
                )
                .values(used=AiQuota.used + units)
                .returning(AiQuota.used)
            )
            if daily.first() is None:
                await db.rollback()
                return await _denied(db, user_id, period, plan)
        used, limit = int(charged[0]), int(charged[1])
        await db.commit()
        return True, used, 0 if plan == "owner" else limit
    except QuotaError:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        raise


async def _denied(
    db: AsyncSession, user_id: int, period: str, plan: str | None
) -> tuple[bool, int, int]:
    existing = await _get_row(db, user_id, period)
    used, limit, _ = _state(existing, plan)
    return False, used, limit


@dataclass(frozen=True)
class ReservationOutcome:
    id: str
    amount: int
    billed_units: int
    charged_units: int
    overage_units: int
    already_settled: bool = False


async def reserve(
    db: AsyncSession,
    user_id: int,
    plan: str | None,
    amount: int,
    *,
    request_id: str,
    endpoint: str,
    rate: float,
    model: str,
    model_id: int | None = None,
    provider_id: int | None = None,
    provider_name_snapshot: str | None = None,
    upstream_name_snapshot: str | None = None,
    rating_target_id: int | None = None,
    now: datetime | None = None,
) -> str:
    units = max(0, int(amount))
    if units < 0 or isinstance(amount, bool):
        raise QuotaError("AI_QUOTA_BAD_AMOUNT", "reservation amount must be non-negative")
    period = period_now(now)
    day_period = day_period_now(now)
    owner = plan == "owner"
    try:
        await _ensure_row_pending(db, user_id, period, KIND, default_limit_for(plan), plan)
        if not owner:
            await _ensure_row_pending(
                db, user_id, day_period, DAILY_KIND, daily_limit_for(plan), plan
            )
        await _reconcile(db, await _get_row(db, user_id, period, KIND), plan)
        if not owner:
            await _reconcile(
                db,
                await _get_row(db, user_id, day_period, DAILY_KIND),
                plan,
                daily=True,
            )
        monthly_update = (
            update(AiQuota)
            .where(
                AiQuota.user_id == user_id,
                AiQuota.period == period,
                AiQuota.kind == KIND,
            )
            .values(reserved=AiQuota.reserved + units)
            .returning(AiQuota.used, AiQuota.reserved, AiQuota.limit_count)
        )
        if not owner:
            monthly_update = monthly_update.where(
                AiQuota.used + AiQuota.reserved + units <= AiQuota.limit_count
            )
        monthly = (await db.execute(monthly_update)).first()
        if monthly is None:
            await db.rollback()
            used, limit = await _denied_state(db, user_id, period, plan)
            raise QuotaError(
                "AI_QUOTA_EXCEEDED", "monthly quota exceeded", 429, used=used, limit=limit
            )
        if not owner:
            daily = (
                await db.execute(
                    update(AiQuota)
                    .where(
                        AiQuota.user_id == user_id,
                        AiQuota.period == day_period,
                        AiQuota.kind == DAILY_KIND,
                        AiQuota.used + AiQuota.reserved + units <= AiQuota.limit_count,
                    )
                    .values(reserved=AiQuota.reserved + units)
                    .returning(AiQuota.used)
                )
            ).first()
            if daily is None:
                await db.rollback()
                used, limit = await _denied_state(db, user_id, period, plan)
                raise QuotaError(
                    "AI_QUOTA_EXCEEDED", "daily quota exceeded", 429, used=used, limit=limit
                )
        reservation = AiQuotaReservation(
            id=str(uuid.uuid4()),
            user_id=user_id,
            request_id=request_id,
            endpoint=endpoint,
            plan=plan,
            period=period,
            day_period=None if owner else day_period,
            amount=units,
            rate=rate,
            status="active",
            model=model,
            model_id=model_id,
            provider_id=provider_id,
            provider_name_snapshot=provider_name_snapshot,
            upstream_name_snapshot=upstream_name_snapshot,
            rating_target_id=rating_target_id,
        )
        db.add(reservation)
        await db.commit()
        return reservation.id
    except QuotaError:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        raise


async def _denied_state(
    db: AsyncSession, user_id: int, period: str, plan: str | None
) -> tuple[int, int]:
    existing = await _get_row(db, user_id, period)
    used, limit, _ = _state(existing, plan)
    return used, limit


async def _release_and_charge_row(
    db: AsyncSession,
    *,
    user_id: int,
    period: str,
    kind: str,
    amount: int,
    billed_units: int,
    capped: bool,
) -> tuple[int, int] | None:
    released = (
        await db.execute(
            update(AiQuota)
            .where(
                AiQuota.user_id == user_id,
                AiQuota.period == period,
                AiQuota.kind == kind,
            )
            .values(
                reserved=case(
                    (AiQuota.reserved >= amount, AiQuota.reserved - amount),
                    else_=0,
                )
            )
            .returning(AiQuota.used, AiQuota.reserved, AiQuota.limit_count)
        )
    ).first()
    if released is None:
        return None
    used, reserved, limit = int(released[0]), int(released[1]), int(released[2])
    charge = max(0, int(billed_units))
    if capped:
        charge = min(charge, max(0, limit - used - reserved))
    for _ in range(2):
        stmt = (
            update(AiQuota)
            .where(
                AiQuota.user_id == user_id,
                AiQuota.period == period,
                AiQuota.kind == kind,
            )
            .values(used=AiQuota.used + charge)
            .returning(AiQuota.used)
        )
        if capped:
            stmt = stmt.where(
                AiQuota.used + AiQuota.reserved + charge <= AiQuota.limit_count
            )
        updated = (await db.execute(stmt)).first()
        if updated is not None:
            return charge, limit
        if not capped:
            break
        fresh = (
            await db.execute(
                select(AiQuota.used, AiQuota.reserved, AiQuota.limit_count).where(
                    AiQuota.user_id == user_id,
                    AiQuota.period == period,
                    AiQuota.kind == kind,
                )
            )
        ).first()
        if fresh is None:
            break
        charge = min(charge, max(0, int(fresh[2]) - int(fresh[0]) - int(fresh[1])))
    return 0, limit


async def settle_reservation(
    db: AsyncSession, reservation_id: str, billed_units: int
) -> ReservationOutcome:
    billed = max(0, int(billed_units))
    claimed = (
        await db.execute(
            update(AiQuotaReservation)
            .where(
                AiQuotaReservation.id == reservation_id,
                AiQuotaReservation.status == "active",
            )
            .values(
                status="settled",
                billed_units=billed,
                charged_units=0,
                overage_units=0,
            )
            .returning(AiQuotaReservation.user_id)
        )
    ).first()
    if claimed is None:
        existing = await db.get(AiQuotaReservation, reservation_id)
        if existing is None:
            raise QuotaError("AI_RESERVATION_NOT_FOUND", "reservation not found", 409)
        return ReservationOutcome(
            id=existing.id,
            amount=existing.amount,
            billed_units=int(existing.billed_units or 0),
            charged_units=int(existing.charged_units or 0),
            overage_units=int(existing.overage_units or 0),
            already_settled=True,
        )
    reservation = await db.get(AiQuotaReservation, reservation_id)
    if reservation is None:
        raise QuotaError("AI_RESERVATION_NOT_FOUND", "reservation not found", 409)
    owner = reservation.plan == "owner"
    monthly = await _release_and_charge_row(
        db,
        user_id=reservation.user_id,
        period=reservation.period,
        kind=KIND,
        amount=reservation.amount,
        billed_units=billed,
        capped=not owner,
    )
    if monthly is None:
        raise QuotaError("AI_QUOTA_ROW_MISSING", "quota row missing", 409)
    charged = monthly[0]
    if not owner and reservation.day_period:
        daily = await _release_and_charge_row(
            db,
            user_id=reservation.user_id,
            period=reservation.day_period,
            kind=DAILY_KIND,
            amount=reservation.amount,
            billed_units=charged,
            capped=True,
        )
        if daily is None:
            raise QuotaError("AI_QUOTA_ROW_MISSING", "daily quota row missing", 409)
        charged = min(charged, daily[0])
        if daily[0] != monthly[0]:
            await db.execute(
                update(AiQuota)
                .where(
                    AiQuota.user_id == reservation.user_id,
                    AiQuota.period == reservation.period,
                    AiQuota.kind == KIND,
                )
                .values(used=AiQuota.used - (monthly[0] - charged))
            )
    overage = max(0, billed - charged)
    reservation.billed_units = billed
    reservation.charged_units = charged
    reservation.overage_units = overage
    return ReservationOutcome(
        id=reservation.id,
        amount=reservation.amount,
        billed_units=billed,
        charged_units=charged,
        overage_units=overage,
    )


async def active_reservations(
    db: AsyncSession, *, user_id: int | None = None, older_than: datetime | None = None
) -> list[AiQuotaReservation]:
    stmt = select(AiQuotaReservation).where(AiQuotaReservation.status == "active")
    if user_id is not None:
        stmt = stmt.where(AiQuotaReservation.user_id == user_id)
    if older_than is not None:
        stmt = stmt.where(AiQuotaReservation.created_at < older_than)
    return list(
        (await db.scalars(stmt.order_by(AiQuotaReservation.created_at))).all()
    )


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
        "reserved": int(row.reserved if row is not None else 0),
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
