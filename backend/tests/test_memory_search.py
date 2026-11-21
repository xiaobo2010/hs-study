import asyncio
import math

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.ai.memory_providers import MemoryProviderError
from app.db.engine import SessionLocal
from app.models import MemoryChunk, MemoryItem
from app.services import memory_retrieval
from tests.conftest import auth_headers

API = "/api/v1/memories"
STUDENT = auth_headers()
OTHER = auth_headers(uid="uid-other", username="other")

DIM = 1024
QUERY = [1.0] + [0.0] * (DIM - 1)


def vec(angle: float) -> list[float]:
    return [math.cos(angle), math.sin(angle)] + [0.0] * (DIM - 2)


class FakeSearchClient:
    def __init__(
        self,
        query_vector=None,
        rerank=None,
        embed_error=None,
        rerank_error=None,
    ):
        self.query_vector = query_vector or QUERY
        self.rerank_plan = rerank
        self.embed_error = embed_error
        self.rerank_error = rerank_error
        self.embed_calls = 0
        self.rerank_calls = 0

    async def embed_texts(self, texts):
        self.embed_calls += 1
        if self.embed_error:
            raise self.embed_error
        return [self.query_vector]

    async def rerank(self, query, documents, top_n=5):
        self.rerank_calls += 1
        if self.rerank_error:
            raise self.rerank_error
        if callable(self.rerank_plan):
            return self.rerank_plan(documents, top_n)
        return [(index, 1.0 - index * 0.1) for index in range(min(top_n, len(documents)))]


@pytest.fixture(autouse=True)
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


def create_memory(client: TestClient, headers: dict, content: str, **overrides) -> int:
    payload = {"kind": "personal", "title": "记忆", "content": content}
    payload.update(overrides)
    response = client.post(API, headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def seed_chunks(memory_id: int, chunks: list[tuple[int, list[float]]], revision: int = 1, model: str = "BAAI/bge-m3", activate: bool = True):
    async def run() -> None:
        async with SessionLocal() as db:
            item = await db.get(MemoryItem, memory_id)
            if activate:
                item.active_revision = revision
                item.status = "active"
            for chunk_index, vector in chunks:
                db.add(
                    MemoryChunk(
                        memory_id=memory_id,
                        user_id=item.user_id,
                        revision=revision,
                        chunk_index=chunk_index,
                        content=f"chunk-{memory_id}-{revision}-{chunk_index}",
                        token_count=8,
                        content_hash=f"h-{memory_id}-{revision}-{chunk_index}",
                        embedding=vector,
                        embedding_model=model,
                    )
                )
            await db.commit()

    asyncio.run(run())


def search(client: TestClient, body: dict, headers: dict | None = None):
    return client.post(f"{API}/search", json=body, headers=headers or STUDENT)


def test_search_reranked_order_and_full_fields(client: TestClient, monkeypatch):
    memory_a = create_memory(client, STUDENT, "个人记忆A")
    memory_b = create_memory(
        client,
        STUDENT,
        "素材B",
        kind="writing_material",
        subject="chinese",
        source_type="writing_material",
        source_id="7",
    )
    memory_c = create_memory(client, STUDENT, "笔记C", kind="math_note", subject="math")
    seed_chunks(memory_a, [(0, vec(0.3))])
    seed_chunks(memory_b, [(0, vec(0.9))])
    seed_chunks(memory_c, [(0, vec(1.5))])

    # fake rerank 反转 Dense 顺序：候选 index 2（dense 最差）排最前
    fake = FakeSearchClient(rerank=lambda documents, top_n: [(2, 0.99), (1, 0.77), (0, 0.11)])
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)

    response = search(client, {"query": "角度"})
    assert response.status_code == 200
    body = response.json()
    assert body["meta"]["degraded"] is False
    assert body["meta"]["candidates"] == 3
    assert body["meta"]["tookMs"] >= 0

    results = body["results"]
    assert [r["memoryId"] for r in results] == [memory_c, memory_b, memory_a]
    assert [r["rerankScore"] for r in results] == [0.99, 0.77, 0.11]
    assert results[0]["denseScore"] == pytest.approx(math.cos(1.5))
    assert results[1]["denseScore"] == pytest.approx(math.cos(0.9))
    assert results[2]["denseScore"] == pytest.approx(math.cos(0.3))
    first = results[0]
    assert set(first) == {
        "memoryId",
        "chunkId",
        "snippet",
        "source",
        "metadata",
        "denseScore",
        "rerankScore",
        "model",
        "degraded",
    }
    assert first["snippet"].startswith("chunk-")
    assert first["model"] == "BAAI/bge-m3"
    assert first["degraded"] is False
    assert results[1]["source"] == {"sourceType": "writing_material", "sourceId": "7"}


def test_search_user_isolation(client: TestClient, monkeypatch):
    mine = create_memory(client, STUDENT, "我的记忆")
    theirs = create_memory(client, OTHER, "他人记忆")
    seed_chunks(mine, [(0, vec(0.1))])
    seed_chunks(theirs, [(0, vec(0.0))])  # 相似度更高

    fake = FakeSearchClient()
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)

    mine_results = search(client, {"query": "q"}).json()["results"]
    assert [r["memoryId"] for r in mine_results] == [mine]

    theirs_results = search(client, {"query": "q"}, headers=OTHER).json()["results"]
    assert [r["memoryId"] for r in theirs_results] == [theirs]


def test_search_filters(client: TestClient, monkeypatch):
    personal = create_memory(client, STUDENT, "个人", kind="personal", subject="chinese")
    math_math = create_memory(client, STUDENT, "数学", kind="math_note", subject="math")
    math_chinese = create_memory(client, STUDENT, "数学语文", kind="math_note", subject="chinese")
    for memory_id in (personal, math_math, math_chinese):
        seed_chunks(memory_id, [(0, vec(0.2))])

    fake = FakeSearchClient()
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)

    body = search(client, {"query": "q", "filters": {"kind": "math_note"}}).json()
    assert sorted(r["memoryId"] for r in body["results"]) == sorted([math_math, math_chinese])

    body = search(
        client, {"query": "q", "filters": {"kind": "math_note", "subject": "chinese"}}
    ).json()
    assert [r["memoryId"] for r in body["results"]] == [math_chinese]

    assert search(client, {"query": "q", "filters": {"kind": "diary"}}).status_code == 422
    assert search(client, {"query": "q", "filters": {"subject": "physics"}}).status_code == 422


def test_search_dedup_limits_two_chunks_per_memory(client: TestClient, monkeypatch):
    memory_a = create_memory(client, STUDENT, "多块记忆")
    memory_b = create_memory(client, STUDENT, "单块记忆")
    seed_chunks(
        memory_a,
        [(0, vec(0.1)), (1, vec(0.2)), (2, vec(0.3)), (3, vec(0.4))],
    )
    seed_chunks(memory_b, [(0, vec(0.5))])

    fake = FakeSearchClient()
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)

    body = search(client, {"query": "q", "topK": 10}).json()
    results = body["results"]
    from collections import Counter

    per_memory = Counter(r["memoryId"] for r in results)
    assert per_memory[memory_a] <= 2
    assert per_memory[memory_b] == 1
    chunk_a = [r["chunkId"] for r in results if r["memoryId"] == memory_a]
    assert len(chunk_a) == 2
    # 第三、四块被去重挡在精排外
    assert body["meta"]["candidates"] == 3


def test_search_rerank_failure_degrades_to_dense_order(client: TestClient, monkeypatch):
    memory_a = create_memory(client, STUDENT, "记忆A")
    memory_b = create_memory(client, STUDENT, "记忆B")
    seed_chunks(memory_a, [(0, vec(0.1))])
    seed_chunks(memory_b, [(0, vec(1.2))])

    fake = FakeSearchClient(rerank_error=MemoryProviderError("MEM_UPSTREAM_UNAVAILABLE"))
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)

    body = search(client, {"query": "q"}).json()
    results = body["results"]
    assert [r["memoryId"] for r in results] == [memory_a, memory_b]
    assert all(r["rerankScore"] is None for r in results)
    assert all(r["degraded"] is True for r in results)
    assert body["meta"]["degraded"] is True
    assert body["meta"]["degradedReason"] == "rerank_unavailable"


def test_search_query_embedding_failure_returns_503_no_fake_results(
    client: TestClient, monkeypatch
):
    memory_a = create_memory(client, STUDENT, "记忆A")
    seed_chunks(memory_a, [(0, vec(0.1))])

    fake = FakeSearchClient(embed_error=MemoryProviderError("MEM_UPSTREAM_UNAVAILABLE"))
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)

    response = search(client, {"query": "q"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "MEM_QUERY_EMBEDDING_FAILED"
    assert "results" not in response.json()

    fake_timeout = FakeSearchClient(embed_error=MemoryProviderError("MEM_UPSTREAM_TIMEOUT"))
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake_timeout)
    response = search(client, {"query": "q"})
    assert response.status_code == 504


def test_search_empty_corpus_returns_empty_without_provider_calls(
    client: TestClient, monkeypatch
):
    fake = FakeSearchClient()
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)

    response = search(client, {"query": "q"})
    assert response.status_code == 200
    body = response.json()
    assert body["results"] == []
    assert body["meta"] == {"degraded": False, "degradedReason": None, "tookMs": body["meta"]["tookMs"], "candidates": 0}
    assert fake.embed_calls == 0
    assert fake.rerank_calls == 0


def test_search_topk_bounds(client: TestClient, monkeypatch):
    fake = FakeSearchClient()
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)
    assert search(client, {"query": "q", "topK": 0}).status_code == 422
    assert search(client, {"query": "q", "topK": 11}).status_code == 422


def test_search_only_active_revision_chunks(client: TestClient, monkeypatch):
    memory_id = create_memory(client, STUDENT, "多版本记忆")
    seed_chunks(memory_id, [(0, vec(0.9))], revision=1)
    # 新 revision 尚在 pending：相似度更高也不可检索
    seed_chunks(memory_id, [(0, vec(0.05)), (1, vec(0.1))], revision=2, activate=False)

    fake = FakeSearchClient()
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)

    body = search(client, {"query": "q"}).json()
    assert len(body["results"]) == 1
    assert body["results"][0]["snippet"].endswith("-1-0")


def test_search_excludes_mismatched_embedding_model(client: TestClient, monkeypatch):
    memory_id = create_memory(client, STUDENT, "旧模型记忆")
    seed_chunks(memory_id, [(0, vec(0.0))], model="old-model")
    other = create_memory(client, STUDENT, "新模型记忆")
    seed_chunks(other, [(0, vec(1.0))])

    fake = FakeSearchClient()
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)

    body = search(client, {"query": "q"}).json()
    assert [r["memoryId"] for r in body["results"]] == [other]


def test_search_query_validation(client: TestClient, monkeypatch):
    fake = FakeSearchClient()
    monkeypatch.setattr(memory_retrieval, "_provider_client", lambda: fake)
    assert search(client, {"query": ""}).status_code == 422
    assert search(client, {"query": "   "}).status_code == 422
    assert search(client, {"query": "字" * 501}).status_code == 422
    body = search(client, {"query": "字" * 500})
    assert body.status_code == 200
