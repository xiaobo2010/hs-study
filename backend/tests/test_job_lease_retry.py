import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update

import app.workers as workers
from app.ai import billing
from app.ai.gateway import Principal
from app.core.config import settings
from app.db.engine import SessionLocal
from app.models import Job, User
from app.models.ai import AiQuotaReservation, AiUsageLog
from app.workers import WorkerError, claim_next, process_once, sweep_expired
from app.workers.context import current_job_context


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


def test_long_handler_renews_lease(monkeypatch):
    job_id = _seed_job()
    monkeypatch.setattr(settings, "job_lease_seconds", 0.6)
    observed: dict = {}

    async def handler(db, job):
        ctx = current_job_context()
        assert ctx is not None
        observed["first"] = ctx.lease_token
        await asyncio.sleep(1.2)
        observed["last"] = ctx.lease_token
        return {"ok": 1}

    monkeypatch.setitem(workers._handlers, "fake.kind", handler)
    assert run(process_once()) is True

    assert observed["last"] != observed["first"]
    job = _load(job_id)
    assert job.status == "done"
    assert job.result == {"ok": 1}
    assert job.attempts == 0


def test_lost_lease_cancels_handler_without_completion(monkeypatch):
    job_id = _seed_job()
    monkeypatch.setattr(settings, "job_lease_seconds", 0.3)
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def handler(db, job):
        started.set()
        try:
            await asyncio.sleep(30)
        finally:
            cancelled.set()
        return {"late": True}

    monkeypatch.setitem(workers._handlers, "fake.kind", handler)

    async def scenario():
        task = asyncio.create_task(process_once())
        await asyncio.wait_for(started.wait(), timeout=5)
        async with SessionLocal() as db:
            await db.execute(
                update(Job)
                .where(Job.id == job_id)
                .values(status="pending", attempts=1, lease_expires_at=None)
            )
            await db.commit()
        result = await asyncio.wait_for(task, timeout=10)
        async with SessionLocal() as db:
            row = await db.scalar(select(Job).where(Job.id == job_id))
        return result, row, cancelled.is_set()

    result, row, was_cancelled = run(scenario())
    assert result is True
    assert was_cancelled is True
    assert row.status == "pending"
    assert row.attempts == 1
    assert row.result is None


def test_cancelled_worker_cleans_handler_and_context(monkeypatch):
    job_id = _seed_job()
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def handler(db, job):
        started.set()
        try:
            await asyncio.sleep(30)
        finally:
            cancelled.set()

    monkeypatch.setitem(workers._handlers, "fake.kind", handler)

    async def scenario():
        task = asyncio.create_task(process_once())
        await asyncio.wait_for(started.wait(), timeout=5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return cancelled.is_set(), current_job_context()

    was_cancelled, ctx = run(scenario())
    assert was_cancelled is True
    assert ctx is None
    job = _load(job_id)
    assert job.status == "running"
    assert job.result is None


def test_worker_health_tracks_running_progress_and_sweep():
    async def scenario():
        stop = asyncio.Event()
        task = asyncio.create_task(workers.worker_loop(interval_s=0.01, stop=stop))
        for _ in range(200):
            if workers.worker_health()["running"]:
                break
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.1)
        alive = workers.worker_health()
        stop.set()
        await asyncio.wait_for(task, timeout=5)
        return alive, workers.worker_health()

    alive, stopped = run(scenario())
    assert alive["running"] is True
    assert alive["last_progress_monotonic"] is not None
    assert alive["last_sweep_monotonic"] is not None
    assert stopped["running"] is False
    assert stopped["last_progress_monotonic"] is not None
    assert stopped["last_sweep_monotonic"] is not None


def test_handler_failure_settles_pending_invocation(monkeypatch):
    job_id = _seed_job()

    async def handler(db, job):
        principal = Principal(user_id=job.user_id, role="student", plan="free")
        await billing.prepare_fixed(
            db, principal, "req-fail", units=5, model="test-model", endpoint="worker.test"
        )
        assert db.info.get("ai_pending_invocations")
        raise WorkerError("AI_UPSTREAM_ERROR", "boom")

    monkeypatch.setitem(workers._handlers, "fake.kind", handler)
    assert run(process_once()) is True
    failed = _load(job_id)
    assert failed.status == "failed"
    assert failed.result["error"]["code"] == "AI_UPSTREAM_ERROR"

    async def check():
        async with SessionLocal() as db:
            reservation = await db.scalar(
                select(AiQuotaReservation).where(AiQuotaReservation.request_id == "req-fail")
            )
            usage = await db.scalar(
                select(AiUsageLog).where(AiUsageLog.request_id == "req-fail")
            )
            return (
                reservation.status if reservation else None,
                usage.status if usage else None,
            )

    reservation_status, usage_status = run(check())
    assert reservation_status == "settled"
    assert usage_status == "error"


def test_cancelled_worker_settles_pending_invocation(monkeypatch):
    _seed_job()
    started = asyncio.Event()

    async def handler(db, job):
        principal = Principal(user_id=job.user_id, role="student", plan="free")
        await billing.prepare_fixed(
            db, principal, "req-cancel", units=4, model="test-model", endpoint="worker.test"
        )
        started.set()
        await asyncio.sleep(30)

    monkeypatch.setitem(workers._handlers, "fake.kind", handler)

    async def scenario():
        task = asyncio.create_task(process_once())
        await asyncio.wait_for(started.wait(), timeout=5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        async with SessionLocal() as db:
            reservation = await db.scalar(
                select(AiQuotaReservation).where(AiQuotaReservation.request_id == "req-cancel")
            )
            usage = await db.scalar(
                select(AiUsageLog).where(AiUsageLog.request_id == "req-cancel")
            )
            return (
                reservation.status if reservation else None,
                usage.status if usage else None,
            )

    reservation_status, usage_status = run(scenario())
    assert reservation_status == "settled"
    assert usage_status == "cancelled"
