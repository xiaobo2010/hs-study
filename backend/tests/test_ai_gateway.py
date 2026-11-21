import json

import pytest
from sqlalchemy import select

from app.ai import gateway, providers, quota
from app.ai.providers import UpstreamError
from app.models.ai import AiUsageLog
from tests._ai_db import add_user, make_session, prepare, run


def _payload(stream=False):
    return {"messages": [{"role": "user", "content": "你好"}], "stream": stream}


def _body_with_usage(total=1500):
    return {
        "choices": [{"message": {"role": "assistant", "content": "你好，世界"}}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": total},
    }


async def _collect(response):
    chunks = []
    async for chunk in response.body_iterator:
        chunks.append(chunk if isinstance(chunk, bytes) else chunk.encode())
    return b"".join(chunks).decode()


def test_non_stream_success_billing():
    async def scenario(monkeypatch):
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            principal = gateway.Principal(user_id=user_id, role=user_role, plan="free")

            async def fake_completion(payload):
                return _body_with_usage(1500)

            monkeypatch.setattr(providers, "chat_completion", fake_completion)
            response = await gateway.handle_chat(db, principal, _payload(), "req-1")
            assert response.status_code == 200

            snap = await quota.snapshot(db, user_id, "free")
            assert snap["fuel"]["used"] == 2
            logs = (await db.scalars(select(AiUsageLog))).all()
            assert len(logs) == 1
            assert logs[0].units == 2
            assert logs[0].total_tokens == 1500
            assert logs[0].status == "success"
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_stream_frames_usage_and_done():
    async def scenario(monkeypatch):
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            principal = gateway.Principal(user_id=user_id, role=user_role, plan="free")

            def fake_stream(payload, meta):
                meta["content_type"] = "text/event-stream"

                async def gen():
                    yield b'data: {"choices":[{"delta":{"content":"\xe4\xbd\xa0\xe5\xa5\xbd"}}]}\n\n'
                    yield b'data: {"choices":[],"usage":{"prompt_tokens":100,"completion_tokens":50,"total_tokens":1500}}\n\n'
                    yield b"data: [DONE]\n\n"

                return gen()

            monkeypatch.setattr(providers, "chat_completion_stream", fake_stream)
            response = await gateway.handle_chat(db, principal, _payload(stream=True), "req-2")
            assert response.media_type == "text/event-stream"
            text = await _collect(response)
            assert text.count("data:") >= 3
            assert text.rstrip().endswith("data: [DONE]")

            snap = await quota.snapshot(db, user_id, "free")
            assert snap["fuel"]["used"] == 2
            log = (await db.scalars(select(AiUsageLog))).one()
            assert log.units == 2
            assert log.total_tokens == 1500
            assert log.first_token_ms is not None
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_stream_mid_failure_emits_error_frame_and_done():
    async def scenario(monkeypatch):
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            principal = gateway.Principal(user_id=user_id, role=user_role, plan="free")

            def fake_stream(payload, meta):
                meta["content_type"] = "text/event-stream"

                async def gen():
                    yield b'data: {"choices":[{"delta":{"content":"abc"}}]}\n\n'
                    raise UpstreamError("AI_UPSTREAM_UNAVAILABLE", 502)

                return gen()

            monkeypatch.setattr(providers, "chat_completion_stream", fake_stream)
            response = await gateway.handle_chat(db, principal, _payload(stream=True), "req-3")
            text = await _collect(response)
            assert "AI_UPSTREAM_UNAVAILABLE" in text
            assert text.rstrip().endswith("data: [DONE]")

            log = (await db.scalars(select(AiUsageLog))).one()
            assert log.status == "error"
            assert log.error_code == "AI_UPSTREAM_UNAVAILABLE"
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_stream_first_chunk_failure_falls_back_to_blocking():
    async def scenario(monkeypatch):
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            principal = gateway.Principal(user_id=user_id, role=user_role, plan="free")

            def fake_stream(payload, meta):
                async def gen():
                    raise UpstreamError("AI_UPSTREAM_UNAVAILABLE", 502)
                    yield b""

                return gen()

            async def fake_completion(payload):
                assert "stream" not in payload
                return _body_with_usage(500)

            monkeypatch.setattr(providers, "chat_completion_stream", fake_stream)
            monkeypatch.setattr(providers, "chat_completion", fake_completion)
            response = await gateway.handle_chat(db, principal, _payload(stream=True), "req-4")
            assert response.media_type == "text/event-stream"
            text = await _collect(response)
            payload = json.loads(text.split("data: ", 1)[1].split("\n\n", 1)[0])
            assert payload["choices"][0]["message"]["content"] == "你好，世界"
            assert text.rstrip().endswith("data: [DONE]")
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_tools_rejected_and_model_allowlist():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            principal = gateway.Principal(user_id=user_id, role=user_role, plan="free")

            response = await gateway.handle_chat(
                db, principal, {**_payload(), "tools": [{"type": "function"}]}, "req-5"
            )
            assert response.status_code == 400
            assert b"AI_TOOLS_UNSUPPORTED" in response.body

            response = await gateway.handle_chat(
                db, principal, {**_payload(), "model": "not-allowed"}, "req-6"
            )
            assert response.status_code == 400
            assert b"AI_MODEL_NOT_ALLOWED" in response.body
        await engine.dispose()

    run(scenario())


def test_quota_exceeded_returns_429_without_upstream_call():
    async def scenario(monkeypatch):
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            user_id, user_role = user.id, user.role
            await quota.set_user_limit(db, user_id, 0)
            principal = gateway.Principal(user_id=user_id, role=user_role, plan="free")

            async def fake_completion(payload):
                raise AssertionError("upstream must not be called")

            monkeypatch.setattr(providers, "chat_completion", fake_completion)
            response = await gateway.handle_chat(db, principal, _payload(), "req-7")
            assert response.status_code == 429
            body = json.loads(response.body)
            assert body["error"]["code"] == "AI_QUOTA_EXCEEDED"
            assert body["error"]["detail"]["limit"] == 0
        await engine.dispose()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))
