import asyncio

from sqlalchemy import select

from app.core.deps import CurrentUser
from app.db.engine import SessionLocal
from app.models import Job, User
from app.routers.jobs import create_job
from app.workers import claim_next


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


def _seed_users() -> dict[str, int]:
    async def run() -> dict[str, int]:
        async with SessionLocal() as db:
            users = {}
            for plan, role in (
                ("free", "student"),
                ("premium", "student"),
                ("ultra", "student"),
                ("owner", "owner"),
            ):
                user = User(
                    authentik_uid=f"uid-{plan}", username=f"user-{plan}", role=role, plan=plan
                )
                db.add(user)
                users[plan] = user
            await db.commit()
            return {plan: int(user.id) for plan, user in users.items()}

    return asyncio.run(run())


def _enqueue(plan: str, kind: str) -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            user = await db.scalar(select(User).where(User.authentik_uid == f"uid-{plan}"))
            assert user is not None
            job = await create_job(db, _principal(user), kind)
            return int(job.id)

    return asyncio.run(run())


def _claim_all(expected: int) -> list[str]:
    async def run() -> list[str]:
        kinds: list[str] = []
        async with SessionLocal() as db:
            for _ in range(expected):
                job = await claim_next(db)
                if job is None:
                    break
                kinds.append(job.kind)
        return kinds

    return asyncio.run(run())


def test_claim_order_by_plan_then_fifo():
    _seed_users()
    _enqueue("free", "free-1")
    _enqueue("premium", "premium-1")
    _enqueue("ultra", "ultra-1")
    _enqueue("owner", "owner-1")
    _enqueue("free", "free-2")

    assert _claim_all(5) == ["owner-1", "ultra-1", "premium-1", "free-1", "free-2"]


def test_create_job_snapshots_plan_at_enqueue():
    _seed_users()
    job_id = _enqueue("premium", "premium-snap")

    async def run() -> tuple[int, int]:
        async with SessionLocal() as db:
            user = await db.scalar(select(User).where(User.authentik_uid == "uid-premium"))
            assert user is not None
            user.plan = "free"
            await db.commit()
            row = await db.scalar(select(User).where(User.authentik_uid == "uid-premium"))
            job = await db.scalar(select(Job).where(Job.id == job_id))
            assert row is not None and job is not None
            return int(row.plan == "free"), int(job.priority)

    downgraded, priority = asyncio.run(run())
    assert downgraded == 1
    assert priority == 1


def test_known_plan_ranks():
    _seed_users()
    _enqueue("free", "free-a")
    _enqueue("premium", "premium-a")
    _enqueue("ultra", "ultra-a")
    _enqueue("owner", "owner-a")

    async def run() -> dict[str, int]:
        async with SessionLocal() as db:
            jobs = (await db.scalars(select(Job))).all()
            return {job.kind: int(job.priority) for job in jobs}

    assert asyncio.run(run()) == {
        "free-a": 0,
        "premium-a": 1,
        "ultra-a": 2,
        "owner-a": 3,
    }
