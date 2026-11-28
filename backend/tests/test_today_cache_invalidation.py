import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.db.engine import SessionLocal
from app.models import Attempt, ContentItem, ReviewTask
from app.routers import today
from app.schemas.today import TodayBundleOut
from app.services import today_cache
from tests.conftest import auth_headers
from tests.test_today_jobs import make_user

API = "/api/v1"


@pytest.fixture(autouse=True)
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


@pytest.fixture(autouse=True)
def reset_today_cache():
    today_cache.invalidate()
    yield
    today_cache.invalidate()


def seed(*rows):
    async def run():
        async with SessionLocal() as db:
            db.add_all(rows)
            await db.commit()
            return [row.id for row in rows]

    return asyncio.run(run())


def bundle_at(now: datetime) -> TodayBundleOut:
    return TodayBundleOut(tasks=[], streak=0, recent_days=[False] * 7, generated_at=now)


def test_math_mastered_invalidates_cached_bundle(client: TestClient) -> None:
    user = make_user(client, "uid-cache-math-mastered")
    headers = auth_headers(uid="uid-cache-math-mastered", username="uid-cache-math-mastered")
    item_id = seed(
        ContentItem(
            subject="math",
            kind="exercise",
            stem={"text": "1+1"},
            answer={"text": "2"},
            verification_status="ok",
        )
    )[0]
    attempt_id = seed(
        Attempt(
            user_id=user.id,
            content_item_id=item_id,
            raw_answer={"answer": "3"},
            correct=False,
            error_tags=["typo"],
        )
    )[0]
    seed(ReviewTask(user_id=user.id, subject="math", content_item_id=item_id, status="pending"))

    before = client.get(f"{API}/today/tasks", headers=headers)
    assert before.status_code == 200
    math_tasks = [task for task in before.json()["tasks"] if task["subject"] == "math"]
    assert len(math_tasks) == 1
    assert math_tasks[0]["count"] == 1

    mastered = client.post(f"{API}/math/mistakes/{attempt_id}/mastered", headers=headers)
    assert mastered.status_code == 200

    after = client.get(f"{API}/today/tasks", headers=headers)
    assert after.status_code == 200
    assert [task for task in after.json()["tasks"] if task["subject"] == "math"] == []


def test_math_mistake_attempt_invalidates_streak(client: TestClient) -> None:
    user = make_user(client, "uid-cache-math-attempt")
    headers = auth_headers(uid="uid-cache-math-attempt", username="uid-cache-math-attempt")
    attempt_id = seed(
        Attempt(
            user_id=user.id,
            raw_answer={"answer": "x"},
            correct=False,
            error_tags=["typo"],
            created_at=datetime.now(timezone.utc) - timedelta(days=2),
        )
    )[0]

    before = client.get(f"{API}/today/tasks", headers=headers).json()
    assert before["streak"] == 0

    retried = client.post(
        f"{API}/math/mistakes/{attempt_id}/attempt",
        headers=headers,
        json={"answer": "y"},
    )
    assert retried.status_code == 200

    after = client.get(f"{API}/today/tasks", headers=headers).json()
    assert after["streak"] == 1
    assert after["recentDays"][-1] is True


def test_dictation_attempt_invalidates_cached_bundle(client: TestClient) -> None:
    make_user(client, "uid-cache-dictation")
    headers = auth_headers(uid="uid-cache-dictation", username="uid-cache-dictation")
    item_id = seed(
        ContentItem(
            subject="chinese",
            kind="dictation",
            stem={"title": "春天"},
            answer={"text": "春天"},
            verification_status="ok",
        )
    )[0]

    before = client.get(f"{API}/today/tasks", headers=headers).json()
    assert before["streak"] == 0

    attempt = client.post(
        f"{API}/chinese/dictation/attempt",
        headers=headers,
        json={"itemId": item_id, "text": "春天"},
    )
    assert attempt.status_code == 200
    assert attempt.json()["correct"] is True

    after = client.get(f"{API}/today/tasks", headers=headers).json()
    assert after["streak"] == 1
    assert after["activity"]["today"]["attempts"] == 1


def test_invalidation_is_scoped_to_user(client: TestClient) -> None:
    make_user(client, "uid-cache-iso-a")
    user_b = make_user(client, "uid-cache-iso-b")
    seed(ReviewTask(user_id=user_b.id, subject="math", status="pending"))
    headers_a = auth_headers(uid="uid-cache-iso-a", username="uid-cache-iso-a")
    headers_b = auth_headers(uid="uid-cache-iso-b", username="uid-cache-iso-b")

    a_before = client.get(f"{API}/today/tasks", headers=headers_a).json()
    b_before = client.get(f"{API}/today/tasks", headers=headers_b).json()
    assert a_before["tasks"] == []
    assert [task["id"] for task in b_before["tasks"]] == ["review-math"]

    completed = client.post(f"{API}/today/tasks/review-math/complete", headers=headers_b)
    assert completed.status_code == 200

    b_after = client.get(f"{API}/today/tasks", headers=headers_b).json()
    a_after = client.get(f"{API}/today/tasks", headers=headers_a).json()
    assert b_after["tasks"] == []
    assert a_after["tasks"] == []
    assert a_after["generatedAt"] == a_before["generatedAt"]


def test_invalidate_during_build_discards_result(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = make_user(client, "uid-cache-race")
    headers = auth_headers(uid="uid-cache-race", username="uid-cache-race")
    calls = {"count": 0}

    async def racing_build(db, scoped_user, now):
        calls["count"] += 1
        await asyncio.sleep(0)
        today_cache.invalidate(scoped_user.id)
        return bundle_at(now)

    monkeypatch.setattr(today, "_build_bundle", racing_build)

    first = client.get(f"{API}/today/tasks", headers=headers)
    assert first.status_code == 200
    assert calls["count"] == 1
    assert today_cache.get_cached_bundle(user.id, datetime.now(timezone.utc)) is None

    second = client.get(f"{API}/today/tasks", headers=headers)
    assert second.status_code == 200
    assert calls["count"] == 2


def test_store_rejects_stale_generation() -> None:
    now = datetime.now(timezone.utc)
    bundle = bundle_at(now)
    epoch = today_cache.current_epoch()
    today_cache.invalidate(424242)
    assert today_cache.store_bundle(424242, now, bundle, epoch) is False
    assert today_cache.get_cached_bundle(424242, now) is None

    assert today_cache.store_bundle(424242, now, bundle, today_cache.current_epoch()) is True
    assert today_cache.get_cached_bundle(424242, now) is bundle


def test_cache_expires_after_ttl(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = {"now": 1000.0}
    monkeypatch.setattr(today_cache.time, "monotonic", lambda: clock["now"])
    now = datetime(2026, 11, 21, 4, 0, tzinfo=timezone.utc)
    bundle = bundle_at(now)
    assert today_cache.store_bundle(11, now, bundle, today_cache.current_epoch()) is True
    assert today_cache.get_cached_bundle(11, now) is bundle

    clock["now"] += today_cache.CACHE_TTL_SECONDS + 1
    assert today_cache.get_cached_bundle(11, now) is None
    assert 11 not in today_cache._entries

    assert today_cache.store_bundle(12, now, bundle, today_cache.current_epoch()) is True
    clock["now"] += today_cache.CACHE_TTL_SECONDS + 1
    today_cache.store_bundle(13, now, bundle, today_cache.current_epoch())
    assert 12 not in today_cache._entries
    assert 13 in today_cache._entries


def test_cache_expires_at_shanghai_midnight(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = {"now": 0.0}
    monkeypatch.setattr(today_cache.time, "monotonic", lambda: clock["now"])
    late = datetime(2026, 11, 21, 15, 59, tzinfo=timezone.utc)
    bundle = bundle_at(late)
    assert today_cache.store_bundle(21, late, bundle, today_cache.current_epoch()) is True
    assert today_cache.get_cached_bundle(21, late) is bundle

    next_day = late + timedelta(minutes=2)
    clock["now"] += 120
    assert today_cache.get_cached_bundle(21, next_day) is None


def test_cache_is_bounded_and_evicts_oldest(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = {"now": 0.0}
    monkeypatch.setattr(today_cache.time, "monotonic", lambda: clock["now"])
    now = datetime(2026, 11, 21, 4, 0, tzinfo=timezone.utc)
    bundle = bundle_at(now)
    epoch = today_cache.current_epoch()
    total = today_cache.CACHE_MAX_ENTRIES + 5

    for user_id in range(total):
        assert today_cache.store_bundle(user_id, now, bundle, epoch) is True

    assert len(today_cache._entries) == today_cache.CACHE_MAX_ENTRIES
    assert 0 not in today_cache._entries
    assert total - 1 in today_cache._entries
