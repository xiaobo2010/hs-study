import asyncio
from datetime import datetime, timezone

import pytest

from app.db.engine import SessionLocal
from app.models import ContentItem, User
from app.seeds import DEFAULT_DATA_DIR, run_import
from app.services import math_daily
from tests.conftest import auth_headers

DAILY = "/api/v1/math/daily"
ATTEMPT = f"{DAILY}/attempt"


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        utc = datetime(2026, 11, 21, 15, 59, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz):
            return cls.utc.astimezone(tz)

    monkeypatch.setattr(math_daily, "datetime", Clock)
    return Clock


def _item(title="测试短答题", **changes):
    return ContentItem(**({
        "subject": "math",
        "kind": "exercise",
        "source_type": "bank",
        "verification_status": "verified",
        "stem": {
            "question_format": math_daily.DAILY_QUESTION_FORMAT,
            "title": title,
            "text": "求 1 除以 2 的结果。",
            "hint": "答案是二分之一。",
        },
        "answer": {"text": "1/2"},
        "explanation": {"text": "1 除以 2 等于 0.5。"},
    } | changes))


def _seed(*items):
    async def run():
        async with SessionLocal() as db:
            user = User(authentik_uid="uid-private", username="private", role="student")
            db.add(user)
            await db.flush()
            private = _item("私有题", created_by=user.id)
            db.add_all([*items, private])
            await db.flush()
            ids = [item.id for item in (*items, private)]
            await db.commit()
            return ids

    return asyncio.run(run())


def test_daily_requires_login_and_supports_empty_bank(client, clock):
    assert client.get(DAILY).status_code == 401
    payload = {"date": "2026-11-21", "problemId": 1, "answer": "0.5"}
    assert client.post(ATTEMPT, json=payload).status_code == 401
    response = client.get(DAILY, headers=auth_headers())
    assert response.status_code == 200
    assert response.json() == {"date": "2026-11-21", "problem": None}
    assert client.post(ATTEMPT, headers=auth_headers(), json=payload).status_code == 404


def test_daily_filters_bank_and_rotates_at_shanghai_midnight(client, clock):
    ids = _seed(
        _item("公开一"), _item("公开二"),
        _item(verification_status="pending"), _item(verification_status="failed"),
        _item(source_type="ai_generated"), _item(kind="writing_prompt"), _item(subject="english"),
        _item(stem={"text": "没有题型标记"}),
        _item(stem={"question_format": math_daily.DAILY_QUESTION_FORMAT, "text": " "}),
        _item(answer={"index": 1}), _item(answer={"text": "   "}), _item(answer=["1/2"]),
    )
    headers = auth_headers(uid="uid-private")
    first_response = client.get(DAILY, headers=headers)
    assert first_response.headers["cache-control"] == "private, no-store"
    first = first_response.json()
    assert first["date"] == "2026-11-21"
    assert first["problem"]["id"] in ids[:2]
    assert set(first["problem"]) == {"id", "title", "stem"}
    assert client.get(DAILY, headers=auth_headers()).json() == first

    clock.utc = clock.utc.replace(hour=16, minute=0)
    second = client.get(DAILY, headers=headers).json()
    assert second["date"] == "2026-11-22"
    assert {first["problem"]["id"], second["problem"]["id"]} == set(ids[:2])
    stale = client.post(ATTEMPT, headers=headers, json={
        "date": first["date"], "problemId": first["problem"]["id"], "answer": "0.5",
    })
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "math_daily_date_mismatch"
    for wrong_id in (first["problem"]["id"], *ids[2:]):
        rejected = client.post(ATTEMPT, headers=headers, json={
            "date": second["date"], "problemId": wrong_id, "answer": "0.5",
        })
        assert rejected.status_code == 404
        assert rejected.json()["error"]["code"] == "math_daily_problem_not_found"


def test_attempt_reuses_equivalence_and_supports_repeated_self_checks(client, clock):
    item_id, _ = _seed(_item(explanation=None))
    headers = auth_headers()
    payload = {"date": "2026-11-21", "problemId": item_id, "answer": "0.6"}
    wrong = client.post(ATTEMPT, headers=headers, json=payload)
    assert wrong.status_code == 200
    assert wrong.json() == {"correct": False, "expectedAnswer": "1/2", "explanation": None}
    right = client.post(ATTEMPT, headers=headers, json=payload | {"answer": " ５０％ "})
    assert right.status_code == 200
    assert right.json() == {"correct": True, "expectedAnswer": "1/2", "explanation": None}
    for invalid in ({"answer": " "}, {"answer": "x" * 201}, {"date": 0}, {"date": "2026-02-30"}):
        assert client.post(ATTEMPT, headers=headers, json=payload | invalid).status_code == 422


def test_daily_interval_answer_does_not_error(client, clock):
    item_id, _ = _seed(_item(answer={"text": "[1,+∞)"}))
    headers = auth_headers()
    payload = {"date": "2026-11-21", "problemId": item_id}
    response = client.post(ATTEMPT, headers=headers, json=payload | {"answer": "x>=1"})
    assert response.status_code == 200
    assert response.json() == {
        "correct": True,
        "expectedAnswer": "[1,+∞)",
        "explanation": "1 除以 2 等于 0.5。",
    }


def test_daily_short_answer_does_not_apply_multiple_choice_ordering(client, clock):
    item_id, _ = _seed(_item(answer={"text": "BC"}))
    headers = auth_headers()
    payload = {"date": "2026-11-21", "problemId": item_id}
    exact = client.post(ATTEMPT, headers=headers, json=payload | {"answer": "BC"})
    reordered = client.post(ATTEMPT, headers=headers, json=payload | {"answer": "CB"})
    assert exact.status_code == 200
    assert exact.json()["correct"] is True
    assert reordered.status_code == 200
    assert reordered.json()["correct"] is False


def test_math_seed_entry_populates_daily_and_is_idempotent(client, clock):
    assert asyncio.run(run_import(DEFAULT_DATA_DIR, {"math"}))["math_daily_created"] == 7
    assert asyncio.run(run_import(DEFAULT_DATA_DIR, {"math"}))["math_daily_created"] == 0
    headers = auth_headers()
    today = client.get(DAILY, headers=headers).json()
    assert today["problem"]["title"]
    attempt = client.post(ATTEMPT, headers=headers, json={
        "date": today["date"], "problemId": today["problem"]["id"], "answer": "0",
    })
    assert attempt.status_code == 200
    assert attempt.json()["explanation"]
