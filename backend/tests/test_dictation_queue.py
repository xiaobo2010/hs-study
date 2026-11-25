import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, update

from app.db.engine import SessionLocal
from app.models import ContentItem, ReviewTask
from tests.conftest import auth_headers


@pytest.fixture(autouse=True)
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


def _run(coro):
    return asyncio.run(coro)


def seed(*rows):
    async def run():
        async with SessionLocal() as db:
            db.add_all(rows)
            await db.commit()
            return [row.id for row in rows]

    return _run(run())


def fetch(model):
    async def run():
        async with SessionLocal() as db:
            return (await db.execute(select(model))).scalars().all()

    return _run(run())


def expire_pending_tasks(content_item_id: int) -> None:
    async def run():
        async with SessionLocal() as db:
            await db.execute(
                update(ReviewTask)
                .where(ReviewTask.content_item_id == content_item_id, ReviewTask.status == "pending")
                .values(due_at=datetime.now(timezone.utc) - timedelta(minutes=1))
            )
            await db.commit()

    _run(run())


def test_dictation_queue_filters_by_difficulty(client):
    ids = seed(
        ContentItem(
            subject="chinese",
            kind="dictation",
            difficulty=1,
            stem={"source": "《劝学》荀子"},
            answer={"text": "故不积跬步，无以至千里。"},
        ),
        ContentItem(
            subject="chinese",
            kind="dictation",
            difficulty=2,
            stem={"source": "《劝学》荀子"},
            answer={"text": "锲而不舍，金石可镂。"},
        ),
        ContentItem(
            subject="chinese",
            kind="dictation",
            difficulty=3,
            stem={"source": "《劝学》荀子"},
            answer={"text": "青，取之于蓝，而青于蓝。"},
        ),
    )
    headers = auth_headers()

    default = client.get("/api/v1/chinese/dictation/queue", headers=headers)
    assert default.status_code == 200
    body = default.json()
    assert [item["id"] for item in body] == [str(item_id) for item_id in ids]
    assert {item["difficulty"] for item in body} == {1, 2, 3}

    for difficulty, expected_id in ((1, ids[0]), (2, ids[1]), (3, ids[2])):
        filtered = client.get(
            f"/api/v1/chinese/dictation/queue?difficulty={difficulty}", headers=headers
        )
        assert filtered.status_code == 200
        entries = filtered.json()
        assert [item["id"] for item in entries] == [str(expected_id)]
        assert entries[0]["difficulty"] == difficulty

    mixed = client.get(
        "/api/v1/chinese/dictation/queue?kind=dictation&difficulty=3", headers=headers
    )
    assert [item["id"] for item in mixed.json()] == [str(ids[2])]

    for bad in ("4", "0", "-1", "abc", ""):
        rejected = client.get(f"/api/v1/chinese/dictation/queue?difficulty={bad}", headers=headers)
        assert rejected.status_code == 422, bad

    for bad_limit in ("0", "-5", "101", "abc"):
        rejected = client.get(f"/api/v1/chinese/dictation/queue?limit={bad_limit}", headers=headers)
        assert rejected.status_code == 422, bad_limit

    rejected_due_limit = client.get("/api/v1/chinese/dictation/due?limit=101", headers=headers)
    assert rejected_due_limit.status_code == 422


def test_context_pagination_reaches_imported_questions(client):
    rows = [
        ContentItem(subject="chinese", kind="context", stem={"source": "旧篇目", "hint": f"情境{i}"}, answer={"text": "测试答案"})
        for i in range(24)
    ] + [
        ContentItem(subject="chinese", kind="context", source_key=f"wechat:pagination:{i}", stem={"source": "导入篇目", "hint": f"理解情境{i}"}, answer={"text": "新增答案"})
        for i in range(185)
    ]
    ids = seed(*rows)
    result = []
    cursor = ""
    while True:
        response = client.get(f"/api/v1/chinese/dictation/queue?kind=context&limit=100&cursor={cursor}", headers=auth_headers())
        assert response.status_code == 200
        page = response.json()
        result.extend(page)
        if len(page) < 100:
            break
        cursor = page[-1]["id"]
    assert [item["id"] for item in result] == [str(item_id) for item_id in ids]
    assert len([item for item in result if item["source"] == "导入篇目"]) == 185


def test_dictation_filters_apply_before_pagination(client):
    seed(*[
        ContentItem(subject="chinese", kind="word_meaning", stem={"scope": "旧范围", "phenomenon": "通假字"}, answer={"text": "旧"})
        for _ in range(21)
    ])
    ids = seed(ContentItem(subject="chinese", kind="word_meaning", stem={"module": "新范围", "phenomenon": "古今异义"}, answer={"text": "新"}))
    response = client.get("/api/v1/chinese/dictation/queue?kind=word_meaning&scope=新范围&phenomenon=古今异义&limit=1", headers=auth_headers())
    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [str(ids[0])]
    assert client.get("/api/v1/chinese/dictation/queue?kind=writing_reference", headers=auth_headers()).status_code == 422


def add_stale_pending_task(user_id: int, content_item_id: int, due_at: datetime) -> None:
    async def run():
        async with SessionLocal() as db:
            db.add(
                ReviewTask(
                    user_id=user_id,
                    subject="chinese",
                    content_item_id=content_item_id,
                    due_at=due_at,
                    origin="dictation",
                )
            )
            await db.commit()

    _run(run())


def test_dictation_wrong_attempt_reschedules_pending_tasks(client):
    ids = seed(
        ContentItem(
            subject="chinese",
            kind="dictation",
            stem={"source": "《劝学》荀子"},
            answer={"text": "锲而不舍，金石可镂。"},
        )
    )
    headers = auth_headers()

    wrong = client.post(
        "/api/v1/chinese/dictation/attempt",
        headers=headers,
        json={"itemId": ids[0], "text": "完全不对"},
    )
    assert wrong.status_code == 200
    assert wrong.json()["correct"] is False

    tasks = fetch(ReviewTask)
    assert len(tasks) == 1
    owner_id = tasks[0].user_id
    original_task_id = tasks[0].id

    expire_pending_tasks(ids[0])
    add_stale_pending_task(owner_id, ids[0], datetime.now(timezone.utc) - timedelta(hours=2))

    due = client.get("/api/v1/chinese/dictation/due", headers=headers)
    assert due.status_code == 200
    body = due.json()
    assert len(body) == 1
    assert body[0]["id"] == str(ids[0])
    assert body[0]["taskId"] == original_task_id

    rescheduled = client.post(
        "/api/v1/chinese/dictation/attempt",
        headers=headers,
        json={"itemId": ids[0], "text": "还是不对"},
    )
    assert rescheduled.status_code == 200
    assert rescheduled.json()["correct"] is False
    assert rescheduled.json()["nextReviewAt"] is not None

    after = client.get("/api/v1/chinese/dictation/due", headers=headers)
    assert after.status_code == 200
    assert after.json() == []

    tasks_after = fetch(ReviewTask)
    own = [task for task in tasks_after if task.user_id == owner_id]
    assert len(own) == 2
    for task in own:
        assert task.status == "pending"
        assert task.due_at.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc) + timedelta(hours=23)

    other_headers = auth_headers(uid="uid-other", username="other", email="other@example.com", name="Other")
    other_wrong = client.post(
        "/api/v1/chinese/dictation/attempt",
        headers=other_headers,
        json={"itemId": ids[0], "text": "也完全不对"},
    )
    assert other_wrong.status_code == 200

    other_due = client.get("/api/v1/chinese/dictation/due", headers=other_headers)
    assert other_due.json() == []

    own_after = [task for task in fetch(ReviewTask) if task.user_id == owner_id]
    assert len(own_after) == 2
    assert all(task.due_at.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc) for task in own_after)
    other_tasks = [task for task in fetch(ReviewTask) if task.user_id != owner_id]
    assert len(other_tasks) == 1
    assert other_tasks[0].status == "pending"


def test_dictation_due_lists_expired_wrong_items_and_closes_on_correct(client):
    ids = seed(
        ContentItem(
            subject="chinese",
            kind="dictation",
            stem={"source": "《劝学》荀子"},
            answer={"text": "锲而不舍，金石可镂。"},
        ),
        ContentItem(
            subject="chinese",
            kind="dictation",
            stem={"source": "《劝学》荀子"},
            answer={"text": "青，取之于蓝，而青于蓝。"},
        ),
    )
    headers = auth_headers()

    empty = client.get("/api/v1/chinese/dictation/due", headers=headers)
    assert empty.status_code == 200
    assert empty.json() == []

    for item_id in ids:
        wrong = client.post(
            "/api/v1/chinese/dictation/attempt",
            headers=headers,
            json={"itemId": item_id, "text": "完全不对"},
        )
        assert wrong.status_code == 200
        assert wrong.json()["correct"] is False
        assert wrong.json()["nextReviewAt"] is not None

    client.post(
        "/api/v1/chinese/dictation/attempt",
        headers=headers,
        json={"itemId": ids[0], "text": "还是不对"},
    )

    not_due_yet = client.get("/api/v1/chinese/dictation/due", headers=headers)
    assert not_due_yet.json() == []

    expire_pending_tasks(ids[0])

    tasks_before = [task for task in fetch(ReviewTask) if task.content_item_id == ids[0]]
    assert len(tasks_before) == 1
    earliest_task_id = min(task.id for task in tasks_before)

    due = client.get("/api/v1/chinese/dictation/due", headers=headers)
    assert due.status_code == 200
    body = due.json()
    assert len(body) == 1
    entry = body[0]
    assert entry["id"] == str(ids[0])
    assert entry["answer"] == "锲而不舍，金石可镂。"
    assert entry["difficulty"] == 1
    assert entry["taskId"] == earliest_task_id
    assert entry["dueAt"] is not None

    other = client.get(
        "/api/v1/chinese/dictation/due",
        headers=auth_headers(uid="uid-other", username="other", email="other@example.com", name="Other"),
    )
    assert other.status_code == 200
    assert other.json() == []

    fixed = client.post(
        "/api/v1/chinese/dictation/attempt",
        headers=headers,
        json={"itemId": ids[0], "text": "锲而不舍，金石可镂。"},
    )
    assert fixed.status_code == 200
    assert fixed.json()["correct"] is True

    tasks_after = fetch(ReviewTask)
    for task in tasks_after:
        if task.content_item_id == ids[0]:
            assert task.status == "done"
        else:
            assert task.status == "pending"

    after_fix = client.get("/api/v1/chinese/dictation/due", headers=headers)
    assert after_fix.json() == []
