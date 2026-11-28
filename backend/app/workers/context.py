from __future__ import annotations

import asyncio
import logging
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.db.engine import SessionLocal
from app.models.jobs import Job

_logger = logging.getLogger(__name__)

_current: ContextVar[JobContext | None] = ContextVar("job_context", default=None)


@dataclass
class JobContext:
    job_id: int
    kind: str
    user_id: int
    params: dict
    attempts: int
    lease_token: datetime | None
    max_attempts: int
    prompt_version: str | None = None
    fence_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False, compare=False)

    @property
    def is_last_attempt(self) -> bool:
        return self.attempts + 1 >= self.max_attempts

    async def renew_lease(self) -> bool:
        async with self.fence_lock:
            new_token = datetime.now(timezone.utc) + timedelta(seconds=settings.job_lease_seconds)
            try:
                async with SessionLocal() as db:
                    result = await db.execute(
                        update(Job).where(*lease_fence(self)).values(lease_expires_at=new_token)
                    )
                    await db.commit()
            except asyncio.CancelledError:
                await asyncio.shield(self._resync_token())
                raise
            except SQLAlchemyError:
                _logger.warning(
                    "job %s lease renewal failed in database", self.job_id, exc_info=True
                )
                return False
            if result.rowcount != 1:
                _logger.warning("job %s lease renewal fenced out", self.job_id)
                return False
            self.lease_token = new_token
            return True

    async def _resync_token(self) -> None:
        try:
            async with SessionLocal() as db:
                row = (
                    await db.execute(
                        select(Job.status, Job.attempts, Job.lease_expires_at).where(
                            Job.id == self.job_id
                        )
                    )
                ).first()
        except SQLAlchemyError:
            _logger.warning("job %s lease token resync failed", self.job_id, exc_info=True)
            return
        if row is not None and row.status == "running" and int(row.attempts) == self.attempts:
            self.lease_token = row.lease_expires_at


def lease_fence(ctx: JobContext) -> tuple:
    return (
        Job.id == ctx.job_id,
        Job.status == "running",
        Job.attempts == ctx.attempts,
        Job.lease_expires_at == ctx.lease_token,
    )


def bind_job_context(ctx: JobContext) -> Token:
    return _current.set(ctx)


def release_job_context(token: Token) -> None:
    _current.reset(token)


def current_job_context() -> JobContext | None:
    return _current.get()
