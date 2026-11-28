import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func

from app.db.engine import SessionLocal
from app.models import Attempt, ContentItem, Job, ReviewTask, VocabState, Word, WritingVersion, WritingWork
from app.routers import today
from app.schemas.today import ActivityCountsOut, TodayActivityOut, TodayBundleOut
from app.services import today_cache
from tests.conftest import auth_headers
from tests.test_today_jobs import make_user

API = "/api/v1"
ZERO = {"attempts": 0, "words": 0, "writingVersions": 0}


@pytest.fixture(autouse=True)
def isolated_cache(monkeypatch):
    async def idle(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", idle)
    today.clear_today_cache()
    yield
    today.clear_today_cache()


def seed(*rows):
    async def run():
        async with SessionLocal() as db:
            db.add_all(rows)
            await db.commit()
            return [row.id for row in rows]

    return asyncio.run(run())


def test_activity_shanghai_boundaries_scope_and_persisted_records(client: TestClient, monkeypatch):
    class Clock(datetime):
        instant = datetime(2026, 11, 21, 15, 59, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz=None):
            return cls.instant.astimezone(tz)

    monkeypatch.setattr(today, "datetime", Clock)
    owner = make_user(client, "activity-owner")
    other = make_user(client, "activity-other")
    headers = auth_headers(uid="activity-owner", username="activity-owner")
    other_headers = auth_headers(uid="activity-other", username="activity-other", groups="admins")
    boundary = datetime(2026, 11, 20, 16, tzinfo=timezone.utc)
    previous = boundary - timedelta(microseconds=1)
    following = boundary + timedelta(days=1)
    word_ids = seed(*(Word(headword=f"activity-{i}") for i in range(5)))
    work_id, empty_work_id = seed(
        WritingWork(user_id=owner.id, subject="chinese", work_type="essay", title="正文"),
        WritingWork(user_id=owner.id, subject="english", work_type="essay", title="只有作品"),
    )
    other_work = seed(
        WritingWork(user_id=other.id, subject="english", work_type="essay", title="他人")
    )[0]
    seed(
        Attempt(user_id=owner.id, raw_answer={"text": "old"}, correct=False, created_at=previous),
        Attempt(user_id=owner.id, raw_answer={"text": "a"}, correct=True, created_at=boundary),
        Attempt(user_id=owner.id, raw_answer={"text": "a"}, correct=True, created_at=boundary),
        Attempt(user_id=owner.id, raw_answer={"text": "next"}, created_at=func.datetime(following.isoformat())),
        Attempt(user_id=other.id, raw_answer={"text": "other"}, created_at=boundary),
        VocabState(user_id=owner.id, word_id=word_ids[0], fsrs_state={"last_attempt_at": previous.isoformat()}),
        VocabState(user_id=owner.id, word_id=word_ids[1], fsrs_state={"last_attempt_at": boundary.replace(tzinfo=None).isoformat()}),
        VocabState(user_id=owner.id, word_id=word_ids[2], fsrs_state={}),
        VocabState(user_id=owner.id, word_id=word_ids[3], fsrs_state={"last_attempt_at": "bad"}),
        VocabState(user_id=owner.id, word_id=word_ids[4], fsrs_state={"last_attempt_at": 123}),
        VocabState(user_id=other.id, word_id=word_ids[0], fsrs_state={"last_attempt_at": boundary.isoformat()}),
        WritingVersion(work_id=work_id, version_no=1, text="旧正文", created_at=previous),
        WritingVersion(work_id=work_id, version_no=2, text="新正文", created_at=boundary),
        WritingVersion(work_id=work_id, version_no=3, text="次日正文", created_at=following),
        WritingVersion(work_id=empty_work_id, text=None, framework={"title": "提纲"}, created_at=boundary),
        WritingVersion(work_id=empty_work_id, text=" \n\t\r", created_at=boundary),
        WritingVersion(work_id=other_work, text="Other", created_at=boundary),
        ReviewTask(user_id=owner.id, subject="math", status="done"),
        Job(user_id=owner.id, kind="chinese.composition_submit", params={}, status="pending"),
    )
    first = client.get(f"{API}/today/tasks", headers=headers).json()
    assert first["activity"] == {
        "today": {"attempts": 2, "words": 1, "writingVersions": 1},
        "total": {"attempts": 4, "words": 2, "writingVersions": 3},
    }
    assert client.get(f"{API}/today/tasks", headers=other_headers).json()["activity"] == {
        "today": {"attempts": 1, "words": 1, "writingVersions": 1},
        "total": {"attempts": 1, "words": 1, "writingVersions": 1},
    }
    Clock.instant = following
    next_day = client.get(f"{API}/today/tasks", headers=headers).json()
    assert next_day["activity"] == {
        "today": {"attempts": 1, "words": 0, "writingVersions": 1},
        "total": first["activity"]["total"],
    }
    assert next_day["generatedAt"] != first["generatedAt"]


def test_activity_fresh_on_task_cache_hit_and_real_submissions(client: TestClient):
    user = make_user(client, "activity-fresh")
    headers = auth_headers(uid="activity-fresh", username="activity-fresh")
    word_id = seed(Word(headword="fresh"))[0]
    item_id = seed(ContentItem(subject="chinese", kind="dictation", answer={"text": "春天"}))[0]
    first = client.get(f"{API}/today/tasks", headers=headers).json()
    assert first["activity"] == {"today": ZERO, "total": ZERO}
    work_id = seed(WritingWork(user_id=user.id, subject="english", work_type="essay", title="Fresh"))[0]
    seed(WritingVersion(work_id=work_id, text="Saved text"))
    hit = client.get(f"{API}/today/tasks", headers=headers).json()
    assert hit["generatedAt"] == first["generatedAt"]
    assert hit["activity"] == {
        "today": {"attempts": 0, "words": 0, "writingVersions": 1},
        "total": {"attempts": 0, "words": 0, "writingVersions": 1},
    }
    for _ in range(2):
        response = client.post(f"{API}/chinese/dictation/attempt", headers=headers,
                               json={"itemId": item_id, "text": "春天"})
        assert response.status_code == 200
    fresh = client.get(f"{API}/today/tasks", headers=headers).json()
    assert fresh["activity"] == {
        "today": {"attempts": 2, "words": 0, "writingVersions": 1},
        "total": {"attempts": 2, "words": 0, "writingVersions": 1},
    }
    seed(VocabState(user_id=user.id, word_id=word_id, fsrs_state={
        "last_attempt_at": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    }))
    prior = client.get(f"{API}/today/tasks", headers=headers).json()["activity"]
    assert prior["today"]["words"] == 0
    assert prior["total"]["words"] == 1
    for _ in range(3):
        response = client.post(f"{API}/english/words/attempt", headers=headers,
                               json={"wordId": word_id, "correct": True, "stage": "recognize"})
        assert response.status_code == 200
    after = client.get(f"{API}/today/tasks", headers=headers).json()
    assert after["activity"]["today"] == {"attempts": 2, "words": 1, "writingVersions": 1}
    assert after["activity"]["total"] == after["activity"]["today"]
    for _ in range(2):
        assert client.get(f"{API}/today/tasks", headers=headers).json()["activity"] == after["activity"]


def test_activity_concurrent_requests_do_not_mutate_cached_bundle(client: TestClient, monkeypatch):
    user = make_user(client, "activity-concurrent")
    now = datetime.now(timezone.utc)
    cached = TodayBundleOut(tasks=[], streak=0, recent_days=[False] * 7,
                            generated_at=now)
    today_cache.store_bundle(user.id, now, cached, today_cache.current_epoch())

    async def run():
        ready = asyncio.Event()
        calls = 0

        async def counts(db, user, day):
            nonlocal calls
            calls += 1
            number = calls
            if calls == 2:
                ready.set()
            await ready.wait()
            return TodayActivityOut(today=ActivityCountsOut(attempts=number))

        monkeypatch.setattr(today, "_activity_counts", counts)
        return await asyncio.gather(today.list_tasks(user=user, db=None),
                                    today.list_tasks(user=user, db=None))

    results = asyncio.run(run())
    assert {bundle.activity.today.attempts for bundle in results} == {1, 2}
    assert results[0] is not results[1]
    assert today_cache.get_cached_bundle(user.id, now) is cached
    assert cached.activity.today.attempts == 0
