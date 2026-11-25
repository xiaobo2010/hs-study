import asyncio
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.responses import JSONResponse

pytestmark = pytest.mark.skipif(not os.environ.get("PG_TEST_URL"), reason="PG_TEST_URL not set")

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PG_TEST_URL = os.environ.get("PG_TEST_URL", "")
DIM = 1024
MODEL = "BAAI/bge-m3"


def vec(angle: float) -> list[float]:
    import math

    return [math.cos(angle), math.sin(angle)] + [0.0] * (DIM - 2)


def tag() -> str:
    return uuid.uuid4().hex[:12]


@pytest.fixture(scope="module")
def pg_engine():
    from sqlalchemy import pool
    from sqlalchemy.ext.asyncio import create_async_engine

    env = {**os.environ, "DATABASE_URL": PG_TEST_URL}
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"alembic failed:\n{result.stdout}\n{result.stderr}"

    engine = create_async_engine(PG_TEST_URL, poolclass=pool.NullPool)
    statements: list[str] = []

    from sqlalchemy import event

    def _record(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", _record)
    yield engine, statements
    asyncio.run(engine.dispose())


@pytest.fixture()
def session_factory(pg_engine):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    engine, _statements = pg_engine
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture()
def pg_statements(pg_engine):
    return pg_engine[1]


async def create_user(session_factory, name: str):
    from app.models import User

    async with session_factory() as db:
        user = User(
            authentik_uid=f"uid-pg-{name}-{tag()}",
            username=name,
            role="student",
            plan="free",
        )
        db.add(user)
        await db.commit()
        return user.id


async def seed_user_with_items(session_factory, name: str, vectors: list[list[float]]):
    from app.models import MemoryChunk, MemoryItem, User

    async with session_factory() as db:
        user = User(
            authentik_uid=f"uid-pg-{name}-{tag()}",
            username=name,
            role="student",
            plan="free",
        )
        db.add(user)
        await db.flush()
        ids = []
        for index, vector in enumerate(vectors):
            item = MemoryItem(
                user_id=user.id,
                kind="personal",
                title=f"{name}-{index}",
                content=f"内容 {name} {index}",
                status="active",
                content_hash=f"h-{name}-{index}",
                latest_revision=1,
                active_revision=1,
                embedding_model=MODEL,
            )
            db.add(item)
            await db.flush()
            db.add(
                MemoryChunk(
                    memory_id=item.id,
                    user_id=user.id,
                    revision=1,
                    chunk_index=0,
                    content=f"chunk-{name}-{index}",
                    token_count=8,
                    content_hash=f"ch-{name}-{index}",
                    embedding=vector,
                    embedding_model=MODEL,
                )
            )
            ids.append(item.id)
        await db.commit()
        return user.id, ids


def test_pg_graph_reads_vectors_and_builds_edges(session_factory):
    from app.services.memory_graph import build_memory_graph

    async def seed():
        owner_id, ids = await seed_user_with_items(
            session_factory, "graph-owner", [vec(0.0), vec(0.0), vec(1.5707963267948966)]
        )
        await seed_user_with_items(session_factory, "graph-other", [vec(0.0)])
        return owner_id, ids

    owner_id, ids = asyncio.run(seed())

    async def run():
        async with session_factory() as db:
            return await build_memory_graph(db, owner_id, min_similarity=0.65, neighbors=3)

    body = asyncio.run(run())
    assert body["embedding_model"] == MODEL
    assert body["total"] == 3
    assert {node["id"] for node in body["nodes"]} == set(ids)
    assert all(node["indexed"] for node in body["nodes"])
    assert body["edges"] == [
        {"source": min(ids[0], ids[1]), "target": max(ids[0], ids[1]), "similarity": 1.0}
    ]


def test_pg_create_last_slot_is_serialized(session_factory, pg_statements, monkeypatch):
    from app.core.deps import CurrentUser
    from app.routers import memory as memory_router
    from app.schemas.memory import MemoryCreate
    from sqlalchemy import func, select

    from app.models import MemoryItem

    monkeypatch.setattr(memory_router, "limit_for", lambda plan: 1)
    user_id = asyncio.run(create_user(session_factory, "quota-create"))

    async def attempt(index: int):
        user = CurrentUser(
            id=user_id,
            authentik_uid=f"uid-quota-{index}",
            username=f"quota-{index}",
            email=None,
            name=None,
            role="student",
            groups=["study-users"],
            plan="free",
        )
        async with session_factory() as db:
            return await memory_router.create_memory(
                MemoryCreate(kind="personal", title=f"并发{index}", content=f"内容{index}"),
                user=user,
                db=db,
            )

    async def scenario():
        return await asyncio.wait_for(
            asyncio.gather(attempt(0), attempt(1)), timeout=60
        )

    pg_statements.clear()
    results = asyncio.run(scenario())
    created = [item for item in results if not isinstance(item, JSONResponse)]
    blocked = [item for item in results if isinstance(item, JSONResponse)]
    assert len(created) == 1
    assert len(blocked) == 1
    assert blocked[0].status_code == 409
    assert any("FOR UPDATE" in statement for statement in pg_statements)

    async def count():
        async with session_factory() as db:
            return int(
                await db.scalar(
                    select(func.count())
                    .select_from(MemoryItem)
                    .where(MemoryItem.user_id == user_id)
                )
                or 0
            )

    assert asyncio.run(count()) == 1


def test_pg_source_upsert_is_serialized(session_factory, pg_statements):
    from sqlalchemy import func, select

    from app.core.deps import CurrentUser
    from app.models import MemoryItem
    from app.services.memory_sync import upsert_source_memory

    user_id = asyncio.run(create_user(session_factory, "quota-upsert"))
    source_id = f"pg-sync-{tag()}"

    async def attempt(index: int):
        user = CurrentUser(
            id=user_id,
            authentik_uid=f"uid-upsert-{index}",
            username=f"upsert-{index}",
            email=None,
            name=None,
            role="student",
            groups=["study-users"],
            plan="free",
        )
        async with session_factory() as db:
            item = await upsert_source_memory(
                db,
                user,
                kind="personal",
                subject=None,
                source_type="pg_test",
                source_id=source_id,
                title=f"同步{index}",
                content=f"同步内容{index}",
                metadata=None,
            )
            await db.commit()
            return item.id, item.latest_revision

    async def scenario():
        return await asyncio.wait_for(
            asyncio.gather(attempt(0), attempt(1)), timeout=60
        )

    pg_statements.clear()
    rows = asyncio.run(scenario())
    assert any("FOR UPDATE" in statement for statement in pg_statements)
    assert len({memory_id for memory_id, _revision in rows}) == 1

    async def read():
        async with session_factory() as db:
            count = int(
                await db.scalar(
                    select(func.count())
                    .select_from(MemoryItem)
                    .where(MemoryItem.user_id == user_id)
                )
                or 0
            )
            items = (
                await db.scalars(
                    select(MemoryItem).where(MemoryItem.user_id == user_id)
                )
            ).all()
            return count, [(item.id, item.latest_revision) for item in items]

    count, items = asyncio.run(read())
    assert count == 1
    assert [memory_id for memory_id, _revision in items] == [rows[0][0]]
    assert [revision for _memory_id, revision in items] == [2]
    assert sorted(revision for _memory_id, revision in rows) == [1, 2]


def test_pg_source_upsert_last_slot_is_serialized(session_factory, pg_statements, monkeypatch):
    from fastapi import HTTPException
    from sqlalchemy import func, select

    from app.core.deps import CurrentUser
    from app.models import MemoryItem
    from app.services import memory_sync

    monkeypatch.setattr(memory_sync, "limit_for", lambda plan: 1)
    user_id = asyncio.run(create_user(session_factory, "quota-upsert-limit"))
    batch = tag()

    async def attempt(index: int):
        user = CurrentUser(
            id=user_id,
            authentik_uid=f"uid-upsert-limit-{index}",
            username=f"upsert-limit-{index}",
            email=None,
            name=None,
            role="student",
            groups=["study-users"],
            plan="free",
        )
        async with session_factory() as db:
            item = await memory_sync.upsert_source_memory(
                db,
                user,
                kind="personal",
                subject=None,
                source_type="pg_test",
                source_id=f"{batch}-{index}",
                title=f"限额{index}",
                content=f"限额内容{index}",
                metadata=None,
            )
            await db.commit()
            return item.id

    async def scenario():
        return await asyncio.wait_for(
            asyncio.gather(attempt(0), attempt(1), return_exceptions=True), timeout=60
        )

    pg_statements.clear()
    results = asyncio.run(scenario())
    created = [result for result in results if isinstance(result, int)]
    blocked = [result for result in results if isinstance(result, HTTPException)]
    assert len(created) == 1, [repr(result) for result in results]
    assert len(blocked) == 1, [repr(result) for result in results]
    assert blocked[0].status_code == 409
    assert any("FOR UPDATE" in statement for statement in pg_statements)

    async def count():
        async with session_factory() as db:
            return int(
                await db.scalar(
                    select(func.count())
                    .select_from(MemoryItem)
                    .where(MemoryItem.user_id == user_id)
                )
                or 0
            )

    assert asyncio.run(count()) == 1
