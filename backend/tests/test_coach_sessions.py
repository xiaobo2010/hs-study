import asyncio

import pytest
from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models import CoachMessage, CoachSession
from tests.conftest import auth_headers


def run_async(coro):
    return asyncio.run(coro)


OTHER_HEADERS = auth_headers(uid="uid-other", username="other")


def _create_session(client, **body):
    response = client.post("/api/v1/coach/sessions", headers=auth_headers(), json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_session_crud_roundtrip(client):
    created = _create_session(client)
    assert created["title"] == "新的对话"
    assert created["messages"] == []

    renamed = client.patch(
        f"/api/v1/coach/sessions/{created['id']}", headers=auth_headers(), json={"title": "函数压轴题"}
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "函数压轴题"

    detail = client.get(f"/api/v1/coach/sessions/{created['id']}", headers=auth_headers())
    assert detail.status_code == 200
    assert detail.json()["title"] == "函数压轴题"

    listing = client.get("/api/v1/coach/sessions", headers=auth_headers())
    assert listing.status_code == 200
    items = listing.json()
    assert len(items) == 1
    assert items[0]["title"] == "函数压轴题"
    assert items[0]["messageCount"] == 0
    assert items[0]["lastMessage"] is None


def test_session_isolation_other_user_gets_404(client):
    created = _create_session(client)
    get = client.get(f"/api/v1/coach/sessions/{created['id']}", headers=OTHER_HEADERS)
    assert get.status_code == 404
    assert get.json()["error"]["code"] == "coach_session_not_found"

    patch = client.patch(
        f"/api/v1/coach/sessions/{created['id']}", headers=OTHER_HEADERS, json={"title": "偷改标题"}
    )
    assert patch.status_code == 404

    delete = client.delete(f"/api/v1/coach/sessions/{created['id']}", headers=OTHER_HEADERS)
    assert delete.status_code == 404

    chat = client.post(
        f"/api/v1/coach/sessions/{created['id']}/chat", headers=OTHER_HEADERS, json={"content": "hi"}
    )
    assert chat.status_code == 404
    assert chat.json()["error"]["code"] == "coach_session_not_found"


def test_delete_session_removes_messages(client):
    created = _create_session(
        client,
        messages=[
            {"role": "user", "content": "第一问"},
            {"role": "assistant", "content": "先想想已知条件是什么？"},
        ],
    )
    session_id = created["id"]
    assert len(created["messages"]) == 2

    response = client.delete(f"/api/v1/coach/sessions/{session_id}", headers=auth_headers())
    assert response.status_code == 204

    async def count_rows():
        async with SessionLocal() as db:
            sessions = (await db.scalars(select(CoachSession))).all()
            messages = (await db.scalars(select(CoachMessage))).all()
            return len(sessions), len(messages)

    assert run_async(count_rows()) == (0, 0)


def test_import_messages_seeded_and_clipped(client):
    long_text = "长" * 4000
    created = _create_session(
        client,
        title="本地导入",
        messages=[{"role": "user", "content": long_text}],
    )
    assert created["title"] == "本地导入"
    assert len(created["messages"]) == 1
    assert len(created["messages"][0]["content"]) == 2000
    assert created["messages"][0]["meta"]["imported"] is True


def test_import_message_count_guarded(client):
    seeds = [{"role": "user", "content": "hi"}] * 41
    response = client.post(
        "/api/v1/coach/sessions", headers=auth_headers(), json={"messages": seeds}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "coach_import_too_many_messages"


def test_clear_session_messages(client):
    created = _create_session(
        client, messages=[{"role": "user", "content": "问题"}, {"role": "assistant", "content": "答"}]
    )
    response = client.delete(
        f"/api/v1/coach/sessions/{created['id']}/messages", headers=auth_headers()
    )
    assert response.status_code == 204
    detail = client.get(f"/api/v1/coach/sessions/{created['id']}", headers=auth_headers())
    assert detail.json()["messages"] == []


def test_delete_message_scoped_to_owner(client):
    created = _create_session(client, messages=[{"role": "assistant", "content": "占位"}])
    message_id = created["messages"][0]["id"]
    response = client.delete(f"/api/v1/coach/messages/{message_id}", headers=OTHER_HEADERS)
    assert response.status_code == 404
    response = client.delete(f"/api/v1/coach/messages/{message_id}", headers=auth_headers())
    assert response.status_code == 204
    detail = client.get(f"/api/v1/coach/sessions/{created['id']}", headers=auth_headers())
    assert detail.json()["messages"] == []


def test_list_sessions_exposes_latest_user_message_context(client):
    created = _create_session(client)

    async def seed():
        async with SessionLocal() as db:
            session = await db.get(CoachSession, created["id"])
            db.add(CoachMessage(
                session_id=session.id, user_id=session.user_id, role="user", content="这篇作文怎么改",
                meta={"pageContext": {"subject": "chinese", "title": "我的母亲", "source": "写作复盘"}},
            ))
            db.add(CoachMessage(
                session_id=session.id, user_id=session.user_id, role="assistant",
                content="先看结构", meta={},
            ))
            await db.commit()

    run_async(seed())
    other = _create_session(client, messages=[{"role": "user", "content": "无上下文"}])
    items = {item["id"]: item for item in client.get("/api/v1/coach/sessions", headers=auth_headers()).json()}
    assert items[created["id"]]["context"] == {
        "subject": "chinese", "title": "我的母亲", "source": "写作复盘",
    }
    assert items[created["id"]]["lastMessage"]["role"] == "assistant"
    assert items[other["id"]]["context"] is None


def test_list_sessions_preview_and_pagination(client):
    for index in range(3):
        _create_session(
            client,
            title=f"会话{index}",
            messages=[{"role": "user", "content": f"第 {index} 个问题"}],
        )
    listing = client.get("/api/v1/coach/sessions", headers=auth_headers())
    items = listing.json()
    assert [item["title"] for item in items] == ["会话2", "会话1", "会话0"]
    assert items[0]["lastMessage"]["content"] == "第 2 个问题"
    assert items[0]["messageCount"] == 1

    page = client.get(
        "/api/v1/coach/sessions",
        headers=auth_headers(),
        params={"cursor": str(items[0]["id"]), "limit": 1},
    )
    assert [item["title"] for item in page.json()] == ["会话1"]

    bad = client.get("/api/v1/coach/sessions", headers=auth_headers(), params={"cursor": "abc"})
    assert bad.status_code == 422
