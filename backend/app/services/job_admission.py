from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import event, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.ai.quota import PLAN_RANK
from app.core.config import settings
from app.models import Job, User

_WRITE_FLAG = "job_admission_wrote"


@event.listens_for(Session, "after_flush")
def _mark_flushed_writes(session: Session, flush_context) -> None:
    session.info[_WRITE_FLAG] = True


@event.listens_for(Session, "after_commit")
@event.listens_for(Session, "after_rollback")
def _clear_flushed_writes(session: Session) -> None:
    session.info.pop(_WRITE_FLAG, None)


def _has_writes(db: AsyncSession) -> bool:
    return bool(db.new or db.dirty or db.deleted or db.info.get(_WRITE_FLAG))


def _limit(value: object, fallback: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return fallback
    return parsed if parsed > 0 else fallback


async def admit_job(
    db: AsyncSession,
    user,
    kind: str,
    params: dict | None = None,
    prompt_version: str = "v1",
    reset_read_txn: bool = False,
) -> Job:
    user_id = int(user.id)
    plan = getattr(user, "plan", "free") or "free"
    dialect = db.get_bind().dialect.name
    if reset_read_txn and dialect == "sqlite" and not _has_writes(db):
        await db.rollback()
    if dialect == "postgresql":
        await db.execute(select(User.id).where(User.id == user_id).with_for_update())
    elif dialect == "sqlite":
        await db.execute(
            update(User)
            .where(User.id == user_id)
            .values(id=user_id)
            .execution_options(synchronize_session=False)
        )

    max_active = _limit(getattr(settings, "job_max_active_per_user", 20), 20)
    active = int(
        await db.scalar(
            select(func.count())
            .select_from(Job)
            .where(
                Job.user_id == user_id,
                Job.status.in_(("pending", "running")),
            )
        )
        or 0
    )
    if active >= max_active:
        raise HTTPException(status_code=429, detail="job_queue_full")

    rate = _limit(getattr(settings, "job_submit_rate_per_minute", 30), 30)
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=1)
    recent = int(
        await db.scalar(
            select(func.count())
            .select_from(Job)
            .where(Job.user_id == user_id, Job.created_at >= cutoff)
        )
        or 0
    )
    if recent >= rate:
        raise HTTPException(status_code=429, detail="job_submit_rate_limited")

    job = Job(
        user_id=user_id,
        kind=kind,
        params=params or {},
        status="pending",
        priority=PLAN_RANK.get(plan, 0),
        prompt_version=prompt_version,
    )
    db.add(job)
    await db.flush()
    return job
