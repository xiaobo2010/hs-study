import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.db.engine import SessionLocal
from app.models import Job, MemoryChunk, MemoryItem
from tests.conftest import auth_headers

API = "/api/v1/memories"
OWNER = auth_headers(uid="uid-owner", username="owner", groups="study-users,admins")
STUDENT = auth_headers()
OTHER = auth_headers(uid="uid-other", username="other")


@pytest.fixture(autouse=True)
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


def payload(content="用户喜欢在早晨背单词。", **overrides) -> dict:
    base = {"kind": "personal", "title": "学习偏好", "content": content}
    base.update(overrides)
    return base


def count_jobs() -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            jobs = (await db.scalars(select(Job).where(Job.kind == "memory.index"))).all()
            return len(jobs)

    return asyncio.run(run())


def set_status(memory_id: int, status: str, active_revision: int | None = None) -> None:
    async def run() -> None:
        values = {"status": status}
        if active_revision is not None:
            values["active_revision"] = active_revision
        async with SessionLocal() as db:
            await db.execute(update(MemoryItem).where(MemoryItem.id == memory_id).values(**values))
            await db.commit()

    asyncio.run(run())


def seed_chunk(memory_id: int, revision: int) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            user_id = await db.scalar(select(MemoryItem.user_id).where(MemoryItem.id == memory_id))
            db.add(
                MemoryChunk(
                    memory_id=memory_id,
                    user_id=user_id,
                    revision=revision,
                    chunk_index=0,
                    content="chunk",
                    token_count=5,
                    content_hash=f"seed-{memory_id}-{revision}",
                    embedding=[0.5] * 1024,
                    embedding_model="BAAI/bge-m3",
                )
            )
            await db.commit()

    asyncio.run(run())


def test_create_returns_pending_and_enqueues_job(client: TestClient):
    response = client.post(API, headers=STUDENT, json=payload(metadata={"topic": "学习"}))
    assert response.status_code == 201
    body = response.json()
    assert body["kind"] == "personal"
    assert body["status"] == "pending"
    assert body["latestRevision"] == 1
    assert body["activeRevision"] is None
    assert body["contentHash"]
    assert body["metadata"] == {"topic": "学习"}
    assert count_jobs() == 1


def test_create_validations(client: TestClient):
    assert client.post(API, headers=STUDENT, json=payload(kind="diary")).status_code == 422
    assert client.post(API, headers=STUDENT, json=payload(subject="physics")).status_code == 422
    assert client.post(API, headers=STUDENT, json=payload(metadata={"secret": "x"})).status_code == 422
    assert client.post(API, headers=STUDENT, json=payload(title=" ")).status_code == 422
    assert client.post(API, headers=STUDENT, json=payload(content="字" * 20001)).status_code == 422
    assert client.post(API, headers=STUDENT, json=payload(content="   ")).status_code == 422
    too_many_chunks = "\n\n".join(f"段落{i}" + "补充。" * 124 for i in range(52))
    response = client.post(API, headers=STUDENT, json=payload(content=too_many_chunks))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "MEM_CHUNK_TOO_MANY"


def test_create_ignores_user_id_in_body(client: TestClient):
    response = client.post(API, headers=STUDENT, json={**payload(), "userId": 999})
    assert response.status_code == 201
    memory_id = response.json()["id"]
    other = client.get(f"{API}/{memory_id}", headers=OTHER)
    assert other.status_code == 404


def test_quota_counts_all_statuses_and_delete_releases(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("app.routers.memory.limit_for", lambda plan: None if plan == "owner" else 3)
    ids = []
    for index in range(3):
        response = client.post(API, headers=STUDENT, json=payload(content=f"记忆条目{index}"))
        assert response.status_code == 201
        ids.append(response.json()["id"])
    # pending / active / failed 全计数
    set_status(ids[1], "active", active_revision=1)
    set_status(ids[2], "failed")

    quota = client.get(f"{API}/quota", headers=STUDENT).json()
    assert quota == {"plan": "free", "used": 3, "limit": 3, "remaining": 0, "canCreate": False}

    blocked = client.post(API, headers=STUDENT, json=payload(content="第四条"))
    assert blocked.status_code == 409
    error = blocked.json()["error"]
    assert error["code"] == "MEMORY_LIMIT_EXCEEDED"
    assert error["detail"] == {"used": 3, "limit": 3, "plan": "free"}

    assert client.delete(f"{API}/{ids[2]}", headers=STUDENT).status_code == 204
    quota = client.get(f"{API}/quota", headers=STUDENT).json()
    assert quota["used"] == 2 and quota["canCreate"] is True
    assert client.post(API, headers=STUDENT, json=payload(content="第四条")).status_code == 201


def test_owner_unlimited(client: TestClient):
    for index in range(3):
        assert client.post(API, headers=OWNER, json=payload(content=f"owner-{index}")).status_code == 201
    quota = client.get(f"{API}/quota", headers=OWNER).json()
    assert quota["plan"] == "owner"
    assert quota["limit"] is None and quota["remaining"] is None
    assert quota["canCreate"] is True


def test_premium_downgrade_blocks_new_keeps_read(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("app.routers.memory.limit_for", lambda plan: 10)
    ids = []
    for index in range(3):
        response = client.post(API, headers=STUDENT, json=payload(content=f"素材{index}"))
        assert response.status_code == 201
        ids.append(response.json()["id"])

    # 模拟降级到 Free 后限额收紧
    monkeypatch.setattr("app.routers.memory.limit_for", lambda plan: 2)
    blocked = client.post(API, headers=STUDENT, json=payload(content="第四条"))
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "MEMORY_LIMIT_EXCEEDED"

    # 数据保留可读
    listing = client.get(API, headers=STUDENT)
    assert listing.status_code == 200
    assert len(listing.json()) == 3
    assert client.get(f"{API}/{ids[0]}", headers=STUDENT).status_code == 200


def test_isolation_other_user_gets_404(client: TestClient):
    created = client.post(API, headers=STUDENT, json=payload()).json()
    memory_id = created["id"]
    assert client.get(f"{API}/{memory_id}", headers=OTHER).status_code == 404
    assert client.patch(f"{API}/{memory_id}", headers=OTHER, json={"title": "x"}).status_code == 404
    assert client.delete(f"{API}/{memory_id}", headers=OTHER).status_code == 404
    assert client.post(f"{API}/{memory_id}/retry", headers=OTHER).status_code == 404
    assert client.get(f"{API}/{memory_id}", headers=STUDENT).status_code == 200


def test_list_filters_and_cursor(client: TestClient):
    client.post(API, headers=STUDENT, json=payload(content="个人记忆A", kind="personal"))
    client.post(API, headers=STUDENT, json=payload(content="素材B", kind="writing_material", subject="chinese"))
    client.post(API, headers=STUDENT, json=payload(content="笔记C", kind="math_note", subject="math"))

    assert len(client.get(API, headers=STUDENT, params={"kind": "personal"}).json()) == 1
    assert len(client.get(API, headers=STUDENT, params={"subject": "math"}).json()) == 1
    assert client.get(API, headers=STUDENT, params={"status": "bogus"}).status_code == 422
    assert client.get(API, headers=STUDENT, params={"kind": "bogus"}).status_code == 422

    first_page = client.get(API, headers=STUDENT, params={"limit": 2}).json()
    assert len(first_page) == 2
    second_page = client.get(API, headers=STUDENT, params={"limit": 2, "cursor": first_page[-1]["id"]}).json()
    assert len(second_page) == 1


def test_get_detail_returns_chunk_count_and_status(client: TestClient):
    memory_id = client.post(API, headers=STUDENT, json=payload()).json()["id"]
    set_status(memory_id, "failed", active_revision=1)
    seed_chunk(memory_id, revision=1)
    detail = client.get(f"{API}/{memory_id}", headers=STUDENT).json()
    assert detail["chunkCount"] == 1
    assert detail["status"] == "failed"
    assert detail["lastErrorCode"] is None


def test_patch_content_creates_new_revision_and_keeps_old_active(client: TestClient):
    memory_id = client.post(API, headers=STUDENT, json=payload()).json()["id"]
    set_status(memory_id, "active", active_revision=1)
    seed_chunk(memory_id, revision=1)
    jobs_before = count_jobs()

    response = client.patch(f"{API}/{memory_id}", headers=STUDENT, json={"content": "用户改为在晚上复习单词。"})
    assert response.status_code == 200
    body = response.json()
    assert body["latestRevision"] == 2
    assert body["activeRevision"] == 1
    assert body["status"] == "pending"
    assert count_jobs() == jobs_before + 1

    async def old_chunk_remains() -> int:
        async with SessionLocal() as db:
            chunks = (
                await db.scalars(
                    select(MemoryChunk).where(MemoryChunk.memory_id == memory_id)
                )
            ).all()
            return len(chunks)

    assert asyncio.run(old_chunk_remains()) == 1


def test_patch_metadata_only_does_not_enqueue(client: TestClient):
    memory_id = client.post(API, headers=STUDENT, json=payload(metadata={"topic": "学习"})).json()["id"]
    jobs_before = count_jobs()
    response = client.patch(
        f"{API}/{memory_id}", headers=STUDENT, json={"metadata": {"topic": "作息"}, "title": "学习偏好更新"}
    )
    assert response.status_code == 200
    assert count_jobs() == jobs_before
    body = response.json()
    assert body["metadata"] == {"topic": "作息"}
    assert body["latestRevision"] == 1
    assert body["status"] == "pending"


def test_patch_same_content_does_not_create_revision(client: TestClient):
    memory_id = client.post(API, headers=STUDENT, json=payload()).json()["id"]
    jobs_before = count_jobs()
    response = client.patch(f"{API}/{memory_id}", headers=STUDENT, json={"content": "用户喜欢在早晨背单词。"})
    assert response.status_code == 200
    assert response.json()["latestRevision"] == 1
    assert count_jobs() == jobs_before


def test_patch_rejects_invalid_updates(client: TestClient):
    memory_id = client.post(API, headers=STUDENT, json=payload()).json()["id"]
    assert client.patch(f"{API}/{memory_id}", headers=STUDENT, json={}).status_code == 422
    assert client.patch(f"{API}/{memory_id}", headers=STUDENT, json={"metadata": {"bad_key": 1}}).status_code == 422
    assert (
        client.patch(f"{API}/{memory_id}", headers=STUDENT, json={"content": "字" * 20001}).status_code == 422
    )


def test_delete_removes_chunks(client: TestClient):
    memory_id = client.post(API, headers=STUDENT, json=payload()).json()["id"]
    seed_chunk(memory_id, revision=1)
    assert client.delete(f"{API}/{memory_id}", headers=STUDENT).status_code == 204

    async def remaining() -> tuple[list, list]:
        async with SessionLocal() as db:
            chunks = (await db.scalars(select(MemoryChunk))).all()
            items = (await db.scalars(select(MemoryItem))).all()
            return chunks, items

    chunks, items = asyncio.run(remaining())
    assert chunks == [] and items == []


def test_retry_only_allowed_for_failed(client: TestClient):
    memory_id = client.post(API, headers=STUDENT, json=payload()).json()["id"]
    conflict = client.post(f"{API}/{memory_id}/retry", headers=STUDENT)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "memory_not_failed"

    set_status(memory_id, "failed")
    accepted = client.post(f"{API}/{memory_id}/retry", headers=STUDENT)
    assert accepted.status_code == 200
    body = accepted.json()
    assert body["status"] == "pending"
    assert body["jobId"] > 0

    # 重试后回到 pending，再次 retry 仍被拒绝（幂等：不重复入队）
    assert client.post(f"{API}/{memory_id}/retry", headers=STUDENT).status_code == 409
