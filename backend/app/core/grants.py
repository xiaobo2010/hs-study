from __future__ import annotations

import hashlib
import string
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.quota import PLAN_RANK
from app.models.redeem import UserPlanGrant

CODE_PREFIX = "STAIRS"
_ALPHABET = string.ascii_uppercase + string.digits


def as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def hash_code(code: str) -> str:
    return hashlib.sha256(str(code).encode("utf-8")).hexdigest()


def code_hint(code: str) -> str:
    body = code[len(CODE_PREFIX) + 1 :] if code.startswith(f"{CODE_PREFIX}-") else code
    head = body.replace("-", "")[:8]
    tail = code[-2:]
    return f"{CODE_PREFIX}-{head}…{tail}"


def merged_plan(base_plan: str | None, grants: list[UserPlanGrant]) -> str:
    best = base_plan or "free"
    for grant in grants:
        plan = grant.plan
        if plan not in PLAN_RANK or plan == "owner":
            continue
        if PLAN_RANK[plan] > PLAN_RANK.get(best, 0):
            best = plan
    return best


def _active(rows: list[UserPlanGrant], now: datetime) -> list[UserPlanGrant]:
    return [row for row in rows if row.expires_at is None or as_utc(row.expires_at) > now]


async def active_grants(db: AsyncSession, user_id: int) -> list[UserPlanGrant]:
    rows = list(
        (
            await db.execute(select(UserPlanGrant).where(UserPlanGrant.user_id == user_id))
        )
        .scalars()
        .all()
    )
    return _active(rows, datetime.now(timezone.utc))


async def active_grants_for(
    db: AsyncSession, user_ids: list[int]
) -> dict[int, list[UserPlanGrant]]:
    result: dict[int, list[UserPlanGrant]] = {user_id: [] for user_id in user_ids}
    if not user_ids:
        return result
    rows = (
        (
            await db.execute(
                select(UserPlanGrant).where(UserPlanGrant.user_id.in_(user_ids))
            )
        )
        .scalars()
        .all()
    )
    now = datetime.now(timezone.utc)
    for row in _active(list(rows), now):
        result.setdefault(row.user_id, []).append(row)
    return result


async def effective_plan(db: AsyncSession, user_id: int, base_plan: str | None) -> str:
    return merged_plan(base_plan, await active_grants(db, user_id))


def grant_view(row: UserPlanGrant) -> dict:
    return {
        "plan": row.plan,
        "expiresAt": row.expires_at.isoformat() if row.expires_at else None,
        "source": row.source,
    }


def _grant_rank(row: UserPlanGrant) -> tuple[int, int, float]:
    expires = as_utc(row.expires_at).timestamp() if row.expires_at else float("inf")
    return (PLAN_RANK.get(row.plan, 0), 1 if row.expires_at is None else 0, expires)


async def best_grant(db: AsyncSession, user_id: int) -> UserPlanGrant | None:
    rows = await active_grants(db, user_id)
    if not rows:
        return None
    return max(rows, key=_grant_rank)
