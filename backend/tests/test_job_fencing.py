import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

import app.workers as workers
from app.db.engine import SessionLocal
from app.models import Job, User
from app.workers import WorkerError, claim_next, process_once, sweep_expired
from app.workers.context import current_job_context

_seq = {"n": 0}


def run(coro):
    return asyncio.run(coro)


def _naive(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=None)


def _past(seconds: int = 600) -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=seconds)


def _future(seconds: int = 240) -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=seconds)


def _seed_job(kind: str = "fake.kind", status: str = "pending", attempts: int = 0) -> int:
    _seq["n"] += 1
    uid = f"uid-fence-{_seq['n']}"

    async def scenario() -> int:
        async with SessionLocal() as db:
            user = User(authentik_uid=uid, username=uid, role="student", plan="free")
            db.add(user)
            await db.flush()
            job = Job(user_id=user.id, kind=kind, params={}, status=status, attempts=attempts)
            db.add(job)
            await db.commit()
            return int(job.id)

    return run(scenario())


def _load(job_id: int) -> Job:
    async def scenario() -> Job:
        async with SessionLocal() as db:
            return await db.scalar(select(Job).where(Job.id == job_id))

    return run(scenario())


def _set(job_id: int, **values) -> None:
    async def scenario() -> None:
        async with SessionLocal() as db:
            await db.execute(update(Job).where(Job.id == job_id).values(**values))
            await db.commit()

    run(scenario())


def _mark_expired(job_id: int, attempts: int | None = None) -> None:
    values = {"status": "running", "lease_expires_at": _past()}
    if attempts is not None:
        values["attempts"] = attempts
    _set(job_id, **values)


def _expired_snapshot() -> list[tuple[int, int, datetime | None]]:
    async def scenario():
        async with SessionLocal() as db:
            return await workers._expired_rows(db, workers._utcnow())

    return run(scenario())


def _apply_snapshot(rows) -> int:
    async def scenario() -> int:
        async with SessionLocal() as db:
            changed = 0
            now = workers._utcnow()
            for job_id, attempts, lease in rows:
                if await workers._recover_expired(db, job_id, attempts, lease, now):
                    changed += 1
            await db.commit()
            return changed

    return run(scenario())


def test_sweep_does_not_resurrect_job_completed_after_snapshot():
    job_id = _seed_job()
    _mark_expired(job_id)
    snapshot = _expired_snapshot()
    assert [row[0] for row in snapshot] == [job_id]

    _set(job_id, status="done", lease_expires_at=None, result={"late": 1})

    assert _apply_snapshot(snapshot) == 0
    job = _load(job_id)
    assert job.status == "done"
    assert job.attempts == 0
    assert job.result == {"late": 1}
    assert run(sweep_expired()) == 0


def test_sweep_does_not_reset_job_renewed_after_snapshot():
    job_id = _seed_job()
    _mark_expired(job_id)
    snapshot = _expired_snapshot()
    assert len(snapshot) == 1

    renewed = _future()
    _set(job_id, lease_expires_at=renewed)

    assert _apply_snapshot(snapshot) == 0
    job = _load(job_id)
    assert job.status == "running"
    assert job.attempts == 0
    assert _naive(job.lease_expires_at) == renewed


def test_sweep_counts_only_actual_state_changes():
    ids = [_seed_job() for _ in range(3)]
    for job_id in ids:
        _mark_expired(job_id)
    snapshot = _expired_snapshot()
    assert len(snapshot) == 3

    _set(ids[0], status="done", lease_expires_at=None, result={"late": 1})

    assert _apply_snapshot(snapshot) == 2
    assert _load(ids[0]).status == "done"
    recovered = _load(ids[1])
    assert recovered.status == "pending"
    assert recovered.attempts == 1
    assert recovered.lease_expires_at is None
    assert run(sweep_expired()) == 0


def test_sweep_ignores_running_job_with_live_lease():
    job_id = _seed_job()
    _set(job_id, status="running", lease_expires_at=_future(120))

    assert run(sweep_expired()) == 0
    job = _load(job_id)
    assert job.status == "running"
    assert job.attempts == 0


def test_claim_rejects_second_request_with_same_snapshot():
    job_id = _seed_job()

    async def scenario():
        async with SessionLocal() as db:
            row = (await db.execute(select(Job.id, Job.attempts).where(Job.id == job_id))).one()
            now = workers._utcnow()
            first = await workers._claim(db, int(row.id), int(row.attempts), now)
            second = await workers._claim(db, int(row.id), int(row.attempts), now)
            return first, second

    assert run(scenario()) == (True, False)
    job = _load(job_id)
    assert job.status == "running"
    assert job.attempts == 0


def test_claim_rechecks_not_before_after_select():
    job_id = _seed_job()

    async def scenario() -> bool:
        async with SessionLocal() as db:
            row = (await db.execute(select(Job.id, Job.attempts).where(Job.id == job_id))).one()
            now = workers._utcnow()
            await db.execute(
                update(Job).where(Job.id == job_id).values(lease_expires_at=_future(120))
            )
            await db.commit()
            return await workers._claim(db, int(row.id), int(row.attempts), now)

    assert run(scenario()) is False
    job = _load(job_id)
    assert job.status == "pending"
    assert job.lease_expires_at is not None


def test_claim_rejects_snapshot_with_stale_attempts():
    job_id = _seed_job()

    async def scenario() -> bool:
        async with SessionLocal() as db:
            now = workers._utcnow()
            await db.execute(update(Job).where(Job.id == job_id).values(attempts=2))
            await db.commit()
            return await workers._claim(db, job_id, 0, now)

    assert run(scenario()) is False
    job = _load(job_id)
    assert job.status == "pending"
    assert job.attempts == 2


def test_old_owner_completion_cannot_override_new_owner(monkeypatch):
    job_id = _seed_job()
    observed: dict = {}

    async def handler(db, job):
        await db.execute(
            update(Job)
            .where(Job.id == job.id)
            .values(status="pending", attempts=1, lease_expires_at=None)
        )
        await db.commit()
        new_job = await claim_next(db)
        assert new_job is not None and int(new_job.id) == job_id
        observed["attempts"] = new_job.attempts
        observed["lease"] = new_job.lease_expires_at
        return {"winner": "second"}

    monkeypatch.setitem(workers._handlers, "fake.kind", handler)
    assert run(process_once()) is True

    job = _load(job_id)
    assert job.status == "running"
    assert job.attempts == observed["attempts"] == 1
    assert job.result is None
    assert _naive(job.lease_expires_at) == _naive(observed["lease"])
    assert job.lease_expires_at is not None


def test_old_owner_failure_cannot_override_new_owner(monkeypatch):
    job_id = _seed_job()

    async def handler(db, job):
        await db.execute(
            update(Job)
            .where(Job.id == job.id)
            .values(status="pending", attempts=1, lease_expires_at=None)
        )
        await db.commit()
        new_job = await claim_next(db)
        assert new_job is not None and int(new_job.id) == job_id
        raise WorkerError("AI_UPSTREAM_TIMEOUT", "upstream timeout")

    monkeypatch.setitem(workers._handlers, "fake.kind", handler)
    assert run(process_once()) is True

    job = _load(job_id)
    assert job.status == "running"
    assert job.attempts == 1
    assert job.result is None
    assert job.lease_expires_at is not None


def test_old_owner_cannot_overwrite_terminal_failure(monkeypatch):
    job_id = _seed_job()

    async def handler(db, job):
        await db.execute(
            update(Job)
            .where(Job.id == job.id)
            .values(
                status="failed",
                attempts=1,
                lease_expires_at=None,
                result={"error": {"code": "BOOM", "message": "new owner failed"}},
            )
        )
        await db.commit()
        return {"winner": "old"}

    monkeypatch.setitem(workers._handlers, "fake.kind", handler)
    assert run(process_once()) is True

    job = _load(job_id)
    assert job.status == "failed"
    assert job.attempts == 1
    assert job.result["error"]["code"] == "BOOM"


def test_renew_lease_keeps_completion_fence(monkeypatch):
    job_id = _seed_job()
    observed: dict = {}
    assert current_job_context() is None

    async def handler(db, job):
        ctx = current_job_context()
        assert ctx is not None and ctx.job_id == job_id
        first = ctx.lease_token
        assert await ctx.renew_lease() is True
        assert ctx.lease_token is not None and ctx.lease_token != first
        stored = await db.scalar(select(Job.lease_expires_at).where(Job.id == job_id))
        observed["stored"] = stored
        observed["token"] = ctx.lease_token
        return {"ok": 1}

    monkeypatch.setitem(workers._handlers, "fake.kind", handler)
    assert run(process_once()) is True

    assert _naive(observed["stored"]) == _naive(observed["token"])
    assert _naive(observed["token"]) > _past(0)
    job = _load(job_id)
    assert job.status == "done"
    assert job.result == {"ok": 1}
    assert job.attempts == 0
    assert job.lease_expires_at is None
    assert current_job_context() is None


def test_renew_lease_fails_after_takeover(monkeypatch):
    job_id = _seed_job()
    observed: dict = {}

    async def handler(db, job):
        await db.execute(
            update(Job)
            .where(Job.id == job.id)
            .values(status="pending", attempts=1, lease_expires_at=None)
        )
        await db.commit()
        ctx = current_job_context()
        assert ctx is not None
        observed["renewed"] = await ctx.renew_lease()
        return {"late": True}

    monkeypatch.setitem(workers._handlers, "fake.kind", handler)
    assert run(process_once()) is True

    assert observed["renewed"] is False
    job = _load(job_id)
    assert job.status == "pending"
    assert job.attempts == 1
    assert job.result is None
    assert job.lease_expires_at is None


def test_overlapping_renews_keep_token_and_db_in_sync():
    job_id = _seed_job()

    async def scenario():
        async with SessionLocal() as db:
            job = await claim_next(db)
        ctx = workers._context_from_job(job)
        results = await asyncio.gather(ctx.renew_lease(), ctx.renew_lease())
        async with SessionLocal() as db:
            lease = await db.scalar(select(Job.lease_expires_at).where(Job.id == job_id))
            token = ctx.lease_token
            completed = await workers._complete(db, ctx, {"ok": 1})
        return results, _naive(lease), _naive(token), completed

    results, lease, token, completed = run(scenario())
    assert results == [True, True]
    assert token == lease
    assert completed is True
    job = _load(job_id)
    assert job.status == "done"
    assert job.result == {"ok": 1}
    assert job.lease_expires_at is None


def test_complete_wins_over_inflight_renew():
    job_id = _seed_job()

    async def scenario():
        async with SessionLocal() as db:
            job = await claim_next(db)
        ctx = workers._context_from_job(job)
        renewals = [asyncio.create_task(ctx.renew_lease()) for _ in range(3)]
        await asyncio.sleep(0)
        async with SessionLocal() as db:
            completed = await workers._complete(db, ctx, {"ok": 1})
        results = await asyncio.gather(*renewals)
        return completed, results

    completed, results = run(scenario())
    assert completed is True
    assert all(isinstance(item, bool) for item in results)
    assert any(item is True for item in results)
    job = _load(job_id)
    assert job.status == "done"
    assert job.result == {"ok": 1}
    assert job.lease_expires_at is None
    assert job.attempts == 0


def test_renew_after_terminal_state_is_rejected():
    job_id = _seed_job()

    async def scenario():
        async with SessionLocal() as db:
            job = await claim_next(db)
        ctx = workers._context_from_job(job)
        async with SessionLocal() as db:
            completed = await workers._complete(db, ctx, {"ok": 1})
        return completed, await ctx.renew_lease()

    completed, renewed = run(scenario())
    assert completed is True
    assert renewed is False
    job = _load(job_id)
    assert job.status == "done"
    assert job.lease_expires_at is None


def test_renew_resyncs_token_when_commit_is_cancelled(monkeypatch):
    from app.workers import context as context_module

    job_id = _seed_job()
    real_session_local = context_module.SessionLocal

    class CancellingOnceSession:
        cancelled = False

        def __init__(self):
            self._session = real_session_local()

        async def __aenter__(self):
            await self._session.__aenter__()
            return self

        async def __aexit__(self, *exc_info):
            return await self._session.__aexit__(*exc_info)

        async def execute(self, statement):
            return await self._session.execute(statement)

        async def commit(self):
            await self._session.commit()
            if not CancellingOnceSession.cancelled:
                CancellingOnceSession.cancelled = True
                raise asyncio.CancelledError()

    async def scenario():
        async with SessionLocal() as db:
            job = await claim_next(db)
        ctx = workers._context_from_job(job)
        first = ctx.lease_token
        monkeypatch.setattr(context_module, "SessionLocal", CancellingOnceSession)
        try:
            await ctx.renew_lease()
        except asyncio.CancelledError:
            cancelled = True
        else:
            cancelled = False
        return cancelled, first, ctx.lease_token

    cancelled, first, token = run(scenario())
    assert cancelled is True
    stored = _load(job_id)
    assert stored.status == "running"
    assert _naive(token) == _naive(stored.lease_expires_at)
    assert _naive(token) > _naive(first)
