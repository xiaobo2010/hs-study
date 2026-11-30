import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.ai.quota import PLAN_RANK
from app.core.deps import CurrentUser
from app.db.engine import SessionLocal
from app.models import Job, MemoryItem, User
from app.routers.jobs import _enqueue_job, create_job
from app.services import job_admission


def run(coro):
    return asyncio.run(coro)


def _principal(user: User) -> CurrentUser:
    return CurrentUser(
        id=user.id,
        authentik_uid=user.authentik_uid,
        username=user.username,
        email=None,
        name=None,
        role=user.role,
        plan=user.plan,
    )


def _seed_user(uid: str, plan: str = "free") -> int:
    async def scenario() -> int:
        async with SessionLocal() as db:
            user = User(authentik_uid=uid, username=uid, role="student", plan=plan)
            db.add(user)
            await db.commit()
            return int(user.id)

    return run(scenario())


def _create(user_id: int, kind: str = "admission.kind") -> Job:
    async def scenario() -> Job:
        async with SessionLocal() as db:
            user = await db.get(User, user_id)
            return await create_job(db, _principal(user), kind)

    return run(scenario())


def _count_jobs(user_id: int) -> int:
    async def scenario() -> int:
        async with SessionLocal() as db:
            return len(
                (await db.scalars(select(Job).where(Job.user_id == user_id))).all()
            )

    return run(scenario())


def _limits(monkeypatch, active: int, rate: int) -> None:
    monkeypatch.setattr(
        job_admission,
        "settings",
        SimpleNamespace(job_max_active_per_user=active, job_submit_rate_per_minute=rate),
    )


def test_active_cap_rejects_without_new_job(monkeypatch):
    _limits(monkeypatch, 3, 1000)
    user_id = _seed_user("uid-admission-cap")
    for index in range(3):
        _create(user_id, f"cap-{index}")

    with pytest.raises(HTTPException) as info:
        _create(user_id, "cap-over")
    assert info.value.status_code == 429
    assert info.value.detail == "job_queue_full"
    assert _count_jobs(user_id) == 3


def test_submit_rate_is_bounded(monkeypatch):
    _limits(monkeypatch, 50, 2)
    user_id = _seed_user("uid-admission-rate")
    _create(user_id, "rate-1")
    _create(user_id, "rate-2")

    with pytest.raises(HTTPException) as info:
        _create(user_id, "rate-3")
    assert info.value.status_code == 429
    assert info.value.detail == "job_submit_rate_limited"
    assert _count_jobs(user_id) == 2


def test_finished_jobs_free_active_capacity(monkeypatch):
    _limits(monkeypatch, 1, 1000)
    user_id = _seed_user("uid-admission-free")
    first = _create(user_id, "free-1")

    async def finish() -> None:
        async with SessionLocal() as db:
            job = await db.get(Job, first.id)
            job.status = "done"
            await db.commit()

    run(finish())
    second = _create(user_id, "free-2")
    assert second.id != first.id
    assert _count_jobs(user_id) == 2


def test_admission_preserves_plan_priority(monkeypatch):
    _limits(monkeypatch, 20, 1000)
    user_id = _seed_user("uid-admission-priority", plan="premium")
    job = _create(user_id, "priority")
    assert job.priority == PLAN_RANK["premium"]
    assert job.user_id == user_id


def test_concurrent_admission_respects_cap(monkeypatch):
    _limits(monkeypatch, 1, 1000)
    user_id = _seed_user("uid-admission-race")

    async def scenario():
        async def submit(kind: str):
            async with SessionLocal() as db:
                user = await db.get(User, user_id)
                try:
                    return await create_job(db, _principal(user), kind)
                except HTTPException as exc:
                    return exc

        return await asyncio.gather(submit("race-a"), submit("race-b"))

    results = run(scenario())
    accepted = [item for item in results if isinstance(item, Job)]
    rejected = [item for item in results if isinstance(item, HTTPException)]
    assert len(accepted) == 1
    assert len(rejected) == 1
    assert rejected[0].status_code == 429
    assert rejected[0].detail == "job_queue_full"
    assert _count_jobs(user_id) == 1


def test_enqueue_and_create_share_active_cap(monkeypatch):
    _limits(monkeypatch, 1, 1000)
    user_id = _seed_user("uid-admission-shared")

    async def enqueue_internal():
        async with SessionLocal() as db:
            user = await db.get(User, user_id)
            job = await _enqueue_job(db, _principal(user), "shared-internal")
            await db.commit()
            return job

    run(enqueue_internal())
    with pytest.raises(HTTPException) as info:
        _create(user_id, "shared-public")
    assert info.value.status_code == 429
    assert info.value.detail == "job_queue_full"
    assert _count_jobs(user_id) == 1


def test_enqueue_keeps_flushed_business_write(monkeypatch):
    _limits(monkeypatch, 20, 1000)
    user_id = _seed_user("uid-admission-flush")

    async def scenario():
        async with SessionLocal() as db:
            user = await db.get(User, user_id)
            item = MemoryItem(
                user_id=user_id,
                kind="personal",
                title="flush",
                content="body",
                status="pending",
                content_hash="hash",
                latest_revision=1,
            )
            db.add(item)
            await db.flush()
            job = await _enqueue_job(db, _principal(user), "memory.index", {"memoryId": item.id})
            await db.commit()
            return int(item.id), int(job.id)

    item_id, job_id = run(scenario())

    async def load():
        async with SessionLocal() as db:
            return await db.get(MemoryItem, item_id), await db.get(Job, job_id)

    item, job = run(load())
    assert item is not None
    assert job is not None
    assert job.status == "pending"
