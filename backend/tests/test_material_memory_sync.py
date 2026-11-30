import asyncio
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.ai import providers
from app.db.engine import SessionLocal
from app.models import Job, MemoryChunk, MemoryItem, WritingMaterial
from tests.conftest import auth_headers
from tests.test_composition_workers import (
    MATERIAL_JSON,
    VERIFY_JSON,
    _insert_job,
    ai_ready,
    chat_body,
    wait_job,
)

API = "/api/v1/chinese/materials"
MEM_QUOTA_API = "/api/v1/memories/quota"
STUDENT = auth_headers()
OTHER = auth_headers(uid="uid-other", username="other")

# 素材 → 记忆条目同步已抽成共享函数（services/memory_sync.sync_material_memory），
# 路由（routers/chinese）与 worker（workers/chinese material_generate/material_verify）
# 两条路径都覆盖：计入配额、超限不阻断素材创建、verify 后 meta 刷新。


@pytest.fixture(autouse=True)
def idle_worker(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch):
    if "live_worker" in request.fixturenames:
        return

    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


class _FakeEmbedClient:
    async def embed_texts(self, texts):
        return [[0.5] * 1024 for _ in texts]


@pytest.fixture()
def live_worker(monkeypatch: pytest.MonkeyPatch):
    """允许 app 内置 worker loop 真跑，并假掉 embedding 上游。"""
    monkeypatch.setattr("app.workers.memory._provider_client", lambda: _FakeEmbedClient())


def db_run(coro):
    return asyncio.run(coro)


def material_payload(**overrides) -> dict:
    base = {
        "kind": "quote",
        "title": "苏轼素材",
        "content": "苏轼一生屡遭贬谪，却在黄州写下《赤壁赋》，以旷达化解困顿。",
        "themes": ["旷达", "逆境"],
        "angles": ["逆境中的自我超越"],
    }
    base.update(overrides)
    return base


def load_source_memory(material_id: int) -> MemoryItem | None:
    async def run():
        async with SessionLocal() as db:
            return await db.scalar(
                select(MemoryItem).where(
                    MemoryItem.source_type == "writing_material",
                    MemoryItem.source_id == str(material_id),
                )
            )

    return db_run(run())


def count_index_jobs() -> int:
    async def run():
        async with SessionLocal() as db:
            jobs = (await db.scalars(select(Job).where(Job.kind == "memory.index"))).all()
            return len(jobs)

    return db_run(run())


def seed_chunks(memory_id: int) -> None:
    async def run():
        async with SessionLocal() as db:
            item = await db.get(MemoryItem, memory_id)
            db.add(
                MemoryChunk(
                    memory_id=memory_id,
                    user_id=item.user_id,
                    revision=1,
                    chunk_index=0,
                    content="seed chunk",
                    token_count=5,
                    content_hash=f"seed-{memory_id}",
                    embedding=[0.5] * 1024,
                    embedding_model="BAAI/bge-m3",
                )
            )
            await db.commit()

    db_run(run())


def test_create_material_syncs_memory(client: TestClient):
    response = client.post(API, headers=STUDENT, json=material_payload())
    assert response.status_code == 200, response.text
    material_id = response.json()["id"]

    memory = load_source_memory(material_id)
    assert memory is not None
    assert memory.kind == "writing_material"
    assert memory.subject == "chinese"
    assert memory.source_type == "writing_material"
    assert memory.source_id == str(material_id)
    assert memory.title == "苏轼素材"
    assert memory.content.startswith("苏轼一生")
    assert memory.status == "pending"
    assert memory.latest_revision == 1
    assert memory.meta == {
        "themes": ["旷达", "逆境"],
        "angles": ["逆境中的自我超越"],
        "verification": "unverified",
    }
    assert count_index_jobs() == 1


def test_update_content_or_themes_bumps_revision(client: TestClient):
    material_id = client.post(API, headers=STUDENT, json=material_payload()).json()["id"]
    first = load_source_memory(material_id)

    response = client.patch(
        f"{API}/{material_id}", headers=STUDENT, json={"content": "补充：苏轼还有《定风波》莫听穿林打叶声。"}
    )
    assert response.status_code == 200
    memory = load_source_memory(material_id)
    assert memory.id == first.id
    assert memory.latest_revision == 2
    assert memory.status == "pending"
    assert memory.content.startswith("补充")
    assert memory.content_hash != first.content_hash
    assert count_index_jobs() == 2

    client.patch(f"{API}/{material_id}", headers=STUDENT, json={"themes": ["旷达", "豁达"]})
    memory = load_source_memory(material_id)
    assert memory.latest_revision == 3
    assert memory.meta["themes"] == ["旷达", "豁达"]
    assert count_index_jobs() == 3


def test_update_title_only_does_not_bump_revision(client: TestClient):
    material_id = client.post(API, headers=STUDENT, json=material_payload()).json()["id"]
    before = load_source_memory(material_id)

    response = client.patch(f"{API}/{material_id}", headers=STUDENT, json={"title": "苏轼素材改题"})
    assert response.status_code == 200
    memory = load_source_memory(material_id)
    assert memory.latest_revision == before.latest_revision
    assert memory.title == "苏轼素材"
    assert count_index_jobs() == 1


def test_delete_material_removes_memory_and_chunks(client: TestClient):
    material_id = client.post(API, headers=STUDENT, json=material_payload()).json()["id"]
    memory = load_source_memory(material_id)
    seed_chunks(memory.id)

    response = client.delete(f"{API}/{material_id}", headers=STUDENT)
    assert response.status_code == 204

    async def check():
        async with SessionLocal() as db:
            assert await db.get(WritingMaterial, material_id) is None
            assert await db.get(MemoryItem, memory.id) is None
            chunks = (
                await db.scalars(select(MemoryChunk).where(MemoryChunk.memory_id == memory.id))
            ).all()
            assert chunks == []

    db_run(check())


def test_delete_legacy_material_without_memory_is_noop(client: TestClient):
    async def seed():
        async with SessionLocal() as db:
            material = WritingMaterial(
                user_id=1,
                kind="quote",
                title="历史素材",
                content="历史遗留，无记忆条目。",
                themes=[],
                angles=[],
                origin="self",
                verification="unverified",
            )
            db.add(material)
            await db.commit()
            return material.id

    material_id = db_run(seed())
    response = client.delete(f"{API}/{material_id}", headers=STUDENT)
    assert response.status_code == 204


def test_patch_legacy_material_heals_memory(client: TestClient):
    async def seed():
        async with SessionLocal() as db:
            material = WritingMaterial(
                user_id=1,
                kind="quote",
                title="历史素材",
                content="历史遗留正文。",
                themes=["旧主题"],
                angles=[],
                origin="self",
                verification="unverified",
            )
            db.add(material)
            await db.commit()
            return material.id

    material_id = db_run(seed())
    assert load_source_memory(material_id) is None

    response = client.patch(
        f"{API}/{material_id}", headers=STUDENT, json={"content": "补写后的历史素材正文。"}
    )
    assert response.status_code == 200
    memory = load_source_memory(material_id)
    assert memory is not None
    assert memory.latest_revision == 1
    assert memory.status == "pending"
    assert memory.content == "补写后的历史素材正文。"


def test_isolation_unchanged(client: TestClient):
    material_id = client.post(API, headers=STUDENT, json=material_payload()).json()["id"]
    assert client.patch(f"{API}/{material_id}", headers=OTHER, json={"title": "x"}).status_code == 404
    assert client.delete(f"{API}/{material_id}", headers=OTHER).status_code == 404
    other_list = client.get(API, headers=OTHER).json()
    assert other_list == []


def test_create_over_quota_saves_material_without_memory(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    first = client.post(API, headers=STUDENT, json=material_payload())
    assert first.status_code == 200
    assert load_source_memory(first.json()["id"]) is not None
    monkeypatch.setattr("app.services.memory_sync.limit_for", lambda plan: 1)

    with caplog.at_level(logging.INFO, logger="app.services.memory_sync"):
        response = client.post(API, headers=STUDENT, json=material_payload(title="超限素材"))
    assert response.status_code == 200, response.text
    material_id = response.json()["id"]

    # 素材照常保存、无同步条目、info 日志一条
    assert load_source_memory(material_id) is None
    skipped = [r for r in caplog.records if r.message == "memory_sync_skipped_over_limit"]
    assert len(skipped) == 1
    assert skipped[0].user_id == 1
    assert skipped[0].source == "writing_material"

    # used 维持全计数：只计入第一条素材的同步条目
    quota = client.get(MEM_QUOTA_API, headers=STUDENT).json()
    assert quota["used"] == 1
    listing = client.get(API, headers=STUDENT).json()
    assert sorted(item["title"] for item in listing) == ["苏轼素材", "超限素材"]


def test_update_over_quota_still_bumps_existing_entry(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    material_id = client.post(API, headers=STUDENT, json=material_payload()).json()["id"]
    first = load_source_memory(material_id)
    monkeypatch.setattr("app.services.memory_sync.limit_for", lambda plan: 1)

    response = client.patch(
        f"{API}/{material_id}", headers=STUDENT, json={"content": "补充：苏轼还有《定风波》。"}
    )
    assert response.status_code == 200, response.text
    memory = load_source_memory(material_id)
    assert memory is not None
    assert memory.id == first.id
    assert memory.latest_revision == 2
    assert memory.status == "pending"
    assert memory.content.startswith("补充")
    assert count_index_jobs() == 2


def test_delete_releases_quota_then_new_material_syncs(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    first_id = client.post(API, headers=STUDENT, json=material_payload()).json()["id"]
    monkeypatch.setattr("app.services.memory_sync.limit_for", lambda plan: 1)

    over = client.post(API, headers=STUDENT, json=material_payload(title="超限素材"))
    assert over.status_code == 200
    assert load_source_memory(over.json()["id"]) is None

    assert client.delete(f"{API}/{first_id}", headers=STUDENT).status_code == 204
    quota = client.get(MEM_QUOTA_API, headers=STUDENT).json()
    assert quota["used"] == 0

    after = client.post(API, headers=STUDENT, json=material_payload(title="释放后素材"))
    assert after.status_code == 200, after.text
    memory = load_source_memory(after.json()["id"])
    assert memory is not None
    assert memory.title == "释放后素材"
    assert memory.latest_revision == 1


def test_material_generate_worker_syncs_memory_same_transaction(
    client: TestClient, ai_ready, live_worker, monkeypatch: pytest.MonkeyPatch
):
    async def fake_completion(payload, invocation=None):
        return chat_body(MATERIAL_JSON)

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    client.get("/api/v1/ai/quota", headers=STUDENT)
    job = wait_job(client, _insert_job("composition.material_generate", {"theme": "坚持"}))
    assert job["status"] == "done", job
    material_id = job["result"]["materialId"]

    memory = load_source_memory(material_id)
    assert memory is not None
    assert memory.kind == "writing_material"
    assert memory.subject == "chinese"
    assert memory.title == MATERIAL_JSON["title"]
    assert memory.content == MATERIAL_JSON["content"]
    assert memory.meta == {
        "themes": MATERIAL_JSON["themes"],
        "angles": MATERIAL_JSON["angles"],
        "verification": "unverified",
    }
    assert count_index_jobs() == 1


def test_material_verify_keeps_pending_until_owner_review_and_syncs_memory(
    client: TestClient, ai_ready, live_worker, monkeypatch: pytest.MonkeyPatch
):
    async def generate_completion(payload, invocation=None):
        return chat_body(MATERIAL_JSON)

    monkeypatch.setattr(providers, "chat_completion", generate_completion)
    client.get("/api/v1/ai/quota", headers=STUDENT)
    job = wait_job(client, _insert_job("composition.material_generate", {"theme": "坚持"}))
    assert job["status"] == "done", job
    material_id = job["result"]["materialId"]

    async def verify_completion(payload, invocation=None):
        return chat_body(VERIFY_JSON)

    monkeypatch.setattr(providers, "chat_completion", verify_completion)
    verified = wait_job(
        client, _insert_job("composition.material_verify", {"materialId": material_id})
    )
    assert verified["status"] == "done", verified
    assert verified["result"]["verification"] == "unverified"
    assert verified["result"]["qualitySignal"] == VERIFY_JSON

    memory = load_source_memory(material_id)
    assert memory is not None
    assert memory.meta["verification"] == "unverified"
    assert memory.latest_revision == 1
    assert count_index_jobs() == 1

    owner = auth_headers(uid="sync-owner", username="owner", groups="study-users,admins")
    assert client.patch(
        f"/api/v1/admin/content/material/{material_id}/review", headers=owner,
        json={"decision": "retain", "note": "人工保留"},
    ).status_code == 200
    memory = load_source_memory(material_id)
    assert memory.meta["verification"] == "verified"
    assert memory.latest_revision == 1
    assert count_index_jobs() == 1

    async def negative_signal(payload, invocation=None):
        return chat_body({"verification": "failed", "note": "AI 质疑"})

    monkeypatch.setattr(providers, "chat_completion", negative_signal)
    retained = wait_job(client, _insert_job("composition.material_verify", {"materialId": material_id}))
    assert retained["status"] == "done", retained
    assert retained["result"]["verification"] == "verified"
    assert retained["result"]["note"] == "人工保留"
    assert retained["result"]["qualitySignal"]["verification"] == "failed"
    assert load_source_memory(material_id).meta["verification"] == "verified"
    assert count_index_jobs() == 1

    assert client.patch(
        f"/api/v1/admin/content/material/{material_id}/review", headers=owner,
        json={"decision": "remove", "note": "人工移除"},
    ).status_code == 200
    assert load_source_memory(material_id) is None
    removed = wait_job(client, _insert_job("composition.material_verify", {"materialId": material_id}))
    assert removed["status"] == "failed", removed
    assert removed["result"]["error"]["code"] == "material_not_found"
    assert load_source_memory(material_id) is None
