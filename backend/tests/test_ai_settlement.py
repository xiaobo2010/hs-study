import asyncio
import json
import logging
import time

import pytest
from sqlalchemy import select
from starlette.requests import ClientDisconnect

from app.ai import billing, gateway, providers, quota
from app.db.engine import SessionLocal
from app.models.ai import AiUsageLog
from tests._ai_db import add_user, run

CONTENT = {"choices": [{"delta": {"content": "你好"}}]}
USAGE = {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 1500}}


def _payload():
    return {"messages": [{"role": "user", "content": "你好"}], "stream": True}


def _frame(payload):
    return b"data: " + json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n\n"


def _serve(stream):
    def fake_stream(payload, meta, invocation=None):
        meta["content_type"] = "text/event-stream"
        return stream

    return fake_stream


class FakeStream:
    def __init__(self, chunks, *, block_next=None, close_gate=None, blocked=None):
        self._chunks = list(chunks)
        self._block_next = block_next
        self._close_gate = close_gate
        self._blocked = blocked
        self.closed = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._chunks:
            return self._chunks.pop(0)
        if self._block_next is not None:
            if self._blocked is not None:
                self._blocked.set()
            await self._block_next.wait()
        raise StopAsyncIteration

    async def aclose(self):
        self.closed = True
        if self._close_gate is not None:
            entered, release = self._close_gate
            entered.set()
            await release.wait()


async def _consume(response):
    async for _chunk in response.body_iterator:
        pass


def _gated_consume(entered, release):
    real = quota.settle_reservation

    async def consume(db, reservation_id, billed_units):
        entered.set()
        await release.wait()
        return await real(db, reservation_id, billed_units)

    return consume


def test_cancel_during_settle_keeps_usage_and_quota():
    async def scenario(monkeypatch):
        entered = asyncio.Event()
        release = asyncio.Event()
        monkeypatch.setattr(quota, "settle_reservation", _gated_consume(entered, release))
        monkeypatch.setattr(
            providers, "chat_completion_stream", _serve(FakeStream([_frame(CONTENT), _frame(USAGE)]))
        )

        baseline = gateway._get_slots().in_use
        async with SessionLocal() as db:
            user = await add_user(db)
            user_id = user.id
            principal = gateway.Principal(user_id=user_id, role=user.role, plan="free")
            response = await gateway.handle_chat(db, principal, _payload(), "req-cancel-settle")

            consumer = asyncio.create_task(_consume(response))
            await asyncio.wait_for(entered.wait(), 5)
            assert gateway.pending_settles() == 1

            consumer.cancel()
            with pytest.raises(asyncio.CancelledError):
                await consumer
            assert gateway.pending_settles() == 1

        release.set()
        assert await gateway.drain_settles(timeout=5) is True
        assert gateway.pending_settles() == 0
        assert gateway._get_slots().in_use == baseline

        async with SessionLocal() as db:
            logs = (await db.scalars(select(AiUsageLog))).all()
            assert len(logs) == 1
            assert logs[0].request_id == "req-cancel-settle"
            assert logs[0].units == 2
            assert logs[0].status == "success"
            snap = await quota.snapshot(db, user_id, "free")
            assert snap["fuel"]["used"] == 2

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_repeated_cancel_during_close_settles_once():
    async def scenario(monkeypatch):
        close_entered = asyncio.Event()
        close_release = asyncio.Event()
        consume_entered = asyncio.Event()
        consume_release = asyncio.Event()
        stream = FakeStream(
            [_frame(CONTENT), _frame(USAGE)],
            close_gate=(close_entered, close_release),
        )
        monkeypatch.setattr(quota, "settle_reservation", _gated_consume(consume_entered, consume_release))
        monkeypatch.setattr(providers, "chat_completion_stream", _serve(stream))

        baseline = gateway._get_slots().in_use
        async with SessionLocal() as db:
            user = await add_user(db)
            user_id = user.id
            principal = gateway.Principal(user_id=user_id, role=user.role, plan="free")
            response = await gateway.handle_chat(db, principal, _payload(), "req-double-cancel")

            body = response.body_iterator
            await body.__anext__()
            await body.__anext__()
            closer = asyncio.create_task(body.aclose())
            await asyncio.wait_for(close_entered.wait(), 5)
            assert gateway.pending_settles() == 1

            closer.cancel()
            closer.cancel()
            with pytest.raises(asyncio.CancelledError):
                await closer
            assert stream.closed
            assert gateway.pending_settles() == 1

        close_release.set()
        consume_release.set()
        assert await gateway.drain_settles(timeout=5) is True
        assert gateway._get_slots().in_use == baseline

        async with SessionLocal() as db:
            logs = (await db.scalars(select(AiUsageLog))).all()
            assert len(logs) == 1
            assert logs[0].request_id == "req-double-cancel"
            assert logs[0].units == 2
            snap = await quota.snapshot(db, user_id, "free")
            assert snap["fuel"]["used"] == 2

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_settle_uses_own_session_after_request_session_closed():
    async def scenario(monkeypatch):
        entered = asyncio.Event()
        release = asyncio.Event()
        monkeypatch.setattr(quota, "settle_reservation", _gated_consume(entered, release))
        monkeypatch.setattr(
            providers, "chat_completion_stream", _serve(FakeStream([_frame(CONTENT), _frame(USAGE)]))
        )

        db = SessionLocal()
        user = await add_user(db)
        user_id = user.id
        principal = gateway.Principal(user_id=user_id, role=user.role, plan="free")
        response = await gateway.handle_chat(db, principal, _payload(), "req-own-session")

        consumer = asyncio.create_task(_consume(response))
        await asyncio.wait_for(entered.wait(), 5)
        await db.close()
        assert not db.in_transaction()

        release.set()
        await consumer
        assert await gateway.drain_settles(timeout=5) is True

        async with SessionLocal() as check:
            log = (await check.scalars(select(AiUsageLog))).one()
            assert log.request_id == "req-own-session"
            assert log.units == 2
            snap = await quota.snapshot(check, user_id, "free")
            assert snap["fuel"]["used"] == 2

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_settle_failure_is_logged_and_counted(caplog, monkeypatch):
    async def scenario(monkeypatch):
        async def broken_settle(*args, **kwargs):
            raise RuntimeError("settle boom")

        monkeypatch.setattr(billing, "settle", broken_settle)
        monkeypatch.setattr(
            providers,
            "chat_completion_stream",
            _serve(FakeStream([_frame(CONTENT), _frame(USAGE), b"data: [DONE]\n\n"])),
        )

        baseline = gateway.settle_failures()
        async with SessionLocal() as db:
            user = await add_user(db)
            principal = gateway.Principal(user_id=user.id, role=user.role, plan="free")
            response = await gateway.handle_chat(db, principal, _payload(), "req-settle-fails")
            text = (await _read(response)).decode()
        await asyncio.sleep(0)
        assert text.rstrip().endswith("data: [DONE]")
        assert gateway.settle_failures() == baseline + 1
        assert gateway.pending_settles() == 0

    caplog.set_level(logging.ERROR, logger="app.ai.gateway")
    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))
    assert any("ai settle task failed" in record.getMessage() for record in caplog.records)


async def _read(response):
    chunks = []
    async for chunk in response.body_iterator:
        chunks.append(chunk if isinstance(chunk, bytes) else chunk.encode())
    return b"".join(chunks)


def _scope(spec_version):
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": spec_version},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/v1/ai/chat",
        "raw_path": b"/api/v1/ai/chat",
        "query_string": b"",
        "headers": [],
        "client": ("127.0.0.1", 1234),
        "server": ("testserver", 80),
    }


def test_asgi_send_failure_after_chunk_settles_once():
    async def scenario(monkeypatch):
        monkeypatch.setattr(
            providers,
            "chat_completion_stream",
            _serve(FakeStream([_frame(CONTENT), _frame(USAGE)])),
        )

        baseline = gateway._get_slots().in_use
        async with SessionLocal() as db:
            user = await add_user(db)
            user_id = user.id
            principal = gateway.Principal(user_id=user_id, role=user.role, plan="free")
            response = await gateway.handle_chat(db, principal, _payload(), "req-asgi-send")
            assert gateway._get_slots().in_use == baseline + 1

            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(message):
                if message["type"] == "http.response.body" and message.get("body"):
                    raise OSError("client gone")

            with pytest.raises(ClientDisconnect):
                await response(_scope("2.4"), receive, send)
            assert gateway._get_slots().in_use == baseline
            assert await gateway.drain_settles(timeout=5) is True

        async with SessionLocal() as db:
            log = (await db.scalars(select(AiUsageLog))).one()
            assert log.request_id == "req-asgi-send"
            snap = await quota.snapshot(db, user_id, "free")
            assert snap["fuel"]["used"] == log.units

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_asgi_disconnect_old_spec_settles_once():
    async def scenario(monkeypatch):
        monkeypatch.setattr(
            providers,
            "chat_completion_stream",
            _serve(FakeStream([_frame(CONTENT), _frame(USAGE)])),
        )

        baseline = gateway._get_slots().in_use
        async with SessionLocal() as db:
            user = await add_user(db)
            user_id = user.id
            principal = gateway.Principal(user_id=user_id, role=user.role, plan="free")
            response = await gateway.handle_chat(db, principal, _payload(), "req-asgi-old-spec")

            first_body = asyncio.Event()
            hang = asyncio.Event()

            async def receive():
                await first_body.wait()
                return {"type": "http.disconnect"}

            async def send(message):
                if message["type"] == "http.response.body" and message.get("body"):
                    first_body.set()
                    await hang.wait()

            await response(_scope("2.0"), receive, send)
            assert gateway._get_slots().in_use == baseline
            assert await gateway.drain_settles(timeout=5) is True

        async with SessionLocal() as db:
            log = (await db.scalars(select(AiUsageLog))).one()
            assert log.request_id == "req-asgi-old-spec"
            snap = await quota.snapshot(db, user_id, "free")
            assert snap["fuel"]["used"] == log.units

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_asgi_unstarted_response_releases_slot_and_settles_once():
    async def scenario(monkeypatch):
        monkeypatch.setattr(
            providers,
            "chat_completion_stream",
            _serve(FakeStream([_frame(CONTENT), _frame(USAGE)])),
        )

        baseline = gateway._get_slots().in_use
        async with SessionLocal() as db:
            user = await add_user(db)
            user_id = user.id
            principal = gateway.Principal(user_id=user_id, role=user.role, plan="free")
            response = await gateway.handle_chat(db, principal, _payload(), "req-asgi-unstarted")

            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(message):
                raise OSError("client gone before start")

            with pytest.raises(ClientDisconnect):
                await response(_scope("2.4"), receive, send)
            assert gateway._get_slots().in_use == baseline
            assert await gateway.drain_settles(timeout=5) is True

        async with SessionLocal() as db:
            log = (await db.scalars(select(AiUsageLog))).one()
            assert log.request_id == "req-asgi-unstarted"
            snap = await quota.snapshot(db, user_id, "free")
            assert snap["fuel"]["used"] == log.units

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def _detached(principal, request_id):
    return gateway._spawn_settle(
        principal,
        request_id,
        model="test-model",
        status="success",
        error_code=None,
        started=time.monotonic(),
        first_token_ms=None,
        tokens=None,
        prompt_chars=1,
        completion_chars=1,
    )


def test_lifespan_drains_pending_settle(monkeypatch):
    async def scenario(monkeypatch):
        from app import main

        async def fast_worker(stop):
            await stop.wait()

        entered = asyncio.Event()
        release = asyncio.Event()

        async def slow_settle(*args, **kwargs):
            entered.set()
            await release.wait()

        monkeypatch.setattr(main, "worker_loop", fast_worker)
        monkeypatch.setattr(billing, "settle", slow_settle)

        principal = gateway.Principal(user_id=1, role="student")
        async with main.lifespan(main.app):
            task = _detached(principal, "req-lifecycle")
            await asyncio.wait_for(entered.wait(), 5)
            assert not task.done()
            asyncio.get_running_loop().call_later(0.05, release.set)
        assert task.done()

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_lifespan_drains_settle_when_worker_fails(caplog):
    async def scenario(monkeypatch):
        from app import main

        async def failing_worker(stop):
            raise RuntimeError("worker boom")

        entered = asyncio.Event()
        release = asyncio.Event()

        async def slow_settle(*args, **kwargs):
            entered.set()
            await release.wait()

        monkeypatch.setattr(main, "worker_loop", failing_worker)
        monkeypatch.setattr(billing, "settle", slow_settle)

        principal = gateway.Principal(user_id=1, role="student")
        async with main.lifespan(main.app):
            task = _detached(principal, "req-lifecycle-worker-fail")
            await asyncio.wait_for(entered.wait(), 5)
            asyncio.get_running_loop().call_later(0.05, release.set)
        assert task.done()

    caplog.set_level(logging.ERROR, logger="app.main")
    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))
    assert any("worker loop exited with error" in record.getMessage() for record in caplog.records)


def test_lifespan_drain_stops_at_budget(monkeypatch):
    async def scenario(monkeypatch):
        from app import main

        async def fast_worker(stop):
            await stop.wait()

        started = asyncio.Event()
        release = asyncio.Event()

        async def stuck_settle(*args, **kwargs):
            started.set()
            await release.wait()

        monkeypatch.setattr(main, "worker_loop", fast_worker)
        monkeypatch.setattr(main, "SETTLE_SHUTDOWN_GRACE_S", 0.2)
        monkeypatch.setattr(billing, "settle", stuck_settle)

        principal = gateway.Principal(user_id=1, role="student")
        began = time.monotonic()
        async with main.lifespan(main.app):
            task = _detached(principal, "req-lifecycle-budget")
            await asyncio.wait_for(started.wait(), 5)
        elapsed = time.monotonic() - began
        assert elapsed < 2
        assert not task.done()

        release.set()
        assert await gateway.drain_settles(timeout=5) is True

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))


def test_client_disconnect_settles_once_without_usage():
    async def scenario(monkeypatch):
        block_next = asyncio.Event()
        blocked = asyncio.Event()
        monkeypatch.setattr(
            providers,
            "chat_completion_stream",
            _serve(FakeStream([_frame(CONTENT)], block_next=block_next, blocked=blocked)),
        )

        baseline = gateway._get_slots().in_use
        async with SessionLocal() as db:
            user = await add_user(db)
            user_id = user.id
            principal = gateway.Principal(user_id=user_id, role=user.role, plan="free")
            response = await gateway.handle_chat(db, principal, _payload(), "req-disconnect")

            consumer = asyncio.create_task(_consume(response))
            await asyncio.wait_for(blocked.wait(), 5)
            consumer.cancel()
            with pytest.raises(asyncio.CancelledError):
                await consumer

        assert await gateway.drain_settles(timeout=5) is True
        assert gateway._get_slots().in_use == baseline

        async with SessionLocal() as db:
            log = (await db.scalars(select(AiUsageLog))).one()
            assert log.request_id == "req-disconnect"
            assert log.status == "cancelled"
            assert log.total_tokens is None
            assert log.has_output is True
            snap = await quota.snapshot(db, user_id, "free")
            assert snap["fuel"]["used"] == log.units

    with pytest.MonkeyPatch.context() as mp:
        run(scenario(mp))
