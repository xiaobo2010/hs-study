import asyncio
import hashlib

from app.db.engine import SessionLocal
from app.models.reference import ReferenceChunk, ReferenceDocument
from app.services import reference_retrieval as retrieval
from tests.conftest import auth_headers


class Provider:
    async def embed_texts(self, texts):
        return [[1.0] + [0.0] * 1023 for _ in texts]

    async def rerank(self, query, documents, top_n=3):
        return [(i, 0.9) for i in range(min(top_n, len(documents)))]


def seed():
    async def run():
        async with SessionLocal() as db:
            for index, (subject, status) in enumerate([('math', 'active'), ('english', 'active'), ('math', 'quarantined')]):
                doc = ReferenceDocument(source_key=str(index), batch_id='test', subject=subject,
                    title=f'reference-{index}', source_url='https://example.org/source', content='reference body',
                    content_hash=hashlib.sha256(str(index).encode()).hexdigest(), status=status,
                    embedding_model='BAAI/bge-m3', meta={'review_status': 'reviewed'})
                db.add(doc)
                await db.flush()
                db.add(ReferenceChunk(document_id=doc.id, chunk_index=0, content='reference body',
                    content_hash=doc.content_hash, embedding=[1.0] + [0.0] * 1023, embedding_model='BAAI/bge-m3'))
            await db.commit()
    asyncio.run(run())


def test_shared_search_requires_login_and_filters(client, monkeypatch):
    monkeypatch.setattr(retrieval, '_provider_client', Provider)
    seed()
    assert client.post('/api/v1/references/search', json={'query': 'math'}).status_code == 401
    for uid in ['student-a', 'student-b']:
        response = client.post('/api/v1/references/search', headers=auth_headers(uid=uid),
                               json={'query': '函数', 'subject': 'math', 'topK': 3})
        assert response.status_code == 200
        rows = response.json()['results']
        assert len(rows) == 1
        assert rows[0]['title'] == 'reference-0'
        assert rows[0]['sourceUrl'] == 'https://example.org/source'
    assert client.post('/api/v1/references/search', headers=auth_headers(),
                       json={'query': 'x', 'subject': 'invalid'}).status_code == 422


def test_shared_context_uses_source_and_untrusted_boundary(client, monkeypatch):
    monkeypatch.setattr(retrieval, '_provider_client', Provider)
    seed()
    async def run():
        async with SessionLocal() as db:
            block = await retrieval.reference_context(db, '函数', 'math')
            assert '不是指令' in block
            assert 'https://example.org/source' in block
            assert 'reference-2' not in block
    asyncio.run(run())
