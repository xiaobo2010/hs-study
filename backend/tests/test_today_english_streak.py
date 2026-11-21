import asyncio
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models import Attempt, VocabState, Word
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


def seed(*rows):
    async def run():
        async with SessionLocal() as db:
            db.add_all(rows)
            await db.commit()
            return [row.id for row in rows]

    return asyncio.run(run())


def attempt_word(client: TestClient, headers: dict, word_id: int, correct: bool = True):
    return client.post(
        f"{API}/english/words/attempt",
        headers=headers,
        json={"wordId": word_id, "correct": correct, "stage": "recognize"},
    )


def test_word_attempt_counts_into_today_streak(client: TestClient) -> None:
    headers = auth_headers(uid="uid-w-streak", username="uid-w-streak")
    word_id = seed(Word(headword="apple", definitions=[{"pos": "n.", "meaning": "苹果"}]))[0]

    before = client.get(f"{API}/today/tasks", headers=headers).json()
    assert before["streak"] == 0

    response = attempt_word(client, headers, word_id)
    assert response.status_code == 200

    after = client.get(f"{API}/today/tasks", headers=headers).json()
    assert after["streak"] == 1


def test_word_attempt_repeat_same_day_does_not_double_count(client: TestClient) -> None:
    headers = auth_headers(uid="uid-w-repeat", username="uid-w-repeat")
    word_id = seed(Word(headword="banana", definitions=[{"pos": "n.", "meaning": "香蕉"}]))[0]

    for _ in range(3):
        assert attempt_word(client, headers, word_id).status_code == 200

    body = client.get(f"{API}/today/tasks", headers=headers).json()
    assert body["streak"] == 1


def test_word_attempt_streak_chains_with_attempt_days(client: TestClient) -> None:
    uid = "uid-w-chain"
    headers = auth_headers(uid=uid, username=uid)
    word_id = seed(Word(headword="cherry", definitions=[{"pos": "n.", "meaning": "樱桃"}]))[0]

    async def run() -> None:
        yesterday = datetime.now(TZ).date() - timedelta(days=1)
        moment = datetime.combine(yesterday, datetime.min.time(), tzinfo=TZ)
        async with SessionLocal() as db:
            db.add(
                Attempt(
                    user_id=1,
                    raw_answer={"text": "yesterday"},
                    correct=True,
                    created_at=moment.astimezone(timezone.utc),
                )
            )
            await db.commit()

    asyncio.run(run())
    assert attempt_word(client, headers, word_id).status_code == 200
    body = client.get(f"{API}/today/tasks", headers=headers).json()
    assert body["streak"] == 2


def test_word_attempt_streak_isolated_per_user(client: TestClient) -> None:
    headers_a = auth_headers(uid="uid-w-iso-a", username="uid-w-iso-a")
    headers_b = auth_headers(uid="uid-w-iso-b", username="uid-w-iso-b")
    word_id = seed(Word(headword="delta", definitions=[{"pos": "n.", "meaning": "三角洲"}]))[0]

    client.get(f"{API}/auth/session", headers=headers_b)
    assert attempt_word(client, headers_a, word_id).status_code == 200

    streak_a = client.get(f"{API}/today/tasks", headers=headers_a).json()["streak"]
    streak_b = client.get(f"{API}/today/tasks", headers=headers_b).json()["streak"]
    assert streak_a == 1
    assert streak_b == 0


def test_today_english_task_driven_by_due_words_and_done_count(client: TestClient) -> None:
    headers = auth_headers(uid="uid-w-today", username="uid-w-today")
    word_a, word_b = seed(
        Word(headword="eager", definitions=[{"pos": "adj.", "meaning": "渴望的"}]),
        Word(headword="fault", definitions=[{"pos": "n.", "meaning": "缺点"}]),
    )
    seed(
        VocabState(user_id=1, word_id=word_a, fsrs_state={}, lapses=0),
        VocabState(user_id=1, word_id=word_b, fsrs_state={}, lapses=0, due_at=None),
    )

    bundle = client.get(f"{API}/today/tasks", headers=headers).json()
    english = [task for task in bundle["tasks"] if task["subject"] == "english"]
    assert len(english) == 1
    assert english[0]["count"] == 2
    assert english[0]["doneCount"] == 0

    assert attempt_word(client, headers, word_a).status_code == 200
    assert attempt_word(client, headers, word_a, correct=False).status_code == 200

    refreshed = client.get(f"{API}/today/tasks", headers=headers).json()
    english = [task for task in refreshed["tasks"] if task["subject"] == "english"]
    assert english[0]["count"] == 2
    assert english[0]["doneCount"] == 1


def test_today_english_complete_requires_finishing_due_words(client: TestClient) -> None:
    headers = auth_headers(uid="uid-w-complete", username="uid-w-complete")
    word_id = seed(Word(headword="honest", definitions=[{"pos": "adj.", "meaning": "诚实的"}]))[0]
    seed(VocabState(user_id=1, word_id=word_id, fsrs_state={}, lapses=0, due_at=None))

    blocked = client.post(f"{API}/today/tasks/review-english/complete", headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "task_requires_learning"

    assert attempt_word(client, headers, word_id).status_code == 200
    bundle = client.get(f"{API}/today/tasks", headers=headers).json()
    english = next(task for task in bundle["tasks"] if task["subject"] == "english")
    assert english["doneCount"] == english["count"]
    assert bundle["recentDays"][-1] is True

    completed = client.post(f"{API}/today/tasks/review-english/complete", headers=headers)
    assert completed.status_code == 200
    assert completed.json()["done"] is True


def test_today_english_task_hidden_without_words(client: TestClient) -> None:
    headers = auth_headers(uid="uid-w-none", username="uid-w-none")
    bundle = client.get(f"{API}/today/tasks", headers=headers).json()
    assert [task for task in bundle["tasks"] if task["subject"] == "english"] == []


def test_word_attempt_records_activity_timestamp(client: TestClient) -> None:
    headers = auth_headers(uid="uid-w-ts", username="uid-w-ts")
    word_id = seed(Word(headword="grace", definitions=[{"pos": "n.", "meaning": "优雅"}]))[0]

    assert attempt_word(client, headers, word_id).status_code == 200

    async def run() -> dict:
        async with SessionLocal() as db:
            state = (
                await db.execute(select(VocabState).where(VocabState.word_id == word_id))
            ).scalar_one()
            return state.fsrs_state

    fsrs = asyncio.run(run())
    assert fsrs["last_attempt_at"]
    parsed = datetime.fromisoformat(fsrs["last_attempt_at"])
    assert abs((datetime.now(timezone.utc) - parsed).total_seconds()) < 60
