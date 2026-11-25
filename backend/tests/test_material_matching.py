import asyncio

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from app.ai.memory_providers import MemoryProviderError
from app.db.engine import SessionLocal
from app.models import ContentItem, MemoryChunk, MemoryItem, User, WritingMaterial
from app.models.reference import ReferenceChunk, ReferenceDocument
from app.services import material_matching
from app.services import memory_retrieval, reference_retrieval
from tests.conftest import auth_headers

API = "/api/v1/chinese/wenshu/material-matches"
MATERIALS_API = "/api/v1/chinese/materials"
STUDENT = auth_headers()
OTHER = auth_headers(uid="uid-other", username="other")
MODEL = "BAAI/bge-m3"
DIM = 1024
VECTOR = [1.0] + [0.0] * (DIM - 1)


class _Settings:
    api_key = SecretStr("test-key")
    embeddings_model = MODEL
    embedding_dim = DIM


class FakeProvider:
    def __init__(self, rerank=None, vector=None):
        self.vector = vector or VECTOR
        self.rerank_plan = rerank
        self.embed_calls = 0
        self.rerank_calls = 0

    async def embed_texts(self, texts):
        self.embed_calls += 1
        return [self.vector for _ in texts]

    async def rerank(self, query, documents, top_n=5):
        self.rerank_calls += 1
        if callable(self.rerank_plan):
            return self.rerank_plan(documents, top_n)
        return [(index, 0.77 - index * 0.01) for index in range(min(top_n, len(documents)))]


class ExplodingClient:
    def __init__(self):
        self.calls = 0

    async def embed_texts(self, texts):
        self.calls += 1
        raise AssertionError("provider must not be called")

    async def rerank(self, query, documents, top_n=5):
        self.calls += 1
        raise AssertionError("provider must not be called")


@pytest.fixture(autouse=True)
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


@pytest.fixture()
def configured(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(material_matching, "memory_settings", lambda: _Settings())


def db_run(coro):
    return asyncio.run(coro)


def create_material(client: TestClient, headers: dict, **overrides) -> int:
    payload = {
        "kind": "quote",
        "title": "苏轼素材",
        "content": "苏轼一生屡遭贬谪，却在黄州写下《赤壁赋》，以旷达化解困顿。",
        "themes": ["旷达", "逆境"],
        "angles": ["逆境中的自我超越"],
        "source": "《赤壁赋》",
    }
    payload.update(overrides)
    response = client.post(MATERIALS_API, headers=headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()["id"]


def source_memory(material_id: int) -> MemoryItem:
    async def run():
        async with SessionLocal() as db:
            return await db.scalar(
                select(MemoryItem).where(
                    MemoryItem.source_type == "writing_material",
                    MemoryItem.source_id == str(material_id),
                )
            )

    return db_run(run())


def seed_personal_chunk(material_id: int, model: str = MODEL, vector: list[float] | None = None) -> None:
    def run() -> None:
        async def inner():
            async with SessionLocal() as db:
                item = await db.scalar(
                    select(MemoryItem).where(MemoryItem.source_id == str(material_id))
                )
                item.active_revision = 1
                item.status = "active"
                item.embedding_model = model
                db.add(
                    MemoryChunk(
                        memory_id=item.id,
                        user_id=item.user_id,
                        revision=1,
                        chunk_index=0,
                        content=item.content,
                        token_count=10,
                        content_hash=f"chunk-{item.id}",
                        embedding=vector or VECTOR,
                        embedding_model=model,
                    )
                )
                await db.commit()

        asyncio.run(inner())

    run()


def seed_card(content_id: int, card_id: str, title: str, text: str, verification: str = "pending") -> ContentItem:
    def run() -> ContentItem:
        async def inner():
            async with SessionLocal() as db:
                item = ContentItem(
                    subject="chinese",
                    kind="material",
                    stem={
                        "collection": "materials",
                        "payload": {
                            "id": card_id,
                            "type": "person",
                            "title": title,
                            "text": text,
                            "themes": ["旷达"],
                        },
                    },
                    source_type="bank",
                    verification_status=verification,
                    source_key=f"wenshu:materials:{card_id}",
                )
                db.add(item)
                await db.commit()
                await db.refresh(item)
                return item

        return asyncio.run(inner())

    return run()


def seed_reference(content_id: int, model: str = MODEL) -> None:
    def run() -> None:
        async def inner():
            async with SessionLocal() as db:
                document = ReferenceDocument(
                    source_key=f"wenshu-card:{content_id}",
                    batch_id="wenshu-cards",
                    subject="chinese",
                    title="公共素材卡",
                    source_url="",
                    content="公共素材正文",
                    content_hash=f"hash-{content_id}",
                    status="active",
                    review_status="pending",
                    meta={"origin": "wenshu_card", "card_id": "m01"},
                    embedding_model=model,
                )
                db.add(document)
                await db.flush()
                db.add(
                    ReferenceChunk(
                        document_id=document.id,
                        chunk_index=0,
                        content="公共素材正文",
                        content_hash=f"chunk-{content_id}",
                        embedding=VECTOR,
                        embedding_model=model,
                    )
                )
                await db.commit()

        asyncio.run(inner())

    run()


def match(client: TestClient, text: str, **overrides) -> dict:
    payload = {"text": text}
    payload.update(overrides)
    response = client.post(API, headers=STUDENT, json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def test_literal_personal_and_public_candidates_are_not_usage_claims(
    client: TestClient, configured
):
    material_id = create_material(client, STUDENT)
    card = seed_card(0, "m01", "苏轼与旷达", "苏轼在黄州写下《赤壁赋》。")

    body = match(client, "苏轼 旷达")

    assert body["meta"]["personalStatus"] == "pending"
    assert body["meta"]["publicStatus"] == "index_empty"
    assert body["meta"]["degraded"] is True
    assert body["meta"]["degradedReason"] == "index_pending"
    ids = {(row["scope"], row["materialId"]) for row in body["matches"]}
    assert ("personal", str(material_id)) in ids
    assert ("public", "m01") in ids
    for row in body["matches"]:
        assert row["matchedBy"] == "literal"
        assert row["denseScore"] is None and row["rerankScore"] is None
        assert "usedInText" not in row
        assert isinstance(row["type"], str)
    personal = next(row for row in body["matches"] if row["scope"] == "personal")
    assert personal["source"] == "《赤壁赋》"
    assert personal["verification"] == "unverified"
    assert card.verification_status == "pending"


def test_failed_personal_materials_are_excluded_from_literal_and_semantic(
    client: TestClient, configured, monkeypatch: pytest.MonkeyPatch
):
    material_id = create_material(client, STUDENT)
    seed_personal_chunk(material_id)

    def mark_failed():
        async def inner():
            async with SessionLocal() as db:
                material = await db.get(WritingMaterial, material_id)
                material.verification = "failed"
                await db.commit()

        asyncio.run(inner())

    mark_failed()
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: FakeProvider())

    body = match(client, "苏轼 旷达")

    assert body["meta"]["personalStatus"] == "ok"
    assert body["matches"] == []


def test_scope_public_marks_personal_not_requested(client: TestClient):
    create_material(client, STUDENT)
    body = match(client, "苏轼 旷达", scope="public")
    assert body["meta"]["personalStatus"] == "not_requested"
    assert all(row["scope"] == "public" for row in body["matches"])


def test_unconfigured_returns_literals_without_provider(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    class _NoKey:
        api_key = SecretStr("")
        embeddings_model = MODEL
        embedding_dim = DIM

    material_id = create_material(client, STUDENT)
    seed_personal_chunk(material_id)
    exploding = ExplodingClient()
    monkeypatch.setattr(material_matching, "memory_settings", lambda: _NoKey())
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: exploding)
    monkeypatch.setattr(reference_retrieval, "_provider_client", lambda: exploding)

    body = match(client, "苏轼 旷达")

    assert exploding.calls == 0
    assert body["meta"]["personalStatus"] == "unconfigured"
    assert body["meta"]["publicStatus"] == "unconfigured"
    assert body["meta"]["degraded"] is True
    assert body["meta"]["degradedReason"] == "unconfigured"
    assert [row["matchedBy"] for row in body["matches"]] == ["literal"]


def test_model_mismatch_is_degraded_and_zero_provider(
    client: TestClient, configured, monkeypatch: pytest.MonkeyPatch
):
    material_id = create_material(client, STUDENT)
    seed_personal_chunk(material_id, model="other/model")
    exploding = ExplodingClient()
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: exploding)

    body = match(client, "苏轼 旷达")

    assert exploding.calls == 0
    assert body["meta"]["personalStatus"] == "model_mismatch"
    assert body["meta"]["degraded"] is True
    assert body["meta"]["degradedReason"] == "embedding_model_mismatch"
    assert all(row["matchedBy"] == "literal" for row in body["matches"])


def test_pending_and_empty_index_are_not_degraded(
    client: TestClient, configured, monkeypatch: pytest.MonkeyPatch
):
    create_material(client, STUDENT)
    exploding = ExplodingClient()
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: exploding)

    body = match(client, "苏轼 旷达")
    assert body["meta"]["personalStatus"] == "pending"
    assert body["meta"]["degraded"] is True
    assert body["meta"]["degradedReason"] == "index_pending"
    assert exploding.calls == 0

    body = match(client, "苏轼 旷达", scope="public")
    assert body["meta"]["publicStatus"] == "index_empty"
    assert body["meta"]["degraded"] is True
    assert body["meta"]["degradedReason"] == "index_empty"


def test_semantic_personal_returns_real_scores(
    client: TestClient, configured, monkeypatch: pytest.MonkeyPatch
):
    material_id = create_material(client, STUDENT, title="伦勃朗", content="苦难与回应。")
    seed_personal_chunk(material_id)
    provider = FakeProvider()
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: provider)

    body = match(client, "zzz-semantic-query", scope="personal", limit=3)

    assert body["meta"]["personalStatus"] == "ok"
    assert len(body["matches"]) == 1
    row = body["matches"][0]
    assert row["materialId"] == str(material_id)
    assert row["matchedBy"] == "semantic"
    assert row["denseScore"] == pytest.approx(1.0)
    assert row["rerankScore"] == pytest.approx(0.77)
    assert provider.embed_calls == 1


def test_semantic_public_uses_live_card_detail(
    client: TestClient, configured, monkeypatch: pytest.MonkeyPatch
):
    card = seed_card(0, "m01", "伦勃朗", "夜巡被拒收，他选择继续凝视。")
    seed_reference(card.id)
    provider = FakeProvider()
    monkeypatch.setattr(reference_retrieval, "_provider_client", lambda: provider)

    body = match(client, "zzz-semantic-query", scope="public")

    assert body["meta"]["publicStatus"] == "ok"
    assert len(body["matches"]) == 1
    row = body["matches"][0]
    assert row["materialId"] == "m01"
    assert row["title"] == "伦勃朗"
    assert row["snippet"].startswith("夜巡被拒收")
    assert row["verification"] == "pending"
    assert row["denseScore"] == pytest.approx(1.0)
    assert row["rerankScore"] == pytest.approx(0.77)


def test_deleted_or_failed_public_cards_are_not_recalled(
    client: TestClient, configured, monkeypatch: pytest.MonkeyPatch
):
    card = seed_card(0, "m01", "伦勃朗", "夜巡被拒收。")
    seed_reference(card.id)
    provider = FakeProvider()
    monkeypatch.setattr(reference_retrieval, "_provider_client", lambda: provider)

    def remove():
        async def inner():
            async with SessionLocal() as db:
                row = await db.get(ContentItem, card.id)
                await db.delete(row)
                await db.commit()

        asyncio.run(inner())

    remove()
    body = match(client, "zzz-semantic-query", scope="public")
    assert body["meta"]["publicStatus"] == "index_empty"
    assert body["matches"] == []


def _user_id(uid: str) -> int:
    async def run():
        async with SessionLocal() as db:
            return await db.scalar(select(User.id).where(User.authentik_uid == uid))

    return asyncio.run(run())


def test_semantic_requires_material_ownership(
    client: TestClient, configured, monkeypatch: pytest.MonkeyPatch
):
    create_material(client, STUDENT)
    foreign_id = create_material(client, OTHER, title="别人的素材", content="不属于当前用户。")
    student_id = _user_id("uid-student")

    def seed_foreign_memory():
        async def inner():
            async with SessionLocal() as db:
                item = MemoryItem(
                    user_id=student_id,
                    kind="writing_material",
                    subject="chinese",
                    title="别人的素材",
                    content="不属于当前用户。",
                    source_type="writing_material",
                    source_id=str(foreign_id),
                    status="active",
                    active_revision=1,
                    latest_revision=1,
                    embedding_model=MODEL,
                )
                db.add(item)
                await db.flush()
                db.add(
                    MemoryChunk(
                        memory_id=item.id,
                        user_id=student_id,
                        revision=1,
                        chunk_index=0,
                        content=item.content,
                        token_count=5,
                        content_hash="foreign",
                        embedding=VECTOR,
                        embedding_model=MODEL,
                    )
                )
                await db.commit()

        asyncio.run(inner())

    seed_foreign_memory()
    provider = FakeProvider()
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: provider)
    body = match(client, "zzz-semantic-query", scope="personal")
    assert body["meta"]["personalStatus"] == "ok"
    assert body["matches"] == []


def test_rerank_failure_degrades_to_literals(
    client: TestClient, configured, monkeypatch: pytest.MonkeyPatch
):
    material_id = create_material(client, STUDENT)
    seed_personal_chunk(material_id)

    class FailingRerank(FakeProvider):
        async def rerank(self, query, documents, top_n=5):
            raise MemoryProviderError("MEM_UPSTREAM_UNAVAILABLE")

    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: FailingRerank())

    body = match(client, "苏轼 旷达")

    assert body["meta"]["personalStatus"] == "unavailable"
    assert body["meta"]["degraded"] is True
    assert body["meta"]["degradedReason"] == "rerank_unavailable"
    assert len(body["matches"]) == 1
    assert body["matches"][0]["matchedBy"] == "literal"


def test_request_validation_auth_and_rate_limit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    assert client.post(API, json={"text": "苏轼"}).status_code == 401
    assert client.post(API, headers=STUDENT, json={"text": ""}).status_code == 422
    assert client.post(API, headers=STUDENT, json={"text": "x" * 501}).status_code == 422
    assert (
        client.post(API, headers=STUDENT, json={"text": "苏轼", "scope": "bad"}).status_code
        == 422
    )
    assert client.post(API, headers=STUDENT, json={"text": "苏轼", "limit": 0}).status_code == 422
    assert client.post(API, headers=STUDENT, json={"text": "苏轼", "limit": 11}).status_code == 422

    monkeypatch.setattr("app.core.config.settings.memory_search_rate_per_minute", 1)
    assert client.post(API, headers=STUDENT, json={"text": "苏轼"}).status_code == 200
    limited = client.post(API, headers=STUDENT, json={"text": "苏轼"})
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "MATERIAL_MATCH_RATE_LIMITED"
    assert client.post(API, headers=OTHER, json={"text": "苏轼"}).status_code == 200
