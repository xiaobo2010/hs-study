import asyncio
import importlib
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models.jobs import Job
from app.models.reference import ReferenceChunk
from app.services import reference_retrieval
from app.workers import WorkerError, process_once
from app.workers import reference as worker
from tests.test_admin_references import OWNER, ROOT, Provider, create, index, search
from tests.conftest import auth_headers


@pytest.fixture(autouse=True)
def isolated_worker(monkeypatch):
    async def paused(interval_s=0.25, stop=None):
        await stop.wait()
    monkeypatch.setattr(importlib.import_module("app.main"), "worker_loop", paused)
    monkeypatch.setattr(worker, "_provider_client", Provider)


def detail(client, item):
    return client.get(f"{ROOT}/{item['id']}", headers=OWNER).json()


def enqueue(client, item, **kwargs):
    response = client.post(f"{ROOT}/{item['id']}/reindex", headers=OWNER, json={}, **kwargs)
    assert response.status_code == 202, response.text
    return response.json()


def run_job(job_id):
    async def run():
        async with SessionLocal() as db:
            job = await db.get(Job, job_id)
            return await worker.index_reference(db, job)
    return asyncio.run(run())


def test_reference_reindex_owner_cas_dedup_idempotency_and_success(client, monkeypatch):
    monkeypatch.setattr(reference_retrieval, "_provider_client", Provider)
    item = create(client)
    path = f"{ROOT}/{item['id']}/reindex"
    assert detail(client, item)["indexStatus"] == "unindexed"
    assert client.post(path, headers=auth_headers(), json={}).status_code == 403
    assert client.post(path, json={}).status_code == 401
    assert client.post(path, headers=OWNER, json={"expectedVersion": 999}).status_code == 409
    first = client.post(path, headers={**OWNER, "Idempotency-Key": "once"}, json={"expectedVersion": 1})
    assert first.status_code == 202
    accepted = first.json()
    assert enqueue(client, item)["jobId"] == accepted["jobId"]
    assert detail(client, item)["indexStatus"] == "pending"
    assert client.post(path, headers={**OWNER, "Idempotency-Key": "once"}, json={"expectedVersion": 1}).json() == accepted
    assert client.post(path, headers={**OWNER, "Idempotency-Key": "once"}, json={}).status_code == 422
    assert asyncio.run(process_once()) is True
    ready = detail(client, item)
    assert ready["indexStatus"] == "ready" and ready["indexError"] is None
    assert ready["embeddingModel"] == "BAAI/bge-m3" and ready["status"] == "active"
    assert client.get(ROOT, headers=OWNER).json()["items"][0]["indexStatus"] == "ready"
    assert search(client)["results"][0]["documentId"] == item["id"]
    async def check():
        async with SessionLocal() as db:
            job = await db.get(Job, accepted["jobId"])
            assert job.kind == "reference.index" and job.status == "done"
            chunks = (await db.scalars(select(ReferenceChunk))).all()
            assert len(chunks) == 1 and chunks[0].content == item["content"]
    asyncio.run(check())


def test_reference_reindex_concurrent_dedup_and_quota(client, monkeypatch):
    from app.routers import admin_references
    item = create(client)
    async def denied(*args):
        return False, 1, 1
    monkeypatch.setattr(admin_references.quota, "peek", denied)
    path = f"{ROOT}/{item['id']}/reindex"
    assert client.post(path, headers=OWNER, json={}).status_code == 429
    assert detail(client, item)["indexStatus"] == "unindexed"
    async def allowed(*args):
        return True, 0, 0
    monkeypatch.setattr(admin_references.quota, "peek", allowed)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post(path, headers=OWNER, json={}), range(2)))
    assert all(response.status_code == 202 for response in results)
    assert results[0].json()["jobId"] == results[1].json()["jobId"]


@pytest.mark.parametrize("had_index", [False, True])
def test_reference_reindex_failure_preserves_previous_index(client, monkeypatch, had_index):
    item = create(client)
    if had_index:
        index(item["id"])
    class FailedProvider:
        async def embed_texts(self, texts):
            raise RuntimeError("provider unavailable")
    monkeypatch.setattr(worker, "_provider_client", FailedProvider)
    enqueue(client, item)
    assert asyncio.run(process_once()) is True
    current = detail(client, item)
    assert current["indexStatus"] == "failed" and current["indexError"] == "REFERENCE_INDEX_FAILED"
    assert current["embeddingModel"] == ("BAAI/bge-m3" if had_index else None)
    async def check():
        async with SessionLocal() as db:
            chunks = (await db.scalars(select(ReferenceChunk))).all()
            assert len(chunks) == int(had_index)
    asyncio.run(check())
    monkeypatch.setattr(worker, "_provider_client", Provider)
    enqueue(client, item)
    assert asyncio.run(process_once()) is True
    assert detail(client, item)["indexStatus"] == "ready"


@pytest.mark.parametrize("change", ["edit", "remove"])
def test_reference_reindex_snapshot_rechecked_after_embedding(client, monkeypatch, change):
    item = create(client)
    job = enqueue(client, item)
    class RaceProvider(Provider):
        async def embed_texts(self, texts):
            from fastapi.testclient import TestClient
            from app.main import app
            with TestClient(app) as other:
                if change == "edit":
                    response = other.patch(f"{ROOT}/{item['id']}", headers=OWNER, json={"content": "编辑后的新正文"})
                else:
                    response = other.post(f"{ROOT}/{item['id']}/review", headers=OWNER, json={"decision": "remove"})
                assert response.status_code == 200, response.text
            return await super().embed_texts(texts)
    monkeypatch.setattr(worker, "_provider_client", RaceProvider)
    result = run_job(job["jobId"])
    assert result == {"skipped": True, "reason": "stale_reference"}
    current = detail(client, item)
    assert current["embeddingModel"] is None and current["indexStatus"] == "unindexed"
    if change == "edit":
        assert current["content"] == "编辑后的新正文"
    else:
        assert current["status"] == "quarantined" and current["reviewStatus"] == "removed"
        assert client.post(f"{ROOT}/{item['id']}/reindex", headers=OWNER, json={}).status_code == 409


def test_reference_reindex_invalid_embedding_is_atomic(client, monkeypatch):
    item = create(client)
    index(item["id"])
    class InvalidProvider:
        async def embed_texts(self, texts):
            return [[float("nan")] * 1024 for _ in texts]
    monkeypatch.setattr(worker, "_provider_client", InvalidProvider)
    job = enqueue(client, item)
    with pytest.raises(WorkerError):
        run_job(job["jobId"])
    current = detail(client, item)
    assert current["indexStatus"] == "failed" and current["indexError"] == "REFERENCE_INVALID_EMBEDDINGS"
    assert current["embeddingModel"] == "BAAI/bge-m3"
