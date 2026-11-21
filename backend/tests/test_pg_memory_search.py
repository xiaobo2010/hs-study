import asyncio
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("PG_TEST_URL"), reason="PG_TEST_URL not set")

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PG_TEST_URL = os.environ.get("PG_TEST_URL", "")
DIM = 1024
MODEL = "BAAI/bge-m3"


def vec(angle: float) -> list[float]:
    return [math.cos(angle), math.sin(angle)] + [0.0] * (DIM - 2)


class FakeSearchClient:
    def __init__(self, query_vector: list[float]):
        self.query_vector = query_vector
        self.embed_calls = 0
        self.rerank_calls = 0

    async def embed_texts(self, texts):
        self.embed_calls += 1
        return [self.query_vector]

    async def rerank(self, query, documents, top_n=5):
        self.rerank_calls += 1
        return [(index, 1.0 - index * 0.1) for index in range(min(top_n, len(documents)))]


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

    async def cleanup() -> None:
        async with engine.begin() as conn:
            await conn.exec_driver_sql("DROP SCHEMA public CASCADE")
            await conn.exec_driver_sql("CREATE SCHEMA public")
        await engine.dispose()

    asyncio.run(cleanup())


async def seed_user_with_items(
    session_factory, tag: str, vectors: list[list[float]], *, subject=None, kind="personal", model=MODEL
) -> tuple[int, list[int]]:
    from app.models import MemoryChunk, MemoryItem, User

    async with session_factory() as db:
        user = User(authentik_uid=f"uid-{tag}", username=tag, role="student", plan="free")
        db.add(user)
        await db.flush()
        ids = []
        for index, vector in enumerate(vectors):
            item = MemoryItem(
                user_id=user.id,
                kind=kind,
                subject=subject,
                title=f"记忆{index} {tag}",
                content=f"内容{index} {tag}",
                status="active",
                content_hash=f"h-{tag}-{index}",
                latest_revision=1,
                active_revision=1,
                embedding_model=model,
            )
            db.add(item)
            await db.flush()
            db.add(
                MemoryChunk(
                    memory_id=item.id,
                    user_id=user.id,
                    revision=1,
                    chunk_index=0,
                    content=f"chunk-{tag}-{index}",
                    token_count=8,
                    content_hash=f"ch-{tag}-{index}",
                    embedding=vector,
                    embedding_model=model,
                )
            )
            ids.append(item.id)
        await db.commit()
        return user.id, ids


def run_search(session_factory, memory_retrieval, user_id: int, filters=None, top_k: int = 5):
    async def scenario() -> dict:
        async with session_factory() as db:
            return await memory_retrieval.search_memory(db, user_id, "查询", filters, top_k)

    return asyncio.run(scenario())


def test_pg_search_pushes_down_cosine_and_orders_correctly(pg_engine, monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.services import memory_retrieval

    engine, statements = pg_engine
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def seed():
        user_a, ids_a = await seed_user_with_items(
            session_factory, "cos-a", [vec(0.1), vec(0.2), vec(0.3)]
        )
        user_b, _ids_b = await seed_user_with_items(session_factory, "cos-b", [vec(0.05)])
        return user_a, ids_a, user_b

    user_a, ids_a, _user_b = asyncio.run(seed())

    fake = FakeSearchClient([1.0] + [0.0] * (DIM - 1))
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)

    statements.clear()
    result = run_search(session_factory, memory_retrieval, user_a)

    # 余弦下推确实发生在数据库侧：SQL 含 pgvector <=> 算子与显式 vector 转型参数
    pushdown = [stmt for stmt in statements if "<=>" in stmt]
    assert pushdown, "expected pgvector cosine pushdown in executed SQL"
    import re as _re

    assert _re.search(r"CAST\(\$\d+ AS vector\)", pushdown[0]), pushdown[0]
    assert "LIMIT" in pushdown[0]
    # 过滤与 SQLite 路径完全一致：用户隔离 + active revision + 同模型
    assert "memory_chunks.user_id" in pushdown[0]
    assert "memory_chunks.revision = memory_items.active_revision" in pushdown[0]
    assert "memory_chunks.embedding_model" in pushdown[0]

    assert fake.embed_calls == 1
    assert fake.rerank_calls == 1
    assert result["meta"]["degraded"] is False
    assert result["meta"]["candidates"] == 3

    # 只命中本人条目，且按 cosine 距离升序；分数口径与内存路径一致
    assert [row["memory_id"] for row in result["results"]] == ids_a
    for row, angle in zip(result["results"], (0.1, 0.2, 0.3)):
        assert row["dense_score"] == pytest.approx(math.cos(angle))
    assert set(row["memory_id"] for row in result["results"]) == set(ids_a)


def test_pg_search_dense_limit_and_candidate_cap(pg_engine, monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.services import memory_retrieval

    engine, _statements = pg_engine
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    vectors = [vec(0.005 * (index + 1)) for index in range(60)]
    user_id, ids = asyncio.run(seed_user_with_items(session_factory, "limit-a", vectors))

    fake = FakeSearchClient([1.0] + [0.0] * (DIM - 1))
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)

    result = run_search(session_factory, memory_retrieval, user_id, top_k=10)

    # Dense 阶段 SQL LIMIT Top 40 → 条目去重后精排候选封顶 RERANK_CANDIDATES=20
    assert result["meta"]["candidates"] == 20
    assert [row["memory_id"] for row in result["results"]] == ids[:10]
    for row, index in zip(result["results"], range(10)):
        assert row["dense_score"] == pytest.approx(math.cos(0.005 * (index + 1)), rel=1e-5)


def test_pg_search_empty_corpus_skips_provider_calls(pg_engine, monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.models import User
    from app.services import memory_retrieval

    engine, _statements = pg_engine
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def create_user() -> int:
        async with session_factory() as db:
            user = User(authentik_uid="uid-pg-empty", username="empty", role="student", plan="free")
            db.add(user)
            await db.commit()
            return user.id

    user_id = asyncio.run(create_user())

    fake = FakeSearchClient([1.0] + [0.0] * (DIM - 1))
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)

    result = run_search(session_factory, memory_retrieval, user_id)
    assert result["results"] == []
    assert result["meta"]["candidates"] == 0
    # 空语料短路：不外呼 embed/rerank
    assert fake.embed_calls == 0
    assert fake.rerank_calls == 0


def test_pg_search_filters_model_and_pending_revision(pg_engine, monkeypatch):
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.models import MemoryChunk, MemoryItem, User
    from app.services import memory_retrieval

    engine, _statements = pg_engine
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def seed() -> tuple[int, list[int]]:
        async with session_factory() as db:
            user = User(authentik_uid="uid-pg-mix", username="mix", role="student", plan="free")
            db.add(user)
            await db.flush()
            created: list[tuple[int, str | None, str, list[float], str, int, int | None]] = [
                (0, "math", "math_note", vec(0.10), MODEL, 1, 1),
                (1, "chinese", "math_note", vec(0.05), MODEL, 1, 1),
                (2, None, "personal", vec(0.90), MODEL, 1, 1),
                (3, None, "personal", vec(0.01), "old-model", 1, 1),
                (4, None, "personal", vec(0.02), MODEL, 3, None),  # pending：无 active revision
            ]
            ids = []
            for index, subject, kind, vector, model, latest, active in created:
                item = MemoryItem(
                    user_id=user.id,
                    kind=kind,
                    subject=subject,
                    title=f"条目{index}",
                    content=f"内容{index}",
                    status="active" if active else "pending",
                    content_hash=f"h-mix-{index}",
                    latest_revision=latest,
                    active_revision=active,
                    embedding_model=model,
                )
                db.add(item)
                await db.flush()
                db.add(
                    MemoryChunk(
                        memory_id=item.id,
                        user_id=user.id,
                        revision=1,
                        chunk_index=0,
                        content=f"chunk-mix-{index}",
                        token_count=8,
                        content_hash=f"ch-mix-{index}",
                        embedding=vector,
                        embedding_model=model,
                    )
                )
                ids.append(item.id)
            await db.commit()
            return user.id, ids

    user_id, ids = asyncio.run(seed())
    math_ids = [ids[0], ids[1]]
    personal_ids = [ids[2]]

    fake = FakeSearchClient([1.0] + [0.0] * (DIM - 1))
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)

    body = run_search(session_factory, memory_retrieval, user_id, filters={"kind": "math_note"})
    assert sorted(row["memory_id"] for row in body["results"]) == sorted(math_ids)

    body = run_search(
        session_factory,
        memory_retrieval,
        user_id,
        filters={"kind": "math_note", "subject": "chinese"},
    )
    assert [row["memory_id"] for row in body["results"]] == [ids[1]]

    # 无过滤：旧模型条目与 pending（无 active revision）条目均不可检索
    body = run_search(session_factory, memory_retrieval, user_id, top_k=10)
    got = [row["memory_id"] for row in body["results"]]
    assert ids[3] not in got and ids[4] not in got
    assert sorted(got) == sorted(math_ids + personal_ids)
