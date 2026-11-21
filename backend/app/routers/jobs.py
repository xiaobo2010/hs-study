from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.quota import PLAN_RANK
from app.core.deps import CurrentUser, apply_cursor, apply_user_scope, get_current_user
from app.db.engine import get_db
from app.models import Job
from app.schemas.jobs import JobOut

router = APIRouter(prefix="/jobs", tags=["jobs"])

JobStatus = Literal["pending", "running", "done", "failed"]


async def _enqueue_job(
    db: AsyncSession,
    user: CurrentUser,
    kind: str,
    params: dict | None = None,
    prompt_version: str = "v1",
) -> Job:
    job = Job(
        user_id=user.id,
        kind=kind,
        params=params or {},
        status="pending",
        priority=PLAN_RANK.get(user.plan, 0),
        prompt_version=prompt_version,
    )
    db.add(job)
    await db.flush()
    return job


async def create_job(
    db: AsyncSession,
    user: CurrentUser,
    kind: str,
    params: dict | None = None,
    prompt_version: str = "v1",
) -> Job:
    job = await _enqueue_job(db, user, kind, params, prompt_version)
    await db.commit()
    await db.refresh(job)
    return job


@router.get("", response_model=list[JobOut])
async def list_jobs(
    status_filter: JobStatus | None = Query(default=None, alias="status"),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[JobOut]:
    stmt = apply_user_scope(select(Job), Job, user)
    if status_filter is not None:
        stmt = stmt.where(Job.status == status_filter)
    stmt = apply_cursor(stmt, Job, cursor, limit)
    jobs = (await db.execute(stmt)).scalars().all()
    return [JobOut.model_validate(job) for job in jobs]


@router.get("/{job_id}", response_model=JobOut)
async def read_job(
    job_id: int,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> JobOut:
    stmt = apply_user_scope(select(Job), Job, user).where(Job.id == job_id)
    job = (await db.execute(stmt)).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="job_not_found")
    return JobOut.model_validate(job)
