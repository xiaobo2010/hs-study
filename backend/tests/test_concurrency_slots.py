import asyncio

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.ai import gateway, providers
from app.ai.config import ai_settings
from tests._ai_db import add_user, prepare


async def _wait_until(predicate, timeout: float = 2.0) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() > deadline:
            raise AssertionError("condition not met in time")
        await asyncio.sleep(0.001)


async def _collect(response) -> bytes:
    chunks = []
    async for chunk in response.body_iterator:
        chunks.append(chunk if isinstance(chunk, bytes) else chunk.encode())
    return b"".join(chunks)


def test_cross_priority_wakeup_order():
    async def scenario():
        slots = gateway.PrioritySlots(2)
        await slots.acquire(2)
        await slots.acquire(2)
        order: list[str] = []
        gates = {name: asyncio.Event() for name in ("free", "premium", "owner")}

        async def holder(name: str, priority: int) -> None:
            await slots.acquire(priority)
            order.append(name)
            await gates[name].wait()
            slots.release()

        tasks = [
            asyncio.create_task(holder("free", 0)),
            asyncio.create_task(holder("premium", 1)),
            asyncio.create_task(holder("owner", 2)),
        ]
        await _wait_until(lambda: slots.waiting == 3)
        assert slots.in_use == 2

        slots.release()
        await _wait_until(lambda: order == ["owner"])
        slots.release()
        await _wait_until(lambda: order == ["owner", "premium"])
        assert slots.waiting == 1
        assert slots.in_use == 2

        gates["owner"].set()
        await _wait_until(lambda: order == ["owner", "premium", "free"])
        gates["premium"].set()
        gates["free"].set()
        await asyncio.gather(*tasks)
        assert slots.in_use == 0
        assert slots.waiting == 0

    asyncio.run(scenario())


def test_same_priority_is_fifo():
    async def scenario():
        slots = gateway.PrioritySlots(1)
        await slots.acquire(0)
        order: list[str] = []
        gates = {name: asyncio.Event() for name in ("a", "b", "c")}

        async def holder(name: str) -> None:
            await slots.acquire(0)
            order.append(name)
            await gates[name].wait()
            slots.release()

        tasks = [asyncio.create_task(holder(name)) for name in ("a", "b", "c")]
        await _wait_until(lambda: slots.waiting == 3)

        slots.release()
        await _wait_until(lambda: order == ["a"])
        gates["a"].set()
        await _wait_until(lambda: order == ["a", "b"])
        gates["b"].set()
        await _wait_until(lambda: order == ["a", "b", "c"])
        gates["c"].set()
        await asyncio.gather(*tasks)
        assert slots.in_use == 0

    asyncio.run(scenario())


def test_cancelled_waiter_leaves_queue_without_leaking_slot():
    async def scenario():
        slots = gateway.PrioritySlots(1)
        await slots.acquire(0)

        async def waiter() -> None:
            await slots.acquire(0)
            slots.release()

        waiting = asyncio.create_task(waiter())
        await _wait_until(lambda: slots.waiting == 1)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        assert slots.waiting == 0
        assert slots.in_use == 1

        slots.release()
        assert slots.in_use == 0

        await slots.acquire(0)
        assert slots.in_use == 1

        granted = asyncio.create_task(waiter())
        await _wait_until(lambda: slots.waiting == 1)
        slots.release()
        granted.cancel()
        with pytest.raises(asyncio.CancelledError):
            await granted
        assert slots.in_use == 0
        assert slots.waiting == 0

    asyncio.run(scenario())


def test_gateway_stream_slot_prefers_premium(tmp_path, monkeypatch):
    async def scenario():
        engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'slots.db'}")
        Session = async_sessionmaker(engine, expire_on_commit=False)
        await prepare(engine)
        async with Session() as db:
            free_a = await add_user(db, plan="free")
            free_b = await add_user(db, plan="free")
            premium = await add_user(db, plan="premium")

        principals = {
            "free-1": gateway.Principal(user_id=free_a.id, role=free_a.role, plan="free"),
            "free-2": gateway.Principal(user_id=free_b.id, role=free_b.role, plan="free"),
            "premium-1": gateway.Principal(
                user_id=premium.id, role=premium.role, plan="premium"
            ),
        }

        gate = asyncio.Event()
        entered: list[str] = []

        def fake_stream(payload, meta, invocation=None):
            meta["content_type"] = "text/event-stream"
            tag = payload["messages"][0]["content"]

            async def gen():
                entered.append(tag)
                if tag == "free-1":
                    await gate.wait()
                yield b'data: {"choices":[{"delta":{"content":"x"}}]}\n\n'
                yield b'data: {"choices":[],"usage":{"total_tokens":10}}\n\n'
                yield b"data: [DONE]\n\n"

            return gen()

        monkeypatch.setattr(providers, "chat_completion_stream", fake_stream)
        monkeypatch.setattr(ai_settings(), "max_concurrency", 1)
        monkeypatch.setattr(ai_settings(), "rate_limit_per_minute", 100)
        monkeypatch.setattr(gateway, "_slots", None)

        async def request(tag: str) -> None:
            async with Session() as db:
                response = await gateway.handle_chat(
                    db,
                    principals[tag],
                    {"messages": [{"role": "user", "content": tag}], "stream": True},
                    f"req-{tag}",
                )
                await _collect(response)

        first = asyncio.create_task(request("free-1"))
        await _wait_until(lambda: gateway._slots is not None and gateway._slots.in_use == 1)
        second = asyncio.create_task(request("free-2"))
        await _wait_until(lambda: gateway._slots.waiting == 1)
        third = asyncio.create_task(request("premium-1"))
        await _wait_until(lambda: gateway._slots.waiting == 2)

        gate.set()
        await asyncio.gather(first, second, third)
        assert entered == ["free-1", "premium-1", "free-2"]
        assert gateway._slots.in_use == 0
        assert gateway._slots.waiting == 0
        await engine.dispose()

    asyncio.run(scenario())
