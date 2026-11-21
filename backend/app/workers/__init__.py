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

_logger = logging.getLogger(__name__)
POLL_INTERVAL_S = 0.25
SWEEP_INTERVAL_S = 5.0
BACKOFF_BASE_S = 5.0

# 默认可重试错误码：仅上游瞬时故障（AI/MEM 同族，与 app/ai/providers.py、
# app/ai/memory_providers.py 各自的 RETRYABLE_CODES 对齐）。
# 刻意不含 AI_UPSTREAM_UNAVAILABLE：既有行为契约（测试断言）是该码一次即
# failed，且重试会产生多条零计费 usage log；如部署环境需要放开，在此集合
# 中补码即可。业务 handler 无需感知该集合——分类统一在框架层完成。
RETRYABLE_CODES = frozenset(
    {
        "AI_UPSTREAM_TIMEOUT",
        "AI_UPSTREAM_RATE_LIMITED",
        "MEM_UPSTREAM_TIMEOUT",
        "MEM_UPSTREAM_UNAVAILABLE",
        "MEM_UPSTREAM_RATE_LIMITED",
    }
)

_handlers: dict[str, object] = {}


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
    job_id = await db.scalar(
        select(Job.id)
        .where(
            Job.status == "pending",
            (Job.lease_expires_at.is_(None)) | (Job.lease_expires_at <= now),
        )
        .order_by(Job.priority.desc(), Job.id)
        .limit(1)
    )
    if job_id is None:
        return None
    lease_until = now + timedelta(seconds=settings.job_lease_seconds)
    result = await db.execute(
        update(Job)
        .where(Job.id == job_id, Job.status == "pending")
        .values(status="running", lease_expires_at=lease_until)
    )
    await db.commit()
    if result.rowcount == 0:
        return None
    return await db.scalar(select(Job).where(Job.id == job_id))


async def sweep_expired() -> int:
    """恢复崩溃残留：租约过期的 running job 重置 pending（计入 attempts 防无限循环）。

    attempts 已达 JOB_MAX_ATTEMPTS 的残留直接判 failed（WORKER_LEASE_EXPIRED）。
    """
    async with SessionLocal() as db:
        now = _utcnow()
        rows = (
            await db.execute(
                select(Job.id, Job.attempts).where(
                    Job.status == "running", Job.lease_expires_at < now
                )
            )
        ).all()
        for job_id, attempts in rows:
            if attempts + 1 >= settings.job_max_attempts:
                await db.execute(
                    update(Job)
                    .where(Job.id == job_id)
                    .values(
                        status="failed",
                        lease_expires_at=None,
                        attempts=attempts + 1,
                        result={
                            "error": {
                                "code": "WORKER_LEASE_EXPIRED",
                                "message": "lease expired while running; recovered after crash",
                            }
                        },
                    )
                )
            else:
                await db.execute(
                    update(Job)
                    .where(Job.id == job_id)
                    .values(status="pending", lease_expires_at=None, attempts=attempts + 1)
                )
        if rows:
            await db.commit()
        return len(rows)


async def _fail(db: AsyncSession, job_id: int, exc: WorkerError) -> None:
    attempts = (await db.scalar(select(Job.attempts).where(Job.id == job_id))) or 0
    retryable = exc.retryable or exc.code in RETRYABLE_CODES
    if retryable and attempts + 1 < settings.job_max_attempts:
        # lease_expires_at 复用为「最早可认领时间」(not_before)；
        # 退避 5s×2^n，随机抖动 0~50%。
        delay_s = BACKOFF_BASE_S * (2**attempts) * (1.0 + random.random() * 0.5)
        await db.execute(
            update(Job)
            .where(Job.id == job_id)
            .values(
                status="pending",
                attempts=attempts + 1,
                lease_expires_at=_utcnow() + timedelta(seconds=delay_s),
            )
        )
    else:
        await db.execute(
            update(Job)
            .where(Job.id == job_id)
            .values(
                status="failed",
                attempts=attempts + 1,
                lease_expires_at=None,
                result={"error": {"code": exc.code, "message": exc.message}},
            )
        )
    await db.commit()


async def process_once() -> bool:
    async with SessionLocal() as db:
        job = await claim_next(db)
        if job is None:
            return False
        job_id = job.id
        try:
            handler = _handlers.get(job.kind)
            if handler is None:
                raise WorkerError("unknown_job_kind", f"no handler for {job.kind}")
            result = await handler(db, job)
        except WorkerError as exc:
            await db.rollback()
            await _fail(db, job_id, exc)
        except Exception as exc:
            await db.rollback()
            _logger.warning("job %s crashed: %s", job_id, type(exc).__name__)
            await _fail(db, job_id, WorkerError("WORKER_INTERNAL", type(exc).__name__))
        else:
            await db.execute(
                update(Job)
                .where(Job.id == job_id)
                .values(status="done", result=result, lease_expires_at=None)
            )
            await db.commit()
    return True


async def worker_loop(interval_s: float = POLL_INTERVAL_S, stop: asyncio.Event | None = None) -> None:
    stop = stop if stop is not None else asyncio.Event()
    try:
        await sweep_expired()
    except Exception:
        _logger.exception("startup lease sweep failed")
    last_sweep = time.monotonic()
    while not stop.is_set():
        try:
            processed = await process_once()
        except Exception:
            _logger.exception("worker cycle failed")
            processed = False
        if not processed:
            # 空闲时按 SWEEP_INTERVAL_S 节流扫描过期租约；忙时单进程内
            # running job 必为本循环正在处理的任务，无需扫描。
            if time.monotonic() - last_sweep >= SWEEP_INTERVAL_S:
                last_sweep = time.monotonic()
                try:
                    await sweep_expired()
                except Exception:
                    _logger.exception("lease sweep failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=interval_s)


from app.workers import math as _math  # noqa: E402,F401
from app.workers import chinese as _chinese  # noqa: E402,F401
from app.workers import english as _english  # noqa: E402,F401
from app.workers import memory as _memory  # noqa: E402,F401
