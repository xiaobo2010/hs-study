import asyncio

from app.ai import providers
from app.services.coach_context_cache import ContextCache, context_key
from tests.conftest import auth_headers
from tests.test_coach_chat import create_session, make_fake_stream, parse_data_frames, stream_chat
from tests.test_coach_tools import completion, fake_completions


def test_cache_isolation_revision_ttl_and_bound(monkeypatch):
    async def check():
        cache = ContextCache(ttl=10, max_entries=2)
        first = context_key(1, 1, "model-a", {"messages": [1], "retrievalRevision": "a"})
        assert first != context_key(2, 1, "model-a", {"messages": [1], "retrievalRevision": "a"})
        assert first != context_key(1, 2, "model-a", {"messages": [1], "retrievalRevision": "a"})
        assert first != context_key(1, 1, "model-b", {"messages": [1], "retrievalRevision": "a"})
        assert first != context_key(1, 1, "model-a", {"messages": [], "retrievalRevision": "a"})
        assert first != context_key(1, 1, "model-a", {"messages": [1], "retrievalRevision": "b"})
        await cache.put(first, {"prefix": [{"content": "private"}]})
        value = await cache.get(first)
        value["prefix"][0]["content"] = "changed"
        assert (await cache.get(first))["prefix"][0]["content"] == "private"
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
        await cache.put("key", {"prefix": [{"content": "context"}]})
        assert (await cache.get("key"))["prefix"][0]["content"] == "context"
    asyncio.run(check())


def test_retry_hits_cache_message_delete_invalidates(client, monkeypatch):
    from app.services import coach_context_cache
    monkeypatch.setattr(coach_context_cache, "_cache", ContextCache())
    monkeypatch.setattr(providers, "chat_completion_stream", make_fake_stream([]))
    fake_completions(monkeypatch, [completion()] * 3)
    session = create_session(client)
    first = parse_data_frames(stream_chat(client, session["id"], {"content": "问题", "useMemory": False}))[0]
    assert first["contextCache"] == {"hit": False}
    second = parse_data_frames(stream_chat(client, session["id"], {"useMemory": False}))[0]
    assert second["contextCache"] == {"hit": True}
    assert client.delete(f"/api/v1/coach/messages/{first['assistantMessageId']}", headers=auth_headers()).status_code == 204
    third = parse_data_frames(stream_chat(client, session["id"], {"useMemory": False}))[0]
    assert third["contextCache"] == {"hit": False}


def test_memory_and_reference_change_invalidate_context_revision(client):
    from sqlalchemy import select
    from app.db.engine import SessionLocal
    from app.models import User, MemoryItem
    from app.models.reference import ReferenceDocument
    from app.routers.coach import _context_revision
    session = create_session(client)
    async def check():
        async with SessionLocal() as db:
            user = (await db.scalars(select(User))).one()
            first = await _context_revision(db, user.id, session["id"], True)
            memory = MemoryItem(user_id=user.id, title="偏好", content="提示", kind="personal")
            db.add(memory)
            await db.commit()
            second = await _context_revision(db, user.id, session["id"], True)
            assert first != second
            reference = ReferenceDocument(source_key="a", batch_id="a", subject="math", title="函数",
                source_url="https://example.invalid", content="x", content_hash="a", status="active")
            db.add(reference)
            await db.commit()
            third = await _context_revision(db, user.id, session["id"], True)
            assert second != third
            reference.status = "removed"
            await db.commit()
            fourth = await _context_revision(db, user.id, session["id"], True)
            assert third != fourth
            if hasattr(reference, "version"):
                reference.version += 1
                await db.commit()
                fifth = await _context_revision(db, user.id, session["id"], True)
                assert fifth != fourth
    asyncio.run(check())
