import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models import (Asset, Attempt, ContentItem, KnowledgePoint, Mastery, ReviewTask,
                        User, VocabState, Word, WritingFeedback, WritingVersion, WritingWork)
from tests.conftest import auth_headers


def seed(callback):
    async def run():
        async with SessionLocal() as db:
            await callback(db)
            await db.commit()
    asyncio.run(run())


def test_profile_identity_survives_sso_and_scope_updates(client):
    headers = auth_headers()
    result = client.put("/api/v1/profile", headers=headers, json={
        "nickname": "  小鱼  ", "avatarUrl": "builtin:avatar-1",
        "subjectScopes": {"english": {"dailyNewWords": 12}},
    })
    assert result.status_code == 200
    assert result.json()["nickname"] == "小鱼"
    changed_sso = auth_headers(name="Changed SSO")
    result = client.put("/api/v1/profile", headers=changed_sso, json={"dailyMinutes": 60})
    assert result.json()["nickname"] == "小鱼"
    assert result.json()["avatarUrl"] == "builtin:avatar-1"
    assert result.json()["subjectScopes"] == {"english": {"dailyNewWords": 12}}
    assert client.get("/api/v1/profile", headers=auth_headers(uid="other")).json()["nickname"] is None
    cleared = client.put("/api/v1/profile", headers=headers, json={"nickname": " ", "avatarUrl": None})
    assert cleared.json()["nickname"] is None
    assert cleared.json()["avatarUrl"] is None


@pytest.mark.parametrize("value", ["https://example.com/a.png", "//example.com/a", "javascript:alert(1)",
                                    "data:image/png;base64,a", "/api/v1/assets/1/../2", "/api/v1/assets/1?x=1"])
def test_profile_rejects_unsafe_avatar(client, value):
    assert client.put("/api/v1/profile", headers=auth_headers(), json={"avatarUrl": value}).status_code == 422


def test_profile_nickname_length(client):
    assert client.put("/api/v1/profile", headers=auth_headers(), json={"nickname": "x" * 41}).status_code == 422


def test_profile_avatar_requires_owned_image(client):
    client.get("/api/v1/profile", headers=auth_headers())
    client.get("/api/v1/profile", headers=auth_headers(uid="other"))

    async def add(db):
        users = (await db.scalars(select(User).order_by(User.id))).all()
        for identifier, owner, mime in [(1, users[0].id, "image/png"), (2, users[1].id, "image/png"),
                                         (3, users[0].id, "application/pdf"), (4, users[0].id, "image/svg+xml")]:
            db.add(Asset(id=identifier, user_id=owner, mime=mime, size_bytes=1,
                         sha256=str(identifier) * 64, filename=f"{identifier}.bin"))
    seed(add)
    for identifier, status in [(1, 200), (2, 404), (3, 422), (4, 422), (999, 404)]:
        response = client.put("/api/v1/profile", headers=auth_headers(),
                              json={"avatarUrl": f"/api/v1/assets/{identifier}"})
        assert response.status_code == status


def test_profile_empty_aggregates_and_month_validation(client):
    headers = auth_headers()
    assert client.get("/api/v1/profile/stats", headers=headers).json() == {
        "mistakesTotal": 0, "mistakesMastered": 0, "essayTotal": 0, "essayAvgScore": 0,
        "wordsMastered": 0, "wordsTarget": 0, "streak": 0,
    }
    assert all(not group["items"] for group in client.get("/api/v1/profile/mastery", headers=headers).json())
    february = client.get("/api/v1/profile/calendar?month=2024-02", headers=headers).json()
    assert len(february["days"]) == 29
    assert all(day["count"] == day["plannedCount"] == 0 for day in february["days"])
    assert february["summary"] == "本月积累 0 条学习记录，学习 0 天（作答与写作）。"
    for month in ["2024-13", "2024-2", "0000-01", "garbage"]:
        assert client.get(f"/api/v1/profile/calendar?month={month}", headers=headers).status_code == 422
    assert len(client.get("/api/v1/profile/calendar", headers=headers).json()["month"]) == 7


def test_profile_real_aggregates_and_calendar_no_double_count(client):
    headers = auth_headers()
    client.get("/api/v1/profile", headers=headers)
    client.get("/api/v1/profile", headers=auth_headers(uid="other"))

    async def add(db):
        users = (await db.scalars(select(User).order_by(User.id))).all()
        owner, other = users[0].id, users[1].id
        db.add(KnowledgePoint(id=1, subject="math", code="test-kp", name="函数"))
        db.add(ContentItem(id=1, subject="math", kind="exercise", knowledge_point_ids=[1, 1]))
        db.add(Word(id=1, headword="test", level="gaokao-3500"))
        await db.flush()
        boundary = datetime(2024, 1, 31, 16, 0, tzinfo=timezone.utc)
        db.add_all([
            Attempt(user_id=owner, content_item_id=1, correct=True, created_at=boundary),
            Attempt(user_id=owner, content_item_id=1, correct=False, created_at=boundary),
            Attempt(user_id=other, content_item_id=1, correct=True, created_at=boundary),
            Mastery(user_id=owner, knowledge_point_id=1, level=0, evidence={"manualMastered": True}),
            ReviewTask(user_id=owner, subject="math", content_item_id=1, status="done", due_at=boundary),
            ReviewTask(user_id=owner, subject="math", content_item_id=1, status="pending", due_at=boundary),
            ReviewTask(user_id=owner, subject="math", status="done", due_at=datetime(2024, 2, 2, tzinfo=timezone.utc)),
            VocabState(user_id=owner, word_id=1, lapses=0, fsrs_state={"reps": 3}),
            WritingWork(id=1, user_id=owner, subject="chinese", work_type="essay", title="作文"),
        ])
        await db.flush()
        db.add_all([
            WritingVersion(id=1, work_id=1, version_no=1, text="正文", created_at=boundary),
            WritingVersion(work_id=1, version_no=2, text=" \n\t　", created_at=boundary),
            WritingVersion(work_id=1, version_no=3, text=None, created_at=boundary),
        ])
        await db.flush()
        db.add(WritingFeedback(version_id=1, score={"totalScore": 42, "totalMax": 60}))
    seed(add)
    stats = client.get("/api/v1/profile/stats", headers=headers).json()
    assert stats == {"mistakesTotal": 1, "mistakesMastered": 1, "essayTotal": 1,
                     "essayAvgScore": 42, "wordsMastered": 1, "wordsTarget": 1, "streak": 0}
    mastery = client.get("/api/v1/profile/mastery", headers=headers).json()
    assert next(group for group in mastery if group["key"] == "math")["items"] == []
    calendar = client.get("/api/v1/profile/calendar?month=2024-02", headers=headers).json()
    days = calendar["days"]
    assert days[0] == {"date": 1, "count": 3, "plannedCount": 3, "state": "done"}
    assert days[1] == {"date": 2, "count": 0, "plannedCount": 1, "state": "none"}
    assert calendar["summary"] == "本月积累 3 条学习记录，学习 1 天（作答与写作）。"
    other = client.get("/api/v1/profile/stats", headers=auth_headers(uid="other")).json()
    assert other["mistakesTotal"] == other["essayTotal"] == other["wordsMastered"] == 0


def test_profile_vocab_snapshot_counts_for_streak_but_not_calendar(client):
    headers = auth_headers()
    client.get("/api/v1/profile", headers=headers)

    async def add(db):
        owner = await db.scalar(select(User.id))
        db.add(Word(id=1, headword="test", level="gaokao-3500"))
        await db.flush()
        db.add(VocabState(user_id=owner, word_id=1, lapses=0, fsrs_state={
            "reps": 4, "last_attempt_at": datetime.now(timezone.utc).isoformat(),
        }))

    seed(add)
    assert client.get("/api/v1/profile/stats", headers=headers).json()["streak"] == 1
    calendar = client.get("/api/v1/profile/calendar", headers=headers).json()
    assert all(day["count"] == 0 for day in calendar["days"])
    assert calendar["summary"] == "本月积累 0 条学习记录，学习 0 天（作答与写作）。"


def test_profile_recent_mastery_normalized_scores_and_vocab_review_state(client):
    headers = auth_headers()
    client.get("/api/v1/profile", headers=headers)

    async def add(db):
        owner = await db.scalar(select(User.id))
        db.add(KnowledgePoint(id=1, subject="english", code="recent", name="语法"))
        db.add(ContentItem(id=1, subject="english", kind="exercise", knowledge_point_ids=[1]))
        db.add_all([Word(id=i, headword=f"word-{i}", level="gaokao-3500") for i in range(1, 4)])
        db.add(Word(id=4, headword="other-book", level="other-book"))
        db.add_all([WritingWork(id=i, user_id=owner, subject="english", work_type="essay", title=str(i)) for i in (1, 2)])
        await db.flush()
        now = datetime.now(timezone.utc)
        db.add_all([
            Attempt(user_id=owner, content_item_id=1, correct=True, created_at=now),
            Attempt(user_id=owner, content_item_id=1, correct=False, created_at=now),
            Attempt(user_id=owner, content_item_id=1, correct=True, created_at=now - timedelta(days=31)),
            VocabState(user_id=owner, word_id=1, lapses=0, fsrs_state={"reps": 1}),
            VocabState(user_id=owner, word_id=2, lapses=1, fsrs_state={"reps": 3}),
            VocabState(user_id=owner, word_id=3, lapses=0, fsrs_state={"reps": 3}),
            WritingVersion(id=1, work_id=1, version_no=1, text="a", created_at=now),
            WritingVersion(id=2, work_id=1, version_no=2, text="b", created_at=now),
            WritingVersion(id=3, work_id=2, version_no=1, text="c", created_at=now),
        ])
        await db.flush()
        db.add_all([WritingFeedback(version_id=1, score={"totalScore": 20, "totalMax": 25}),
                    WritingFeedback(version_id=3, score={"totalScore": 30, "totalMax": 60})])
    seed(add)
    stats = client.get("/api/v1/profile/stats", headers=headers).json()
    assert stats["essayAvgScore"] == 39
    assert stats["wordsMastered"] == 1
    assert stats["wordsTarget"] == 3
    assert stats["streak"] == 1
    mastery = client.get("/api/v1/profile/mastery", headers=headers).json()
    assert next(group for group in mastery if group["key"] == "english")["items"] == [{"name": "语法", "mastery": 50}]
