import asyncio

import pytest
from sqlalchemy import select
from starlette.requests import ClientDisconnect

from app.ai import gateway, providers
from app.core.deps import CurrentUser
from app.db.engine import SessionLocal
from app.models import CoachMessage, User
from app.models.ai import AiUsageLog
from app.routers import coach
from app.schemas.coach import CoachChatIn
from tests.test_coach_chat import create_session, make_fake_stream


def run(coro):
    return asyncio.run(coro)


def scope_for(spec_version):
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": spec_version},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/v1/coach/sessions/1/chat",
        "raw_path": b"/api/v1/coach/sessions/1/chat",
        "query_string": b"",
        "headers": [],
        "client": ("127.0.0.1", 1234),
        "server": ("testserver", 80),
    }


async def current_user(db):
    row = (await db.scalars(select(User).where(User.authentik_uid == "uid-student"))).one()
    return CurrentUser(
        id=row.id, authentik_uid=row.authentik_uid, username=row.username, email=row.email,
        name=row.name, role=row.role, groups=["study-users"], plan=row.plan,
    )


async def assistant_row(session_id):
    async with SessionLocal() as db:
        return (await db.scalars(
            select(CoachMessage)
            .where(CoachMessage.session_id == session_id)
            .order_by(CoachMessage.id)
        )).all()


async def assert_settled_once(request_id):
    assert gateway.pending_settles() == 0
    async with SessionLocal() as db:
        logs = list((await db.scalars(
            select(AiUsageLog).where(AiUsageLog.request_id == request_id)
        )).all())
    assert len(logs) == 1


async def assert_no_base_settle(request_id):
    """首帧即断流：工具阶段被取消，基础 request 不应产生用量行。"""
    assert gateway.pending_settles() == 0
    async with SessionLocal() as db:
        logs = list((await db.scalars(
            select(AiUsageLog).where(AiUsageLog.request_id == request_id)
        )).all())
    assert logs == []


def test_asgi_send_failure_after_chunk_closes_coach_stream(client, monkeypatch):
    captured = []
    monkeypatch.setattr(
        providers, "chat_completion_stream", make_fake_stream(captured, deltas=("回答",))
    )
    session = create_session(client)

    async def scenario():
        baseline = gateway._get_slots().in_use
        async with SessionLocal() as db:
            user = await current_user(db)
            response = await coach.chat(session["id"], CoachChatIn(content="断流问题"), user, db, None)
            assert isinstance(response, coach._CoachStreamResponse)
            request_id = response.headers["X-AI-Request-Id"]

            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(message):
                if message["type"] == "http.response.body" and message.get("body"):
                    raise OSError("client gone")

            with pytest.raises(ClientDisconnect):
                await response(scope_for("2.4"), receive, send)
            assert gateway._get_slots().in_use == baseline
            assert await gateway.drain_settles(timeout=5) is True

        await assert_no_base_settle(request_id)
        rows = await assistant_row(session["id"])
        assert [row.role for row in rows] == ["user", "assistant"]
        assert rows[1].content == ""
        assert rows[1].meta["aborted"] is True
        assert "status" not in rows[1].meta

    run(scenario())


def test_asgi_disconnect_old_spec_closes_coach_stream(client, monkeypatch):
    captured = []
    monkeypatch.setattr(
        providers, "chat_completion_stream", make_fake_stream(captured, deltas=("回答",))
    )
    session = create_session(client)

    async def scenario():
        baseline = gateway._get_slots().in_use
        async with SessionLocal() as db:
            user = await current_user(db)
            response = await coach.chat(session["id"], CoachChatIn(content="旧规范断流"), user, db, None)
            request_id = response.headers["X-AI-Request-Id"]
            first_body = asyncio.Event()
            hang = asyncio.Event()

            async def receive():
                await first_body.wait()
                return {"type": "http.disconnect"}

            async def send(message):
                if message["type"] == "http.response.body" and message.get("body"):
                    first_body.set()
                    await hang.wait()

            await response(scope_for("2.0"), receive, send)
            assert gateway._get_slots().in_use == baseline
            assert await gateway.drain_settles(timeout=5) is True

        await assert_no_base_settle(request_id)
        rows = await assistant_row(session["id"])
        assert rows[1].meta["aborted"] is True
        assert "status" not in rows[1].meta

    run(scenario())


def test_asgi_unstarted_response_finalizes_interrupted(client, monkeypatch):
    captured = []
    monkeypatch.setattr(
        providers, "chat_completion_stream", make_fake_stream(captured, deltas=("回答",))
    )
    session = create_session(client)

    async def scenario():
        baseline = gateway._get_slots().in_use
        async with SessionLocal() as db:
            user = await current_user(db)
            response = await coach.chat(session["id"], CoachChatIn(content="未开始"), user, db, None)
            request_id = response.headers["X-AI-Request-Id"]

            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(message):
                raise OSError("client gone before start")

            with pytest.raises(ClientDisconnect):
                await response(scope_for("2.4"), receive, send)
            assert gateway._get_slots().in_use == baseline
            assert await gateway.drain_settles(timeout=5) is True

        await assert_no_base_settle(request_id)
        rows = await assistant_row(session["id"])
        assert rows[1].content == ""
        assert rows[1].meta["aborted"] is True
        assert "status" not in rows[1].meta

    run(scenario())


def test_asgi_completed_stream_finalizes_once(client, monkeypatch):
    captured = []
    monkeypatch.setattr(
        providers, "chat_completion_stream", make_fake_stream(captured, deltas=("回答",))
    )
    session = create_session(client)

    async def scenario():
        baseline = gateway._get_slots().in_use
        async with SessionLocal() as db:
            user = await current_user(db)
            response = await coach.chat(session["id"], CoachChatIn(content="正常完成"), user, db, None)
            request_id = response.headers["X-AI-Request-Id"]
            body = bytearray()

            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(message):
                if message["type"] == "http.response.body":
                    body.extend(message.get("body") or b"")

            await response(scope_for("2.4"), receive, send)
            assert gateway._get_slots().in_use == baseline
            assert await gateway.drain_settles(timeout=5) is True
            assert b"data: [DONE]" in bytes(body)

        await assert_settled_once(request_id)
        rows = await assistant_row(session["id"])
        assert rows[1].content == "回答"
        assert "status" not in rows[1].meta
        assert "aborted" not in rows[1].meta

    run(scenario())
