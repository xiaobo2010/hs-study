import asyncio
import hashlib
import uuid

import pytest

from app.ai.memory_providers import MemoryProviderError
from app.db.engine import SessionLocal
from app.models import Job, MemoryChunk, MemoryItem, User
from app.services.memory_chunking import normalize_content
from app.workers import WorkerError
from app.workers import memory as memory_worker

DIM = 1024


class FakeEmbedClient:
    def __init__(self, vectors=None, error: MemoryProviderError | None = None):
        self.vectors = vectors
        self.error = error
        self.calls = 0

    async def embed_texts(self, texts):
        self.calls += 1
        if self.error:
            raise self.error
        return self.vectors


def run(coro):
    return asyncio.run(coro)


def _hash(content: str) -> str:
    return hashlib.sha256(normalize_content(content).encode("utf-8")).hexdigest()


def seed_memory(*, revision: int = 1, content: str = "用户喜欢在早晨背单词。", extra_job_revision: int | None = None):
    async def scenario():
        async with SessionLocal() as db:
            user = User(authentik_uid=f"uid-{uuid.uuid4().hex[:8]}", username="u", role="student", plan="free")
            db.add(user)
            await db.flush()
            item = MemoryItem(
                user_id=user.id,
                kind="personal",
                title="学习偏好",
                content=content,
                status="pending",
                content_hash=_hash(content),
                latest_revision=revision,
            )
            db.add(item)
            await db.flush()
            job = Job(
                user_id=user.id,
                kind="memory.index",
                params={"memoryId": item.id, "revision": revision, "contentHash": item.content_hash},
                status="pending",
                prompt_version="memory-index-v1",
            )
            db.add(job)
            await db.commit()
            item_id = item.id
            job_id = job.id
        return item_id, job_id

    return run(scenario())


def run_job(job_id: int):
    async def scenario():
        async with SessionLocal() as db:
            job = await db.get(Job, job_id)
            return await memory_worker.index_memory(db, job)

    return run(scenario())


def load_state(memory_id: int):
    async def scenario():
        async with SessionLocal() as db:
            item = await db.get(MemoryItem, memory_id)
            chunks = (
                await db.scalars(select_chunks(memory_id))
            ).all()
            state = {
                "status": item.status,
                "active_revision": item.active_revision,
                "latest_revision": item.latest_revision,
                "last_error_code": item.last_error_code,
                "embedding_model": item.embedding_model,
                "chunks": [(c.revision, c.chunk_index, c.content_hash, c.embedding) for c in chunks],
            }
        return state

    def select_chunks(memory_id: int):
        from sqlalchemy import select

        return select(MemoryChunk).where(MemoryChunk.memory_id == memory_id)

    return run(scenario())


def test_index_success_marks_active_and_stores_vectors(monkeypatch):
    item_id, job_id = seed_memory()
    fake = FakeEmbedClient(vectors=[[0.5] * DIM])
    monkeypatch.setattr(memory_worker, "_provider_client", lambda: fake)

    result = run_job(job_id)
    assert result["indexed"] is True and result["chunks"] == 1
    state = load_state(item_id)
    assert state["status"] == "active"
    assert state["active_revision"] == 1
    assert state["embedding_model"] == "BAAI/bge-m3"
    assert len(state["chunks"]) == 1
    revision, index, content_hash, embedding = state["chunks"][0]
    assert revision == 1 and index == 0 and content_hash
    assert embedding == [0.5] * DIM


def test_index_invalid_dimension_fails_without_residue(monkeypatch):
    item_id, job_id = seed_memory()
    fake = FakeEmbedClient(vectors=[[0.5] * 3])
    monkeypatch.setattr(memory_worker, "_provider_client", lambda: fake)

    with pytest.raises(WorkerError) as exc:
        run_job(job_id)
    assert exc.value.code == "MEM_UPSTREAM_INVALID_RESPONSE"
    state = load_state(item_id)
    assert state["status"] == "failed"
    assert state["last_error_code"] == "MEM_UPSTREAM_INVALID_RESPONSE"
    assert state["chunks"] == []
    assert state["active_revision"] is None


def test_index_nan_fails_without_residue(monkeypatch):
    item_id, job_id = seed_memory()
    nan = float("nan")
    fake = FakeEmbedClient(vectors=[[nan] * DIM])
    monkeypatch.setattr(memory_worker, "_provider_client", lambda: fake)

    with pytest.raises(WorkerError):
        run_job(job_id)
    state = load_state(item_id)
    assert state["status"] == "failed"
    assert state["last_error_code"] == "MEM_UPSTREAM_INVALID_RESPONSE"
    assert state["chunks"] == []


def test_provider_error_fails_but_keeps_old_active_revision(monkeypatch):
    item_id, job_id = seed_memory(revision=1)

    # 先建成 revision 1（含向量），再制造 revision 2 的失败重索引
    fake_ok = FakeEmbedClient(vectors=[[0.5] * DIM])
    monkeypatch.setattr(memory_worker, "_provider_client", lambda: fake_ok)
    assert run_job(job_id)["indexed"] is True

    async def bump_revision() -> None:
        async with SessionLocal() as db:
            item = await db.get(MemoryItem, item_id)
            item.content = "用户改为在晚上复习单词。"
            item.content_hash = _hash(item.content)
            item.latest_revision = 2
            item.status = "pending"
            db.add(
                Job(
                    user_id=item.user_id,
                    kind="memory.index",
                    params={
                        "memoryId": item.id,
                        "revision": 2,
                        "contentHash": item.content_hash,
                    },
                    status="pending",
                    prompt_version="memory-index-v1",
                )
            )
            await db.commit()

    run(bump_revision())

    fake_bad = FakeEmbedClient(error=MemoryProviderError("MEM_UPSTREAM_RATE_LIMITED"))
    monkeypatch.setattr(memory_worker, "_provider_client", lambda: fake_bad)

    async def pick_job() -> int:
        async with SessionLocal() as db:
            from sqlalchemy import select

            jobs = (await db.scalars(select(Job).where(Job.kind == "memory.index"))).all()
            return next(job.id for job in jobs if (job.params or {}).get("revision") == 2)

    job2 = run(pick_job())
    with pytest.raises(WorkerError) as exc:
        run_job(job2)
    assert exc.value.code == "MEM_UPSTREAM_RATE_LIMITED"

    state = load_state(item_id)
    assert state["status"] == "failed"
    assert state["last_error_code"] == "MEM_UPSTREAM_RATE_LIMITED"
    # 旧 active revision 的 chunks 完好，active_revision 不回退
    assert state["active_revision"] == 1
    assert [(rev, idx) for rev, idx, _, _ in state["chunks"]] == [(1, 0)]
    assert state["chunks"][0][3] == [0.5] * DIM

    # 修复后重试：清掉 revision 2 残留并切换 active
    fake_recovered = FakeEmbedClient(vectors=[[0.7] * DIM])
    monkeypatch.setattr(memory_worker, "_provider_client", lambda: fake_recovered)
    assert run_job(job2)["indexed"] is True
    state = load_state(item_id)
    assert state["status"] == "active"
    assert state["active_revision"] == 2
    assert len(state["chunks"]) == 2


def test_stale_job_ends_safely_without_overwrite(monkeypatch):
    item_id, job_id = seed_memory(revision=1)
    fake = FakeEmbedClient(vectors=[[0.5] * DIM])
    monkeypatch.setattr(memory_worker, "_provider_client", lambda: fake)
    assert run_job(job_id)["indexed"] is True

    async def bump_revision() -> None:
        async with SessionLocal() as db:
            item = await db.get(MemoryItem, item_id)
            item.content = "更新后的内容。"
            item.content_hash = _hash(item.content)
            item.latest_revision = 2
            item.status = "pending"
            await db.commit()

    run(bump_revision())

    # 过期的 revision 1 Job：安全结束，不写 chunks、不覆盖新版本
    result = run_job(job_id)
    assert result == {"skipped": True, "reason": "stale_revision"}
    state = load_state(item_id)
    assert state["active_revision"] == 1
    assert state["latest_revision"] == 2
    assert state["status"] == "pending"
    assert len(state["chunks"]) == 1


def test_replayed_job_after_success_is_idempotent(monkeypatch):
    item_id, job_id = seed_memory()
    fake = FakeEmbedClient(vectors=[[0.5] * DIM])
    monkeypatch.setattr(memory_worker, "_provider_client", lambda: fake)
    assert run_job(job_id)["indexed"] is True
    assert run_job(job_id) == {"skipped": True, "reason": "already_indexed"}
    assert fake.calls == 1
    state = load_state(item_id)
    assert len(state["chunks"]) == 1


@pytest.mark.parametrize("restore", [False, True])
def test_material_removed_during_embedding_cannot_restore_old_index(monkeypatch, restore):
    from sqlalchemy import select
    from starlette.requests import Request

    from app.models import WritingMaterial
    from app.services.content_review import review_content
    from app.services.memory_sync import sync_material_memory

    async def seed():
        async with SessionLocal() as db:
            user = User(authentik_uid="memory-review-owner", username="owner", role="owner", plan="free")
            db.add(user)
            await db.flush()
            material = WritingMaterial(user_id=user.id, kind="quote", title="素材", content="原始内容", origin="ai")
            db.add(material)
            await db.flush()
            memory = await sync_material_memory(db, user, material)
            await db.commit()
            job = await db.scalar(select(Job).where(Job.kind == "memory.index"))
            return material.id, memory.id, job.id, user.id

    material_id, memory_id, job_id, user_id = run(seed())

    class RemovingClient:
        async def embed_texts(self, texts):
            async with SessionLocal() as db:
                user = await db.get(User, user_id)
                request = Request({"type": "http"})
                await review_content(db, request, user, "material", material_id, "remove")
                if restore:
                    await review_content(db, request, user, "material", material_id, "retain")
            return [[0.5] * DIM for _ in texts]

    monkeypatch.setattr(memory_worker, "_provider_client", RemovingClient)
    assert run_job(job_id) == {"skipped": True, "reason": "stale_revision"}

    async def check():
        async with SessionLocal() as db:
            memory = await db.scalar(select(MemoryItem).where(MemoryItem.source_id == str(material_id)))
            assert (await db.scalars(select(MemoryChunk).where(MemoryChunk.memory_id == memory_id))).all() == []
            if restore:
                assert memory is not None
                assert memory.status == "pending"
                assert memory.active_revision is None
                assert memory.latest_revision == 2
                job = await db.scalar(select(Job).where(Job.kind == "memory.index").order_by(Job.id.desc()))
                assert job.params["revision"] == 2
                return job.id
            assert memory is None
            return None

    restored_job_id = run(check())
    if restore:
        monkeypatch.setattr(memory_worker, "_provider_client", lambda: FakeEmbedClient(vectors=[[0.8] * DIM]))
        assert run_job(restored_job_id)["indexed"] is True


@pytest.mark.parametrize("fail", [False, True])
def test_revision_changed_during_embedding_does_not_overwrite_current_memory(monkeypatch, fail):
    item_id, job_id = seed_memory()

    class UpdatingClient:
        async def embed_texts(self, texts):
            async with SessionLocal() as db:
                item = await db.get(MemoryItem, item_id)
                item.content = "最新内容"
                item.content_hash = _hash(item.content)
                item.latest_revision = 2
                await db.commit()
            if fail:
                raise MemoryProviderError("MEM_UPSTREAM_RATE_LIMITED")
            return [[0.5] * DIM for _ in texts]

    monkeypatch.setattr(memory_worker, "_provider_client", UpdatingClient)
    assert run_job(job_id) == {"skipped": True, "reason": "stale_revision"}
    state = load_state(item_id)
    assert state["latest_revision"] == 2
    assert state["status"] == "pending"
    assert state["last_error_code"] is None
    assert state["chunks"] == []


def test_multi_chunk_long_content_indexes_all(monkeypatch):
    content = "\n\n".join(f"段落{i}的完整内容。" + "细节补充。" * 60 for i in range(5))
    item_id, job_id = seed_memory(content=content)
    expected = chunk_estimate(content)
    assert expected > 1

    wrong_count = FakeEmbedClient(vectors=[[float(i)] * DIM for i in range(expected - 1)])
    monkeypatch.setattr(memory_worker, "_provider_client", lambda: wrong_count)
    with pytest.raises(WorkerError):
        run_job(job_id)
    assert load_state(item_id)["status"] == "failed"

    good = FakeEmbedClient(vectors=[[float(i)] * DIM for i in range(expected)])
    monkeypatch.setattr(memory_worker, "_provider_client", lambda: good)
    result = run_job(job_id)
    state = load_state(item_id)
    assert state["status"] == "active"
    assert len(state["chunks"]) == expected == result["chunks"]
    assert [idx for _, idx, _, _ in state["chunks"]] == list(range(expected))


def chunk_estimate(content: str) -> int:
    from app.services.memory_chunking import chunk_memory

    chunks = chunk_memory(kind="personal", title="学习偏好", content=content)
    return len(chunks)
