import asyncio
import math

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.core.config import settings
from app.db.engine import SessionLocal
from app.models import MemoryChunk, MemoryItem
from tests.conftest import auth_headers

API = "/api/v1/memories"
GRAPH = f"{API}/graph"
STUDENT = auth_headers()
OTHER = auth_headers(uid="uid-other", username="other")

DIM = 1024
MODEL = "BAAI/bge-m3"


def vec(angle: float = 0.0) -> list[float]:
    return [math.cos(angle), math.sin(angle)] + [0.0] * (DIM - 2)


@pytest.fixture(autouse=True)
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


def create_memory(client: TestClient, headers: dict = STUDENT, title: str = "记忆", **overrides) -> int:
    payload = {"kind": "personal", "title": title, "content": f"{title}内容"}
    payload.update(overrides)
    response = client.post(API, headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def seed_chunks(
    memory_id: int,
    chunks: list[tuple[int, object]],
    *,
    revision: int = 1,
    model: str = MODEL,
    activate: bool = True,
    status: str = "active",
    chunk_user_id: int | None = None,
) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            item = await db.get(MemoryItem, memory_id)
            if activate:
                item.active_revision = revision
                item.status = status
            for chunk_index, vector in chunks:
                db.add(
                    MemoryChunk(
                        memory_id=memory_id,
                        user_id=chunk_user_id or item.user_id,
                        revision=revision,
                        chunk_index=chunk_index,
                        content="chunk",
                        token_count=5,
                        content_hash=f"seed-{memory_id}-{revision}-{chunk_index}",
                        embedding=vector,
                        embedding_model=model,
                    )
                )
            await db.commit()

    asyncio.run(run())


def update_item(memory_id: int, **values) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            await db.execute(update(MemoryItem).where(MemoryItem.id == memory_id).values(**values))
            await db.commit()

    asyncio.run(run())


def graph(client: TestClient, headers: dict = STUDENT, **params) -> dict:
    response = client.get(GRAPH, headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def edge_set(body: dict) -> set[tuple[int, int]]:
    return {(edge["source"], edge["target"]) for edge in body["edges"]}


def test_graph_contract_nodes_and_edges(client: TestClient):
    ids = [create_memory(client, title=f"记忆{index}") for index in range(3)]
    seed_chunks(ids[0], [(0, vec(0.0))])
    seed_chunks(ids[1], [(0, vec(0.0))])
    seed_chunks(ids[2], [(0, vec(math.pi / 2))])

    body = graph(client)
    assert body["total"] == 3
    assert body["truncated"] is False
    assert body["embeddingModel"] == MODEL
    assert body["minSimilarity"] == 0.65
    assert {node["id"] for node in body["nodes"]} == set(ids)
    for node in body["nodes"]:
        assert set(node) == {"id", "title", "kind", "subject", "status", "updatedAt", "indexed"}
        assert node["indexed"] is True
    assert edge_set(body) == {(min(ids[0], ids[1]), max(ids[0], ids[1]))}
    assert body["edges"][0]["similarity"] == pytest.approx(1.0)


def test_graph_threshold_and_parameter_validation(client: TestClient):
    first = create_memory(client, title="斜一")
    second = create_memory(client, title="斜二")
    seed_chunks(first, [(0, vec(0.0))])
    seed_chunks(second, [(0, vec(math.pi / 4))])

    assert edge_set(graph(client)) == {(min(first, second), max(first, second))}
    assert graph(client, minSimilarity=0.8)["edges"] == []

    for params in (
        {"limit": 0},
        {"limit": 151},
        {"neighbors": 0},
        {"neighbors": 9},
        {"minSimilarity": -0.1},
        {"minSimilarity": 1.1},
        {"minSimilarity": "nan"},
        {"minSimilarity": "inf"},
        {"kind": "bogus"},
        {"subject": "physics"},
    ):
        assert client.get(GRAPH, headers=STUDENT, params=params).status_code == 422, params


def test_graph_limit_filters_total_and_truncated(client: TestClient):
    personal = create_memory(client, title="个人")
    material = create_memory(
        client, title="素材", kind="writing_material", subject="chinese"
    )
    note = create_memory(client, title="笔记", kind="math_note", subject="math")

    body = graph(client, limit=2)
    assert body["total"] == 3
    assert body["truncated"] is True
    assert len(body["nodes"]) == 2

    exact = graph(client, limit=3)
    assert exact["truncated"] is False

    by_kind = graph(client, kind="math_note")
    assert by_kind["total"] == 1
    assert [node["id"] for node in by_kind["nodes"]] == [note]

    by_subject = graph(client, subject="chinese")
    assert by_subject["total"] == 1
    assert [node["id"] for node in by_subject["nodes"]] == [material]

    assert {node["id"] for node in graph(client)["nodes"]} == {personal, material, note}


def test_graph_edges_are_undirected_deduped_and_neighbor_capped(client: TestClient):
    ids = [create_memory(client, title=f"同向{index}") for index in range(4)]
    for memory_id in ids:
        seed_chunks(memory_id, [(0, vec(0.0))])

    one = graph(client, neighbors=1)
    pairs = [(edge["source"], edge["target"]) for edge in one["edges"]]
    assert len(pairs) == 3
    assert len(set(pairs)) == 3
    assert all(source < target for source, target in pairs)

    two = graph(client, neighbors=2)
    pairs = [(edge["source"], edge["target"]) for edge in two["edges"]]
    assert len(pairs) == 5
    assert len(set(pairs)) == 5
    assert all(source < target for source, target in pairs)


def test_graph_user_isolation_both_sides(client: TestClient):
    mine = create_memory(client, title="我的")
    theirs = create_memory(client, OTHER, title="别人的")
    seed_chunks(mine, [(0, vec(0.0))])
    seed_chunks(theirs, [(0, vec(0.0))])

    assert [node["id"] for node in graph(client)["nodes"]] == [mine]
    assert graph(client)["edges"] == []
    assert [node["id"] for node in graph(client, OTHER)["nodes"]] == [theirs]
    assert graph(client, OTHER)["edges"] == []


def test_graph_ignores_chunks_of_other_user(client: TestClient):
    mine = create_memory(client, title="我的")
    theirs = create_memory(client, OTHER, title="别人的")
    seed_chunks(mine, [(0, vec(0.0))])

    async def run() -> int:
        async with SessionLocal() as db:
            return await db.scalar(select(MemoryItem.user_id).where(MemoryItem.id == mine))

    mine_user_id = asyncio.run(run())
    seed_chunks(theirs, [(0, vec(0.0))], chunk_user_id=mine_user_id)

    assert graph(client)["edges"] == []
    assert not graph(client, OTHER)["nodes"][0]["indexed"]


def test_graph_requires_current_model_and_active_revision(client: TestClient):
    current = create_memory(client, title="当前")
    inactive = create_memory(client, title="旧版")
    old_model = create_memory(client, title="旧模型")
    both = create_memory(client, title="旧版旧模型")

    seed_chunks(current, [(0, vec(0.0))], revision=1)
    seed_chunks(inactive, [(0, vec(0.0))], revision=1, activate=False)
    update_item(inactive, active_revision=2, status="active")
    seed_chunks(old_model, [(0, vec(0.0))], revision=1, model="other-model")
    seed_chunks(both, [(0, vec(0.0))], revision=1, model="other-model", activate=False)
    update_item(both, active_revision=2, status="active")

    body = graph(client)
    indexed = {node["id"]: node["indexed"] for node in body["nodes"]}
    assert indexed == {current: True, inactive: False, old_model: False, both: False}
    assert body["edges"] == []


def test_graph_pending_and_failed_keep_previous_active_index(client: TestClient):
    pending = create_memory(client, title="待索引")
    failed = create_memory(client, title="失败保留")
    failed_empty = create_memory(client, title="失败无旧版")

    seed_chunks(pending, [(0, vec(0.0))], revision=1, status="pending")
    update_item(pending, latest_revision=2, status="pending")
    seed_chunks(failed, [(0, vec(0.0))], revision=1, status="failed")
    update_item(failed, latest_revision=3, status="failed")
    update_item(failed_empty, active_revision=1, latest_revision=2, status="failed")

    body = graph(client)
    indexed = {node["id"]: node["indexed"] for node in body["nodes"]}
    assert indexed[pending] is True
    assert indexed[failed] is True
    assert indexed[failed_empty] is False
    assert {node["status"] for node in body["nodes"]} == {"pending", "failed"}
    pair = (min(pending, failed), max(pending, failed))
    assert edge_set(body) == {pair}


def test_graph_invalid_vectors_are_isolated_and_skipped(client: TestClient):
    good = create_memory(client, title="正常")
    short = create_memory(client, title="维度错")
    nonfinite = create_memory(client, title="非有限")
    zero = create_memory(client, title="零向量")
    mixed = create_memory(client, title="混合")

    seed_chunks(good, [(0, vec(0.0))])
    seed_chunks(short, [(0, [0.5] * 10)])
    seed_chunks(nonfinite, [(0, [float("inf")] + [0.0] * (DIM - 1))])
    seed_chunks(zero, [(0, [0.0] * DIM)])
    seed_chunks(mixed, [(0, vec(0.0)), (1, [float("nan")] * DIM)])

    body = graph(client)
    indexed = {node["id"]: node["indexed"] for node in body["nodes"]}
    assert indexed[good] is True
    assert indexed[mixed] is True
    assert indexed[short] is False
    assert indexed[nonfinite] is False
    assert indexed[zero] is False
    assert edge_set(body) == {(min(good, mixed), max(good, mixed))}
    assert body["edges"][0]["similarity"] == pytest.approx(1.0)


def test_graph_samples_at_most_four_chunks_per_memory(client: TestClient):
    first = create_memory(client, title="多块")
    second = create_memory(client, title="单块")
    seed_chunks(
        first,
        [
            (0, vec(0.0)),
            (1, vec(0.0)),
            (2, vec(0.0)),
            (3, vec(0.0)),
            (4, vec(math.pi / 2)),
        ],
    )
    seed_chunks(second, [(0, vec(0.0))])

    body = graph(client)
    assert edge_set(body) == {(min(first, second), max(first, second))}
    assert body["edges"][0]["similarity"] == pytest.approx(1.0)


def test_graph_makes_no_ai_calls_and_no_writes(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    memory_id = create_memory(client, title="只读")
    seed_chunks(memory_id, [(0, vec(0.0))])

    async def explode(*args, **kwargs):
        raise AssertionError("graph must not call AI")

    monkeypatch.setattr("app.ai.memory_providers.MemoryProviderClient.embed_texts", explode)
    monkeypatch.setattr("app.ai.memory_providers.MemoryProviderClient.rerank", explode)

    async def snapshot():
        async with SessionLocal() as db:
            items = (
                await db.execute(
                    select(
                        MemoryItem.id,
                        MemoryItem.status,
                        MemoryItem.active_revision,
                        MemoryItem.updated_at,
                    ).order_by(MemoryItem.id)
                )
            ).all()
            chunks = await db.scalar(select(MemoryChunk.id).order_by(MemoryChunk.id))
            return [tuple(row) for row in items], chunks

    before = asyncio.run(snapshot())
    assert graph(client)["nodes"][0]["indexed"] is True
    assert asyncio.run(snapshot()) == before


def test_graph_rate_limited_per_user(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "memory_search_rate_per_minute", 2)
    assert client.get(GRAPH, headers=STUDENT).status_code == 200
    assert client.get(GRAPH, headers=STUDENT).status_code == 200
    limited = client.get(GRAPH, headers=STUDENT)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "MEMORY_RATE_LIMITED"
    assert client.get(GRAPH, headers=OTHER).status_code == 200
