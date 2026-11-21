import asyncio
import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = BACKEND_ROOT.parent / "scripts" / "mem_reindex.py"

DIM = 1024
SENTINEL = "用户偏好早晨背单词。"


class FakeEmbedClient:
    def __init__(self, vectors):
        self.vectors = vectors

    async def embed_texts(self, texts):
        return self.vectors


def _url(db_file: Path) -> str:
    return f"sqlite+aiosqlite:///{db_file}"


def _run_cli(db_file: Path, *extra: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": _url(db_file)}
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--db", _url(db_file), *extra],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
    )


async def _seed(db_file: Path) -> int:
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.models import MemoryChunk, MemoryItem, User

    engine = create_async_engine(_url(db_file))
    async with engine.begin() as conn:
        from app.db.base import Base

        await conn.run_sync(Base.metadata.create_all)
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        user = User(authentik_uid="uid-reindex-it", username="reindex-it", role="student", plan="premium")
        db.add(user)
        await db.flush()
        content_hash = hashlib.sha256(SENTINEL.encode("utf-8")).hexdigest()
        # 旧模型已索引条目：active_revision=1，chunks 在 old-model 下
        item = MemoryItem(
            user_id=user.id,
            kind="personal",
            title="旧模型记忆",
            content=SENTINEL,
            status="active",
            content_hash=content_hash,
            latest_revision=1,
            active_revision=1,
            embedding_model="old-model",
        )
        db.add(item)
        await db.flush()
        db.add(
            MemoryChunk(
                memory_id=item.id,
                user_id=user.id,
                revision=1,
                chunk_index=0,
                content=SENTINEL,
                token_count=len(SENTINEL),
                content_hash=content_hash,
                embedding=[0.7] * DIM,
                embedding_model="old-model",
            )
        )
        await db.commit()
        item_id = item.id
    await engine.dispose()
    return item_id


async def _load_state(db_file: Path):
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.models import Job, MemoryChunk, MemoryItem

    engine = create_async_engine(_url(db_file))
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        item = (await db.scalars(select(MemoryItem))).one()
        jobs = (await db.scalars(select(Job).where(Job.kind == "memory.index"))).all()
        chunks = (await db.scalars(select(MemoryChunk).where(MemoryChunk.memory_id == item.id))).all()
        state = {
            "status": item.status,
            "latest_revision": item.latest_revision,
            "active_revision": item.active_revision,
            "embedding_model": item.embedding_model,
            "jobs": [(job.id, job.status, job.params) for job in jobs],
            "chunks": [
                (chunk.revision, chunk.embedding_model, chunk.embedding) for chunk in chunks
            ],
        }
    await engine.dispose()
    return state


async def _run_index_worker(db_file: Path) -> dict:
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.models import Job
    from app.workers import memory as memory_worker

    engine = create_async_engine(_url(db_file))
    memory_worker.set_provider_client(lambda: FakeEmbedClient([[0.5] * DIM]))
    async with async_sessionmaker(engine, expire_on_commit=False)() as db:
        job = (await db.scalars(select(Job).where(Job.kind == "memory.index"))).one()
        result = await memory_worker.index_memory(db, job)
    await engine.dispose()
    return result


def test_reindex_dry_run_default_then_apply_switches_revision_and_model(tmp_path):
    db_file = tmp_path / "reindex.db"
    item_id = asyncio.run(_seed(db_file))

    # 默认 dry-run：不动库
    result = _run_cli(db_file)
    assert result.returncode == 0, result.stderr
    assert "[dry-run]" in result.stdout
    assert "1 条" in result.stdout.replace("匹配 1 条", "1 条")
    state = asyncio.run(_load_state(db_file))
    assert state["status"] == "active"
    assert state["latest_revision"] == 1
    assert state["active_revision"] == 1
    assert state["embedding_model"] == "old-model"
    assert state["jobs"] == []
    assert state["chunks"] == [(1, "old-model", [0.7] * DIM)]

    # apply：重置 pending、bump revision、入队 job
    result = _run_cli(db_file, "--apply")
    assert result.returncode == 0, result.stderr
    assert "[apply]" in result.stdout
    state = asyncio.run(_load_state(db_file))
    assert state["status"] == "pending"
    assert state["latest_revision"] == 2
    # 旧 active revision 在 worker 完成前保留，检索不中断
    assert state["active_revision"] == 1
    (job_id, job_status, params) = state["jobs"][0]
    assert job_status == "pending"
    assert params["memoryId"] == item_id
    assert params["revision"] == 2
    assert params["contentHash"] == hashlib.sha256(SENTINEL.encode("utf-8")).hexdigest()

    # worker 跑完：active_revision 切到 2、embedding_model 迁移到当前模型
    worker_result = asyncio.run(_run_index_worker(db_file))
    assert worker_result == {"indexed": True, "memoryId": item_id, "revision": 2, "chunks": 1}
    state = asyncio.run(_load_state(db_file))
    assert state["status"] == "active"
    assert state["active_revision"] == 2
    assert state["latest_revision"] == 2
    assert state["embedding_model"] == "BAAI/bge-m3"
    revisions = {rev: model for rev, model, _vector in state["chunks"]}
    assert revisions == {1: "old-model", 2: "BAAI/bge-m3"}
    rev2 = next(vector for rev, _model, vector in state["chunks"] if rev == 2)
    assert rev2 == [0.5] * DIM
    rev1 = next(vector for rev, _model, vector in state["chunks"] if rev == 1)
    assert rev1 == [0.7] * DIM


def test_reindex_status_filter_only_matches_target(tmp_path):
    db_file = tmp_path / "reindex_filtered.db"
    asyncio.run(_seed(db_file))

    # --status 过滤后无匹配（种子条目是 active）
    result = _run_cli(db_file, "--status", "failed")
    assert result.returncode == 0, result.stderr
    assert "匹配 0 条" in result.stdout

    result = _run_cli(db_file, "--status", "active")
    assert result.returncode == 0, result.stderr
    assert "匹配 1 条" in result.stdout
