import asyncio
from datetime import datetime, timezone

from sqlalchemy import select

from app.ai import providers
from app.db.engine import SessionLocal
from app.models import MemoryItem, User
from app.models.writing import WritingVersion, WritingWork
from app.routers import coach as coach_module
from app.routers.coach import (
    CONTEXT_BLOCK_HEADER,
    COACH_SYSTEM_PROMPT,
    MEMORY_BLOCK_HEADER,
)
from app.services.coach_context_cache import ContextCache, context_key, memory_key
from tests.conftest import auth_headers
from tests.test_coach_chat import (
    context_message_payload,
    create_session,
    make_fake_stream,
    parse_data_frames,
    stream_chat,
)


def stream_chat_as(client, session_id, body, headers):
    with client.stream(
        "POST", f"/api/v1/coach/sessions/{session_id}/chat", headers=headers, json=body
    ) as response:
        assert response.status_code == 200, response.text
        raw = b"".join(response.iter_bytes())
    return raw.decode("utf-8")


def create_session_as(client, headers, **body):
    response = client.post("/api/v1/coach/sessions", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def run(coro):
    return asyncio.run(coro)


def seed_work(text="第一版正文"):
    async def inner():
        async with SessionLocal() as db:
            user = (await db.scalars(select(User))).one()
            work = WritingWork(
                user_id=user.id, subject="chinese", work_type="composition", title="以边界为题"
            )
            db.add(work)
            await db.flush()
            db.add(WritingVersion(work_id=work.id, version_no=1, text=text))
            await db.commit()
            return work.id
    return run(inner())


def add_version(work_id, text):
    async def inner():
        async with SessionLocal() as db:
            db.add(WritingVersion(work_id=work_id, version_no=2, text=text))
            await db.commit()
    run(inner())


def seed_memory(title="学习偏好", content="用户习惯用数形结合方法。", content_hash="hash-1"):
    async def inner():
        async with SessionLocal() as db:
            user = (await db.scalars(select(User))).one()
            item = MemoryItem(
                user_id=user.id, kind="personal", title=title, content=content,
                content_hash=content_hash, latest_revision=1, active_revision=1, status="active",
            )
            db.add(item)
            await db.commit()
            return item.id
    return run(inner())


def prompt_message(messages, marker):
    return next(message for message in messages if marker in str(message.get("content") or ""))


def test_context_key_separates_user_session_model_and_layer():
    async def check():
        cache = ContextCache(ttl=10, max_entries=2)
        first = context_key(1, 1, "model-a", {"contextHash": None})
        assert first != context_key(2, 1, "model-a", {"contextHash": None})
        assert first != context_key(1, 2, "model-a", {"contextHash": None})
        assert first != context_key(1, 1, "model-b", {"contextHash": None})
        assert first != context_key(1, 1, "model-a", {"contextHash": "x"})
        assert first != context_key(1, 1, "model-a", {"contextHash": None, "library": [1]})
        assert first != memory_key(1, 1, {"query": "a"})
        assert memory_key(1, 1, {"query": "a"}) != memory_key(1, 1, {"query": "b"})
        await cache.put(first, {"messages": [{"content": "private"}]})
        assert await cache.get(context_key(2, 1, "model-a", {"contextHash": None})) is None
        value = await cache.get(first)
        value["messages"][0]["content"] = "changed"
        assert (await cache.get(first))["messages"][0]["content"] == "private"
        await cache.put("second", {})
        await cache.put("third", {})
        assert await cache.get(first) is None
        cache.entries["third"] = (0, {})
        assert await cache.get("third") is None
    asyncio.run(check())


def test_redis_failure_uses_application_context_memory():
    class BrokenRedis:
        async def get(self, key):
            raise RuntimeError("offline")
        async def setex(self, *args):
            raise RuntimeError("offline")
    async def check():
        cache = ContextCache(redis=BrokenRedis())
        await cache.put("key", {"messages": [{"content": "context"}]})
        assert (await cache.get("key"))["messages"][0]["content"] == "context"
    asyncio.run(check())


def test_static_segment_reused_across_history_growth(client, monkeypatch):
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    session = create_session(client)
    body = {"useMemory": False}

    first = parse_data_frames(
        stream_chat(client, session["id"], {**body, "content": "第一问"})
    )[0]
    assert first["contextCache"] == {"hit": False}
    second = parse_data_frames(
        stream_chat(client, session["id"], {**body, "content": "第二问"})
    )[0]
    assert second["contextCache"] == {"hit": True}

    response = client.delete(
        f"/api/v1/coach/messages/{second['assistantMessageId']}", headers=auth_headers()
    )
    assert response.status_code == 204
    third = parse_data_frames(
        stream_chat(client, session["id"], {**body, "content": None})
    )[0]
    assert third["contextCache"] == {"hit": True}
    assert [message["role"] for message in captured[-1]["messages"]].count("assistant") == 1


def test_prompt_layers_order_and_current_message_appended_once(client, monkeypatch):
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    session = create_session(client)
    work_id = seed_work()
    ref = {"contextRef": {"kind": "composition_work", "id": work_id}}
    stream_chat(client, session["id"], {"content": "第一问", "useMemory": False, **ref})
    frames = parse_data_frames(
        stream_chat(client, session["id"], {"content": "第二问", "useMemory": False, **ref})
    )
    assert frames[0]["contextCache"] == {"hit": True}

    messages = captured[-1]["messages"]
    assert messages[0]["role"] == "system"
    assert messages[0]["content"].startswith(COACH_SYSTEM_PROMPT)
    context_index = next(
        index for index, message in enumerate(messages)
        if CONTEXT_BLOCK_HEADER in str(message.get("content") or "")
    )
    question_index = next(
        index for index, message in enumerate(messages) if message.get("content") == "第一问"
    )
    assert context_index < question_index
    assert messages[-1]["role"] == "user"
    assert messages[-1]["content"] == "第二问"
    assert sum(1 for message in messages if message.get("content") == "第二问") == 1
    assert [message["role"] for message in messages].count("system") == 1


def test_query_dependent_memory_layer_is_cached_per_query(client, monkeypatch):
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    session = create_session(client)
    memory_id = seed_memory()
    calls = []

    async def fake_search(db, user_id, query, filters=None, top_k=5):
        calls.append({"query": query, "top_k": top_k})
        item = await db.get(MemoryItem, memory_id)
        return {"results": [{"memory_id": item.id, "snippet": item.content}],
                "meta": {"degraded": False}}

    monkeypatch.setattr(coach_module, "search_memory_context", fake_search)

    first = parse_data_frames(
        stream_chat(client, session["id"], {"content": "甲问题"})
    )[0]
    assert first["memoryUsed"] is True and first["memoryCount"] == 1
    assert len(calls) == 1 and calls[0]["query"] == "甲问题" and calls[0]["top_k"] == 3
    messages = captured[-1]["messages"]
    assert MEMORY_BLOCK_HEADER in messages[-2]["content"]
    assert messages[-1]["content"] == "甲问题"
    assert sum(1 for message in messages if MEMORY_BLOCK_HEADER in str(message.get("content"))) == 1

    repeated = parse_data_frames(
        stream_chat(client, session["id"], {"content": "甲问题"})
    )[0]
    assert repeated["memoryUsed"] is True and repeated["memoryCount"] == 1
    assert len(calls) == 1
    assert MEMORY_BLOCK_HEADER in captured[-1]["messages"][-2]["content"]

    changed = parse_data_frames(
        stream_chat(client, session["id"], {"content": "乙问题"})
    )[0]
    assert changed["memoryUsed"] is True
    assert len(calls) == 2 and calls[1]["query"] == "乙问题"
    block = prompt_message(captured[-1]["messages"], MEMORY_BLOCK_HEADER)
    assert "用户习惯用数形结合方法。" in block["content"]


def test_memory_content_change_invalidates_memory_layer(client, monkeypatch):
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    session = create_session(client)
    memory_id = seed_memory()
    calls = []

    async def fake_search(db, user_id, query, filters=None, top_k=5):
        calls.append(query)
        item = await db.get(MemoryItem, memory_id)
        return {"results": [{"memory_id": item.id, "snippet": item.content}],
                "meta": {"degraded": False}}

    monkeypatch.setattr(coach_module, "search_memory_context", fake_search)
    stream_chat(client, session["id"], {"content": "记忆问题"})
    assert len(calls) == 1
    assert "用户习惯用数形结合方法。" in prompt_message(
        captured[-1]["messages"], MEMORY_BLOCK_HEADER
    )["content"]

    async def update():
        async with SessionLocal() as db:
            item = await db.get(MemoryItem, memory_id)
            item.content = "现在习惯先列式再画图。"
            item.content_hash = "hash-2"
            item.latest_revision = 2
            await db.commit()

    run(update())
    stream_chat(client, session["id"], {"content": None})
    assert len(calls) == 2
    content = prompt_message(captured[-1]["messages"], MEMORY_BLOCK_HEADER)["content"]
    assert "现在习惯先列式再画图。" in content
    assert "用户习惯用数形结合方法。" not in content


def test_static_layer_invalidated_by_context_content_and_prompt_version(client, monkeypatch):
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    session = create_session(client)
    work_id = seed_work()
    body = {"useMemory": False, "contextRef": {"kind": "composition_work", "id": work_id}}

    first = parse_data_frames(
        stream_chat(client, session["id"], {**body, "content": "看结构"})
    )[0]
    assert first["contextCache"] == {"hit": False}
    second = parse_data_frames(
        stream_chat(client, session["id"], {**body, "content": None})
    )[0]
    assert second["contextCache"] == {"hit": True}
    assert "第一版正文" in context_message_payload(captured[-1])["content"]

    add_version(work_id, "第二版正文")
    third = parse_data_frames(
        stream_chat(client, session["id"], {**body, "content": None})
    )[0]
    assert third["contextCache"] == {"hit": False}
    assert "第二版正文" in context_message_payload(captured[-1])["content"]

    monkeypatch.setattr(coach_module, "COACH_PROMPT_VERSION", "coach-v2")
    fourth = parse_data_frames(
        stream_chat(client, session["id"], {**body, "content": None})
    )[0]
    assert fourth["contextCache"] == {"hit": False}


def test_static_layer_not_shared_across_users(client, monkeypatch):
    captured = []
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream(captured))
    other = {
        "X-Authentik-Uid": "uid-other",
        "X-Authentik-Username": "other",
        "X-Authentik-Email": "other@example.com",
        "X-Authentik-Name": "Other",
        "X-Authentik-Groups": "study-users",
    }
    session = create_session(client)
    first = parse_data_frames(
        stream_chat(client, session["id"], {"content": "同一句话", "useMemory": False})
    )[0]
    assert first["contextCache"] == {"hit": False}

    other_session = create_session_as(client, other)
    other_frames = parse_data_frames(stream_chat_as(
        client, other_session["id"], {"content": "同一句话", "useMemory": False}, other
    ))
    assert other_frames[0]["contextCache"] == {"hit": False}
    assert [message["role"] for message in captured[-1]["messages"]] == ["system", "user"]
    assert captured[-1]["messages"][-1]["content"] == "同一句话"


def test_memory_and_reference_change_invalidate_context_revision(client):
    from app.models.reference import ReferenceDocument

    session = create_session(client)

    async def check():
        async with SessionLocal() as db:
            user = (await db.scalars(select(User))).one()
            first = await coach_module._context_revision(db, user.id, True)
            memory = MemoryItem(user_id=user.id, title="偏好", content="提示", kind="personal")
            db.add(memory)
            await db.commit()
            second = await coach_module._context_revision(db, user.id, True)
            assert first != second

            memory.updated_at = datetime(2020, 1, 1, tzinfo=timezone.utc)
            await db.commit()
            assert await coach_module._context_revision(db, user.id, True) == second

            reference = ReferenceDocument(
                source_key="a", batch_id="a", subject="math", title="函数",
                source_url="https://example.invalid", content="x", content_hash="a", status="active",
            )
            db.add(reference)
            await db.commit()
            third = await coach_module._context_revision(db, user.id, True)
            assert second != third
            reference.status = "removed"
            await db.commit()
            fourth = await coach_module._context_revision(db, user.id, True)
            assert third != fourth
            if hasattr(reference, "version"):
                reference.version += 1
                await db.commit()
                fifth = await coach_module._context_revision(db, user.id, True)
                assert fifth != fourth
            skipped = await coach_module._context_revision(db, user.id, False)
            assert skipped["memories"] == []

    asyncio.run(check())
