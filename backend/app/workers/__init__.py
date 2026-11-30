from __future__ import annotations

import asyncio
import contextlib
import logging
import random
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.engine import SessionLocal
from app.models.jobs import Job
from app.ai import billing
from app.workers.context import (
    JobContext,
    bind_job_context,
    lease_fence,
    release_job_context,
)

_logger = logging.getLogger(__name__)
POLL_INTERVAL_S = 0.25
SWEEP_INTERVAL_S = 5.0
BACKOFF_BASE_S = 5.0

# 默认可重试错误码：仅上游瞬时故障（AI/MEM 同族，与 app/ai/providers.py、
# app/ai/memory_providers.py 各自的 RETRYABLE_CODES 对齐）。
# 业务 handler 无需感知该集合——分类统一在框架层完成。
RETRYABLE_CODES = frozenset(
    {
        "AI_UPSTREAM_TIMEOUT",
        "AI_UPSTREAM_RATE_LIMITED",
        "AI_UPSTREAM_UNAVAILABLE",
        "MEM_UPSTREAM_TIMEOUT",
        "MEM_UPSTREAM_UNAVAILABLE",
        "MEM_UPSTREAM_RATE_LIMITED",
    }
)

_handlers: dict[str, object] = {}
_LEASE_LOST = object()
_health: dict[str, object] = {
    "running": False,
    "last_progress": None,
    "last_sweep": None,
}


def worker_health() -> dict[str, object]:
    return {
        "running": bool(_health["running"]),
        "last_progress_monotonic": _health["last_progress"],
        "last_sweep_monotonic": _health["last_sweep"],
    }


class WorkerError(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


def register(kind: str):
    def decorator(handler):
        _handlers[kind] = handler
        return handler

    return decorator


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def claim_next(db: AsyncSession) -> Job | None:
    now = _utcnow()
    row = (
        await db.execute(
            select(Job.id, Job.attempts)
            .where(
                Job.status == "pending",
                (Job.lease_expires_at.is_(None)) | (Job.lease_expires_at <= now),
            )
            .order_by(Job.priority.desc(), Job.id)
            .limit(1)
        )
    ).first()
    if row is None:
        return None
    if not await _claim(db, int(row.id), int(row.attempts), now):
        return None
    return await db.scalar(select(Job).where(Job.id == row.id))


async def _claim(db: AsyncSession, job_id: int, attempts: int, now: datetime) -> bool:
    lease_until = now + timedelta(seconds=settings.job_lease_seconds)
    result = await db.execute(
        update(Job)
        .where(
            Job.id == job_id,
            Job.status == "pending",
            Job.attempts == attempts,
            (Job.lease_expires_at.is_(None)) | (Job.lease_expires_at <= now),
        )
        .values(status="running", lease_expires_at=lease_until)
    )
    await db.commit()
    return result.rowcount == 1


async def _expired_rows(db: AsyncSession, now: datetime) -> list[tuple[int, int, datetime | None]]:
    rows = (
        await db.execute(
            select(Job.id, Job.attempts, Job.lease_expires_at).where(
                Job.status == "running",
                Job.lease_expires_at.is_not(None),
                Job.lease_expires_at < now,
            )
        )
    ).all()
    return [(int(job_id), int(attempts), lease) for job_id, attempts, lease in rows]


async def _recover_expired(
    db: AsyncSession, job_id: int, attempts: int, lease_token: datetime | None, now: datetime
) -> bool:
    if attempts + 1 >= settings.job_max_attempts:
        values = {
            "status": "failed",
            "lease_expires_at": None,
            "attempts": attempts + 1,
            "result": {
                "error": {
                    "code": "WORKER_LEASE_EXPIRED",
                    "message": "lease expired while running; recovered after crash",
                }
            },
        }
    else:
        values = {"status": "pending", "lease_expires_at": None, "attempts": attempts + 1}
    result = await db.execute(
        update(Job)
        .where(
            Job.id == job_id,
            Job.status == "running",
            Job.attempts == attempts,
            Job.lease_expires_at == lease_token,
            Job.lease_expires_at < now,
        )
        .values(**values)
    )
    return result.rowcount == 1


async def sweep_expired() -> int:
    """恢复崩溃残留：租约过期的 running job 重置 pending（计入 attempts 防无限循环）。

    attempts 已达 JOB_MAX_ATTEMPTS 的残留直接判 failed（WORKER_LEASE_EXPIRED）。
    """
    async with SessionLocal() as db:
        now = _utcnow()
        changed = 0
        for job_id, attempts, lease_token in await _expired_rows(db, now):
            if await _recover_expired(db, job_id, attempts, lease_token, now):
                changed += 1
        if changed:
            await db.commit()
        return changed


async def _fail(db: AsyncSession, ctx: JobContext, exc: WorkerError) -> bool:
    retryable = exc.retryable or exc.code in RETRYABLE_CODES
    if retryable and not ctx.is_last_attempt:
        # lease_expires_at 复用为「最早可认领时间」(not_before)；
        # 退避 5s×2^n，随机抖动 0~50%。
        delay_s = BACKOFF_BASE_S * (2**ctx.attempts) * (1.0 + random.random() * 0.5)
        values = {
            "status": "pending",
            "attempts": ctx.attempts + 1,
            "lease_expires_at": _utcnow() + timedelta(seconds=delay_s),
        }
    else:
        values = {
            "status": "failed",
            "attempts": ctx.attempts + 1,
            "lease_expires_at": None,
            "result": {"error": {"code": exc.code, "message": exc.message}},
        }
    async with ctx.fence_lock:
        result = await db.execute(update(Job).where(*lease_fence(ctx)).values(**values))
        await db.commit()
    if result.rowcount != 1:
        _logger.warning(
            "job %s failure write fenced out (attempts=%s, code=%s)",
            ctx.job_id,
            ctx.attempts,
            exc.code,
        )
        return False
    return True


async def _complete(db: AsyncSession, ctx: JobContext, result: dict | None) -> bool:
    async with ctx.fence_lock:
        updated = await db.execute(
            update(Job)
            .where(*lease_fence(ctx))
            .values(status="done", result=result, lease_expires_at=None)
        )
        await db.commit()
    if updated.rowcount != 1:
        _logger.warning("job %s completion fenced out (attempts=%s)", ctx.job_id, ctx.attempts)
        return False
    return True


def _context_from_job(job: Job) -> JobContext:
    return JobContext(
        job_id=int(job.id),
        kind=job.kind,
        user_id=int(job.user_id),
        params=dict(job.params or {}),
        attempts=int(job.attempts or 0),
        lease_token=job.lease_expires_at,
        max_attempts=settings.job_max_attempts,
        prompt_version=job.prompt_version,
    )


async def _run_handler(
    db: AsyncSession, handler, job: Job, ctx: JobContext, lost: asyncio.Event
):
    handler_task = asyncio.create_task(handler(db, job))
    lost_task = asyncio.create_task(lost.wait())
    try:
        await asyncio.wait({handler_task, lost_task}, return_when=asyncio.FIRST_COMPLETED)
        if handler_task.done():
            return handler_task.result()
        handler_task.cancel()
        with contextlib.suppress(BaseException):
            await handler_task
        await db.rollback()
        _logger.warning("job %s lost its lease; handler cancelled", ctx.job_id)
        return _LEASE_LOST
    finally:
        for task in (handler_task, lost_task):
            if not task.done():
                task.cancel()
        for task in (handler_task, lost_task):
            with contextlib.suppress(BaseException):
                await task


async def _renew_loop(ctx: JobContext, lost: asyncio.Event) -> None:
    interval = max(0.05, float(settings.job_lease_seconds) / 3.0)
    while True:
        await asyncio.sleep(interval)
        if not await ctx.renew_lease():
            lost.set()
            return


async def process_once() -> bool:
    async with SessionLocal() as db:
        job = await claim_next(db)
        if job is None:
            return False
        ctx = _context_from_job(job)
        context_token = bind_job_context(ctx)
        lost = asyncio.Event()
        renew_task = asyncio.create_task(_renew_loop(ctx, lost))
        settle_status = "error"
        settle_code = "WORKER_PENDING_SETTLEMENT"
        try:
            handler = _handlers.get(job.kind)
            if handler is None:
                raise WorkerError("unknown_job_kind", f"no handler for {job.kind}")
            result = await _run_handler(db, handler, job, ctx, lost)
        except asyncio.CancelledError:
            settle_status = "cancelled"
            settle_code = "JOB_CANCELLED"
            raise
        except WorkerError as exc:
            settle_code = exc.code
            await db.rollback()
            await _fail(db, ctx, exc)
        except Exception as exc:
            settle_code = "WORKER_INTERNAL"
            await db.rollback()
            _logger.warning("job %s crashed: %s", ctx.job_id, type(exc).__name__)
            await _fail(db, ctx, WorkerError("WORKER_INTERNAL", type(exc).__name__))
        else:
            if result is _LEASE_LOST:
                settle_status = "cancelled"
                settle_code = "WORKER_LEASE_LOST"
                return True
            await _complete(db, ctx, result)
        finally:
            renew_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await renew_task
            try:
                if db.info.get("ai_pending_invocations"):
                    await db.rollback()
                    await billing.finish_pending(
                        db, status=settle_status, error_code=settle_code
                    )
            except Exception:
                _logger.exception("job %s pending settlement cleanup failed", ctx.job_id)
            release_job_context(context_token)
    return True


async def _sweep_loop(stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            await sweep_expired()
            _health["last_sweep"] = time.monotonic()
        except Exception:
            _logger.exception("lease sweep failed")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=SWEEP_INTERVAL_S)


async def worker_loop(interval_s: float = POLL_INTERVAL_S, stop: asyncio.Event | None = None) -> None:
    stop = stop if stop is not None else asyncio.Event()
    sweep_task: asyncio.Task | None = None
    _health["running"] = True
    _health["last_progress"] = time.monotonic()
    try:
        sweep_task = asyncio.create_task(_sweep_loop(stop))
        while not stop.is_set():
            try:
                processed = await process_once()
            except Exception:
                _logger.exception("worker cycle failed")
                processed = False
            _health["last_progress"] = time.monotonic()
            if not processed and not stop.is_set():
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=interval_s)
    finally:
        _health["running"] = False
        if sweep_task is not None:
            sweep_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await sweep_task


from app.workers import math as _math  # noqa: E402,F401
from app.workers import chinese as _chinese  # noqa: E402,F401
from app.workers import english as _english  # noqa: E402,F401
from app.workers import memory as _memory  # noqa: E402,F401
from app.workers import reference as _reference
