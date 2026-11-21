import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update

import app.workers as workers
from app.db.engine import SessionLocal
from app.models import Job, User
from app.workers import WorkerError, claim_next, process_once, sweep_expired


def run(coro):
    return asyncio.run(coro)


def _seed_job(kind: str = "fake.kind", status: str = "pending", attempts: int = 0) -> int:
    async def scenario() -> int:
        async with SessionLocal() as db:
            user = User(authentik_uid="uid-p17", username="p17", role="student", plan="free")
            db.add(user)
            await db.flush()
            job = Job(
                user_id=user.id,
                kind=kind,
                params={},
                status=status,
                attempts=attempts,
            )
            db.add(job)
            await db.commit()
            return int(job.id)

    return run(scenario())


def _load(job_id: int) -> Job:
    async def scenario() -> Job:
        async with SessionLocal() as db:
            return await db.scalar(select(Job).where(Job.id == job_id))

    return run(scenario())


def _force_claimable(job_id: int) -> None:
    """把 not_before/租约拨回过去，模拟退避时间已过。"""

    async def scenario() -> None:
        async with SessionLocal() as db:
            past = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
            await db.execute(
                update(Job).where(Job.id == job_id).values(lease_expires_at=past)
            )
            await db.commit()

    run(scenario())


def test_claim_writes_lease():
    job_id = _seed_job()
    async def scenario():
        async with SessionLocal() as db:
            return await claim_next(db)

    job = run(scenario())
    assert job is not None and job.status == "running"
    naive_now = datetime.now(timezone.utc).replace(tzinfo=None)
    assert job.lease_expires_at is not None
    assert naive_now < job.lease_expires_at <= naive_now + timedelta(seconds=301)


def test_sweep_resets_expired_running_to_pending():
    job_id = _seed_job()
    past = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=600)

    async def crash_stub() -> None:
        async with SessionLocal() as db:
            await db.execute(
                update(Job)
                .where(Job.id == job_id)
                .values(status="running", lease_expires_at=past)
            )
            await db.commit()

    run(crash_stub())
    assert run(sweep_expired()) == 1
    job = _load(job_id)
    assert job.status == "pending"
    assert job.lease_expires_at is None
    assert job.attempts == 1


def test_sweep_fails_expired_running_after_attempts_exhausted():
    job_id = _seed_job(attempts=2)
    past = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=600)

    async def crash_stub() -> None:
        async with SessionLocal() as db:
            await db.execute(
                update(Job)
                .where(Job.id == job_id)
                .values(status="running", lease_expires_at=past)
            )
            await db.commit()

    run(crash_stub())
    assert run(sweep_expired()) == 1
    job = _load(job_id)
    assert job.status == "failed"
    assert job.result["error"]["code"] == "WORKER_LEASE_EXPIRED"
    assert job.attempts == 3


def test_retryable_error_goes_pending_then_failed_when_exhausted(monkeypatch):
    job_id = _seed_job()

    async def failing(db, job):
        raise WorkerError("AI_UPSTREAM_TIMEOUT", "upstream timeout")

    monkeypatch.setitem(workers._handlers, "fake.kind", failing)

    assert run(process_once()) is True
    job = _load(job_id)
    assert job.status == "pending"
    assert job.attempts == 1
    assert job.result is None

    _force_claimable(job_id)
    assert run(process_once()) is True
    job = _load(job_id)
    assert job.status == "pending"
    assert job.attempts == 2

    _force_claimable(job_id)
    assert run(process_once()) is True
    job = _load(job_id)
    assert job.status == "failed"
    assert job.attempts == 3
    assert job.result["error"]["code"] == "AI_UPSTREAM_TIMEOUT"


def test_backoff_not_before_blocks_claim(monkeypatch):
    job_id = _seed_job()

    async def failing(db, job):
        raise WorkerError("AI_UPSTREAM_TIMEOUT", "upstream timeout")

    monkeypatch.setitem(workers._handlers, "fake.kind", failing)
    assert run(process_once()) is True

    async def try_claim():
        async with SessionLocal() as db:
            return await claim_next(db)

    assert run(try_claim()) is None

    _force_claimable(job_id)
    assert run(try_claim()) is not None


def test_explicit_retryable_flag_is_honored(monkeypatch):
    job_id = _seed_job()

    async def failing(db, job):
        raise WorkerError("custom_transient", "boom", retryable=True)

    monkeypatch.setitem(workers._handlers, "fake.kind", failing)
    assert run(process_once()) is True
    job = _load(job_id)
    assert job.status == "pending"
    assert job.attempts == 1


def test_non_retryable_error_fails_immediately(monkeypatch):
    job_id = _seed_job()

    async def failing(db, job):
        raise WorkerError("AI_NO_PROVIDER", "ai upstream not configured")

    monkeypatch.setitem(workers._handlers, "fake.kind", failing)
    assert run(process_once()) is True
    job = _load(job_id)
    assert job.status == "failed"
    assert job.attempts == 1
    assert job.result["error"]["code"] == "AI_NO_PROVIDER"


def test_unknown_job_kind_fails_immediately():
    job_id = _seed_job(kind="no.such.kind")
    assert run(process_once()) is True
    job = _load(job_id)
    assert job.status == "failed"
    assert job.attempts == 1
    assert job.result["error"]["code"] == "unknown_job_kind"
