import asyncio
import hashlib

import pytest
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from tests._ai_db import add_user, make_session, prepare

from app.models.memory import (
    ALLOWED_METADATA_KEYS,
    MEMORY_KINDS,
    MEMORY_STATUSES,
    MemoryChunk,
    MemoryItem,
    sanitize_metadata,
)


def run(coro):
    return asyncio.run(coro)


async def _make_item(db, user_id: int, **overrides) -> MemoryItem:
    values = {
        "user_id": user_id,
        "kind": "personal",
        "title": "学习偏好",
        "content": "用户喜欢在早晨背单词。",
        "status": "pending",
        "latest_revision": 1,
        "content_hash": hashlib.sha256(b"x").hexdigest(),
    }
    values.update(overrides)
    item = MemoryItem(**values)
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item


def test_memory_item_roundtrip_with_metadata_column():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            item = await _make_item(
                db,
                user.id,
                kind="writing_material",
                subject="chinese",
                meta={"themes": ["豁达"], "verification": "unverified"},
                source_type="writing_material",
                source_id="10",
                status="active",
                active_revision=1,
                embedding_model="BAAI/bge-m3",
            )
            assert item.status in MEMORY_STATUSES
            assert item.kind in MEMORY_KINDS
        async with Session() as db:
            loaded = (await db.scalars(select(MemoryItem))).all()
            assert len(loaded) == 1
            assert loaded[0].meta == {"themes": ["豁达"], "verification": "unverified"}
            assert loaded[0].subject == "chinese"
            assert loaded[0].active_revision == 1
            assert loaded[0].created_at is not None
            assert loaded[0].updated_at is not None
        await engine.dispose()

    run(scenario())


def test_memory_chunk_embedding_json_roundtrip_and_constraints():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            item = await _make_item(db, user.id)
            vector = [0.25] * 1024
            chunk = MemoryChunk(
                memory_id=item.id,
                user_id=user.id,
                revision=1,
                chunk_index=0,
                content="用户喜欢在早晨背单词。",
                token_count=11,
                content_hash=hashlib.sha256("用户喜欢在早晨背单词。".encode()).hexdigest(),
                embedding=vector,
                embedding_model="BAAI/bge-m3",
            )
            db.add(chunk)
            await db.commit()
        async with Session() as db:
            loaded = (await db.scalars(select(MemoryChunk))).all()
            assert len(loaded) == 1
            embedding = loaded[0].embedding
            assert isinstance(embedding, list)
            assert len(embedding) == 1024
            assert embedding[0] == pytest.approx(0.25)
            assert loaded[0].token_count == 11
        await engine.dispose()

    run(scenario())


def test_memory_chunk_unique_constraint():
    async def scenario():
        engine, Session = make_session()
        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            item = await _make_item(db, user.id)
            db.add(
                MemoryChunk(
                    memory_id=item.id,
                    user_id=user.id,
                    revision=1,
                    chunk_index=0,
                    content="c",
                    token_count=1,
                    content_hash="h",
                )
            )
            await db.commit()
        async with Session() as db:
            db.add(
                MemoryChunk(
                    memory_id=item.id,
                    user_id=user.id,
                    revision=1,
                    chunk_index=0,
                    content="c",
                    token_count=1,
                    content_hash="h",
                )
            )
            with pytest.raises(IntegrityError):
                await db.commit()
        await engine.dispose()

    run(scenario())


def test_delete_memory_cascades_chunks():
    async def scenario():
        from sqlalchemy import event

        engine, Session = make_session()

        @event.listens_for(engine.sync_engine, "connect")
        def _enable_sqlite_fk(dbapi_conn, _record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys = ON")
            cursor.close()

        await prepare(engine)
        async with Session() as db:
            user = await add_user(db)
            item = await _make_item(db, user.id)
            for index in range(3):
                db.add(
                    MemoryChunk(
                        memory_id=item.id,
                        user_id=user.id,
                        revision=1,
                        chunk_index=index,
                        content=f"chunk-{index}",
                        token_count=7,
                        content_hash=f"hash-{index}",
                    )
                )
            await db.commit()
        async with Session() as db:
            await db.execute(delete(MemoryItem).where(MemoryItem.id == item.id))
            await db.commit()
            remaining = (await db.scalars(select(MemoryChunk))).all()
            assert remaining == []
        await engine.dispose()

    run(scenario())


def test_sanitize_metadata_whitelist():
    assert sanitize_metadata(None) is None
    assert sanitize_metadata({"topic": "数学"}) == {"topic": "数学"}
    with pytest.raises(ValueError):
        sanitize_metadata({"secret_key": "x"})
    assert "secret_key" not in ALLOWED_METADATA_KEYS
    with pytest.raises(ValueError):
        sanitize_metadata("not-a-dict")
