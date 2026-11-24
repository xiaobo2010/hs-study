import asyncio
import hashlib

from app.ai.memory_config import memory_settings
from app.db.engine import SessionLocal
from app.models.reference import ReferenceChunk, ReferenceDocument
from app.services import reference_retrieval as retrieval
from tests.conftest import auth_headers

CURRENT_MODEL = memory_settings().embeddings_model
OTHER_MODEL = "other/embedding-model"


class Provider:
    async def embed_texts(self, texts):
        return [[1.0] + [0.0] * 1023 for _ in texts]

    async def rerank(self, query, documents, top_n=3):
        return [(i, 0.9) for i in range(min(top_n, len(documents)))]


def _seed(docs: list[dict]) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            for index, item in enumerate(docs):
                content_hash = hashlib.sha256(f"drift-{index}".encode()).hexdigest()
                model = item.get("model", OTHER_MODEL)
                doc_model = item.get("doc_model", model)
                chunk_model = item.get("chunk_model", model)
                doc = ReferenceDocument(
                    source_key=f"drift-{index}",
                    batch_id="drift",
                    subject=item.get("subject", "math"),
                    title=f"drift-{index}",
                    source_url="https://example.org/drift",
                    content="drift body",
                    content_hash=content_hash,
                    status=item.get("status", "active"),
                    embedding_model=doc_model,
                    meta={"review_status": "reviewed"},
                )
                db.add(doc)
                await db.flush()
                db.add(
                    ReferenceChunk(
                        document_id=doc.id,
                        chunk_index=0,
                        content="drift body",
                        content_hash=content_hash,
                        embedding=[1.0] + [0.0] * 1023,
                        embedding_model=chunk_model,
                    )
                )
            await db.commit()

    asyncio.run(run())


def _search(client) -> dict:
    response = client.post(
        "/api/v1/references/search",
        headers=auth_headers(),
        json={"query": "函数", "subject": "math", "topK": 3},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_empty_library_is_not_reported_as_drift(client):
    body = _search(client)
    assert body["results"] == []
    assert body["degraded"] is False
    assert body["degraded_reason"] is None


def test_other_model_chunks_report_embedding_model_mismatch(client):
    _seed([{"model": OTHER_MODEL}])

    body = _search(client)
    assert body["results"] == []
    assert body["degraded"] is True
    assert body["degraded_reason"] == "embedding_model_mismatch"


def test_inactive_other_model_docs_do_not_report_drift(client):
    _seed([{"model": OTHER_MODEL, "status": "quarantined"}])

    body = _search(client)
    assert body["degraded"] is False
    assert body["degraded_reason"] is None


def test_other_subject_other_model_chunks_do_not_report_drift(client):
    _seed([{"model": OTHER_MODEL, "subject": "chinese"}])

    body = _search(client)
    assert body["results"] == []
    assert body["degraded"] is False
    assert body["degraded_reason"] is None


def test_document_model_drift_with_current_chunks_reports_mismatch(client):
    _seed([{"doc_model": OTHER_MODEL, "chunk_model": CURRENT_MODEL}])

    body = _search(client)
    assert body["results"] == []
    assert body["degraded"] is True
    assert body["degraded_reason"] == "embedding_model_mismatch"


def test_current_model_chunks_remain_searchable(client, monkeypatch):
    monkeypatch.setattr(retrieval, "_provider_client", Provider)
    _seed([{"model": CURRENT_MODEL}])

    body = _search(client)
    assert [row["title"] for row in body["results"]] == ["drift-0"]
    assert body["degraded"] is False
    assert body["degraded_reason"] is None
