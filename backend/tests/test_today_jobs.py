import asyncio
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.core.deps import CurrentUser
from app.db.engine import SessionLocal
from app.models import Attempt, ReviewTask
from app.routers.jobs import create_job
from app.routers.today import clear_today_cache
from tests.conftest import auth_headers

TZ = ZoneInfo("Asia/Shanghai")
API = "/api/v1"


@pytest.fixture(autouse=True)
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


@pytest.fixture(autouse=True)
def reset_today_cache():
    clear_today_cache()
    yield
    clear_today_cache()


def make_user(client: TestClient, uid: str) -> CurrentUser:
    response = client.get(f"{API}/auth/session", headers=auth_headers(uid=uid, username=uid))
    assert response.status_code == 200
    data = response.json()["user"]
    return CurrentUser(
        id=data["id"],
        authentik_uid=data["authentikUid"],
        username=data["username"],
        email=data["email"],
        name=data["name"],
        role=data["role"],
        groups=["study-users"],
    )


def seed_jobs(user: CurrentUser, statuses: list[str]) -> list[int]:
    async def run() -> list[int]:
        ids: list[int] = []
        async with SessionLocal() as db:
            for job_status in statuses:
                job = await create_job(db, user, "math.diagnose", {"target": job_status})
                job.status = job_status
                ids.append(job.id)
            await db.commit()
        return ids

    return asyncio.run(run())


def seed_attempts(user: CurrentUser, offsets: list[int]) -> None:
    async def run() -> None:
        today = datetime.now(TZ).date()
        async with SessionLocal() as db:
            for offset in offsets:
                moment = datetime.combine(today - timedelta(days=offset), time(12, 0), tzinfo=TZ)
                db.add(
                    Attempt(
                        user_id=user.id,
                        raw_answer={"text": f"d{offset}"},
                        correct=True,
                        created_at=moment.astimezone(timezone.utc),
                    )
                )
            await db.commit()

    asyncio.run(run())


def seed_review_tasks(user: CurrentUser, subjects: list[str]) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            for subject in subjects:
                db.add(ReviewTask(user_id=user.id, subject=subject, status="pending"))
            await db.commit()

    asyncio.run(run())


def test_jobs_list_status_filter_scope_and_cursor(client: TestClient) -> None:
    user_a = make_user(client, "uid-jobs-a")
    user_b = make_user(client, "uid-jobs-b")
    ids_a = seed_jobs(user_a, ["pending", "running", "done"])
    ids_b = seed_jobs(user_b, ["pending"])
    headers_a = auth_headers(uid="uid-jobs-a", username="uid-jobs-a")
    headers_b = auth_headers(uid="uid-jobs-b", username="uid-jobs-b")

    pending = client.get(f"{API}/jobs", params={"status": "pending"}, headers=headers_a)
    assert pending.status_code == 200
    assert [item["id"] for item in pending.json()] == [ids_a[0]]
    assert pending.json()[0]["status"] == "pending"

    failed = client.get(f"{API}/jobs", params={"status": "failed"}, headers=headers_a)
    assert failed.status_code == 200
    assert failed.json() == []

    everything = client.get(f"{API}/jobs", headers=headers_a)
    assert everything.status_code == 200
    assert [item["id"] for item in everything.json()] == sorted(ids_a)
    assert set(item["status"] for item in everything.json()) == {"pending", "running", "done"}

    other = client.get(f"{API}/jobs", headers=headers_b)
    assert other.status_code == 200
    assert [item["id"] for item in other.json()] == ids_b

    first = client.get(f"{API}/jobs", params={"limit": 1}, headers=headers_a)
    assert [item["id"] for item in first.json()] == sorted(ids_a)[:1]

    rest = client.get(
        f"{API}/jobs", params={"limit": 2, "cursor": sorted(ids_a)[0]}, headers=headers_a
    )
    assert [item["id"] for item in rest.json()] == sorted(ids_a)[1:]


def test_today_bundle_shape_and_empty_streak(client: TestClient) -> None:
    make_user(client, "uid-today-empty")
    headers = auth_headers(uid="uid-today-empty", username="uid-today-empty")

    response = client.get(f"{API}/today/tasks", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"tasks", "streak", "recentDays", "generatedAt", "activity"}
    assert body["recentDays"] == [False] * 7
    assert body["tasks"] == []
    assert body["streak"] == 0
    assert isinstance(body["generatedAt"], str)
    assert body["generatedAt"]


def test_today_streak_counts_consecutive_days(client: TestClient) -> None:
    user = make_user(client, "uid-today-streak")
    seed_attempts(user, [0, 1, 2])
    headers = auth_headers(uid="uid-today-streak", username="uid-today-streak")

    response = client.get(f"{API}/today/tasks", headers=headers)
    assert response.status_code == 200
    assert response.json()["streak"] == 3


def test_today_cache_expires_at_shanghai_midnight(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    class Clock(datetime):
        instant = datetime(2026, 11, 21, 15, 59, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz):
            return cls.instant.astimezone(tz)

    monkeypatch.setattr("app.routers.today.datetime", Clock)
    headers = auth_headers(uid="uid-today-midnight", username="uid-today-midnight")
    before = client.get(f"{API}/today/tasks", headers=headers).json()
    Clock.instant += timedelta(minutes=1)
    after = client.get(f"{API}/today/tasks", headers=headers).json()
    assert datetime.fromisoformat(before["generatedAt"]).astimezone(TZ).day == 21
    assert datetime.fromisoformat(after["generatedAt"]).astimezone(TZ).day == 22


def test_today_streak_truncates_on_gap(client: TestClient) -> None:
    gapped = make_user(client, "uid-today-gap")
    seed_attempts(gapped, [0, 2])
    yesterday_only = make_user(client, "uid-today-yesterday")
    seed_attempts(yesterday_only, [1, 2])
    stale = make_user(client, "uid-today-stale")
    seed_attempts(stale, [2, 3])

    gap_body = client.get(
        f"{API}/today/tasks", headers=auth_headers(uid="uid-today-gap", username="uid-today-gap")
    ).json()
    assert gap_body["streak"] == 1

    yesterday_body = client.get(
        f"{API}/today/tasks",
        headers=auth_headers(uid="uid-today-yesterday", username="uid-today-yesterday"),
    ).json()
    assert yesterday_body["streak"] == 2

    stale_body = client.get(
        f"{API}/today/tasks", headers=auth_headers(uid="uid-today-stale", username="uid-today-stale")
    ).json()
    assert stale_body["streak"] == 0


def test_today_complete_updates_and_invalidates_cache(client: TestClient) -> None:
    user = make_user(client, "uid-today-complete")
    seed_review_tasks(user, ["math"])
    headers = auth_headers(uid="uid-today-complete", username="uid-today-complete")

    before = client.get(f"{API}/today/tasks", headers=headers)
    assert before.status_code == 200
    tasks = before.json()["tasks"]
    assert len(tasks) == 1
    assert tasks[0]["id"] == "review-math"
    assert tasks[0]["count"] == 1

    done = client.post(f"{API}/today/tasks/review-math/complete", headers=headers)
    assert done.status_code == 200
    body = done.json()
    assert body["id"] == "review-math"
    assert body["done"] is True
    assert body["completed"] >= 1

    after = client.get(f"{API}/today/tasks", headers=headers)
    assert after.status_code == 200
    assert after.json()["tasks"] == []
