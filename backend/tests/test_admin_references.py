import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from sqlalchemy import func, select, text

from app.ai.memory_providers import MemoryProviderError
from app.db.engine import SessionLocal
from app.models import AdminAuditLog
from app.models.reference import ReferenceChunk, ReferenceDocument
from app.services import reference_retrieval as retrieval
from tests.conftest import auth_headers

ROOT = "/api/v1/admin/references"
OWNER = auth_headers(uid="uid-owner", username="owner", groups="study-users,admins")
PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF"


def create(client, **values):
    response = client.post(ROOT, headers=OWNER, json={
        "title": "函数资料", "subject": "math", "content": "函数与方程", **values,
    })
    assert response.status_code == 201, response.text
    return response.json()


class Provider:
    async def embed_texts(self, texts):
        return [[1.0] + [0.0] * 1023 for _ in texts]

    async def rerank(self, query, documents, top_n=3):
        return [(index, 0.9) for index in range(min(top_n, len(documents)))]


def index(document_id, score=1.0):
    async def run():
        async with SessionLocal() as db:
            row = await db.get(ReferenceDocument, document_id)
            row.embedding_model = "BAAI/bge-m3"
            db.add(ReferenceChunk(document_id=row.id, chunk_index=0, content=row.content,
                                  content_hash=row.content_hash, embedding_model=row.embedding_model,
                                  embedding=[score, (1 - score ** 2) ** 0.5] + [0.0] * 1022))
            await db.commit()
    asyncio.run(run())


def search(client):
    response = client.post("/api/v1/references/search", headers=auth_headers(), json={"query": "函数", "subject": "math"})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("method,path,body", [
    ("GET", "", None), ("POST", "", {"title": "a", "subject": "math", "content": "b"}),
    ("GET", "/1", None), ("PATCH", "/1", {"title": "changed"}),
    ("POST", "/1/review", {"decision": "remove"}), ("POST", "/1/file", None), ("GET", "/1/file", None),
])
def test_admin_references_require_owner(client, method, path, body):
    assert client.request(method, ROOT + path, json=body).status_code == 401
    assert client.request(method, ROOT + path, headers=auth_headers(), json=body).status_code == 403


def test_admin_references_create_patch_version_and_audit(client):
    item = create(client)
    assert item["status"] == "active" and item["reviewStatus"] == "pending"
    assert item["sourceUrl"] == "" and item["version"] == 1 and not item["hasFile"]
    assert item["contentHash"] == hashlib.sha256("函数与方程".encode()).hexdigest()
    index(item["id"])
    path = f"{ROOT}/{item['id']}"
    current = client.get(path, headers=OWNER).json()
    patched = client.patch(path, headers=OWNER, json={"content": "新函数资料", "sourceUrl": None, "expectedVersion": current["version"]})
    assert patched.status_code == 200, patched.text
    assert patched.json()["version"] == current["version"] + 1
    assert patched.json()["embeddingModel"] is None
    assert client.patch(path, headers=OWNER, json={"title": "stale", "expectedVersion": 1}).status_code == 409
    assert client.patch(path, headers=OWNER, json={"status": "active"}).status_code == 422
    assert client.patch(path, headers=OWNER, json={"content": None}).status_code == 422
    assert client.patch(path, headers=OWNER, json={"title": "   "}).status_code == 422
    assert client.post(ROOT, headers=OWNER, json={"title": "duplicate", "subject": "math", "content": "x", "sourceKey": item["sourceKey"]}).status_code == 409

    async def check():
        async with SessionLocal() as db:
            assert await db.scalar(select(func.count()).select_from(ReferenceChunk)) == 0
            logs = (await db.scalars(select(AdminAuditLog))).all()
            assert {row.action for row in logs} >= {"reference.create", "reference.patch", "reference.read"}
            audit = next(row for row in logs if row.action == "reference.patch")
            assert audit.before["content"] == "函数与方程" and audit.after["content"] == "新函数资料"
    asyncio.run(check())


def test_admin_references_review_filters_search(client, monkeypatch):
    monkeypatch.setattr(retrieval, "_provider_client", Provider)
    item = create(client)
    index(item["id"])
    assert search(client)["results"][0]["reviewStatus"] == "pending"
    path = f"{ROOT}/{item['id']}/review"
    removed = client.post(path, headers=OWNER, json={"decision": "remove", "note": "不适用"})
    assert removed.status_code == 200
    assert removed.json()["status"] == "quarantined" and removed.json()["reviewStatus"] == "removed"
    assert removed.json()["reviewNote"] == "不适用" and removed.json()["reviewedBy"]
    assert search(client)["results"] == []
    assert client.post(path, headers=OWNER, json={"decision": "retain", "expectedVersion": 1}).status_code == 409
    retained = client.post(path, headers=OWNER, json={"decision": "retain", "expectedVersion": removed.json()["version"]})
    assert retained.status_code == 200
    assert retained.json()["status"] == "active" and retained.json()["reviewStatus"] == "retained"
    assert search(client)["results"][0]["reviewStatus"] == "retained"


def test_admin_references_concurrent_patch_uses_compare_and_swap(client):
    item = create(client)
    def patch(title):
        return client.patch(f"{ROOT}/{item['id']}", headers=OWNER, json={"title": title, "expectedVersion": 1})
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(patch, ("title-a", "title-b")))
    assert sorted(response.status_code for response in responses) == [200, 409]
    assert client.get(f"{ROOT}/{item['id']}", headers=OWNER).json()["version"] == 2


@pytest.mark.parametrize("degraded", [False, True])
def test_admin_references_low_scores_never_injected(client, monkeypatch, degraded):
    class SearchProvider(Provider):
        async def rerank(self, query, documents, top_n=3):
            if degraded:
                raise MemoryProviderError("unavailable")
            return await super().rerank(query, documents, top_n)
    monkeypatch.setattr(retrieval, "_provider_client", SearchProvider)
    low = create(client, title="无关资料")
    high = create(client, title="相关资料")
    index(low["id"], 0.2)
    index(high["id"], 0.8)
    result = search(client)
    assert [row["documentId"] for row in result["results"]] == [high["id"]]
    assert result["degraded"] is degraded


def test_admin_references_pdf_preview_download_and_validation(client, monkeypatch):
    item = create(client)
    path = f"{ROOT}/{item['id']}/file"
    assert client.get(path, headers=OWNER).status_code == 404
    for mime, data in [("text/plain", PDF), ("application/octet-stream", PDF), ("application/pdf", b"not pdf")]:
        assert client.post(path, headers=OWNER, files={"file": ("资料.pdf", data, mime)}).status_code == 415
    from app.routers import admin_references
    monkeypatch.setattr(admin_references, "MAX_PDF_SIZE", 100)
    assert client.post(path, headers=OWNER, files={"file": ("资料.pdf", PDF + b"x" * 100, "application/pdf")}).status_code == 413
    upload = client.post(path, headers=OWNER, files={"file": ("中文资料.pdf", PDF, "application/pdf")})
    assert upload.status_code == 200, upload.text
    assert upload.json()["hasFile"] and upload.json()["fileSize"] == len(PDF)
    assert upload.json()["fileName"] == "中文资料.pdf" and upload.json()["version"] == 2
    stale = client.post(path, headers=OWNER, data={"expectedVersion": "1"}, files={"file": ("覆盖.pdf", PDF + b"changed", "application/pdf")})
    assert stale.status_code == 409
    assert client.get(path, headers=OWNER).content == PDF
    assert client.post(path, headers=OWNER, data={"expectedVersion": "2"}, files={"file": ("中文资料.pdf", PDF, "application/pdf")}).status_code == 200
    for download, disposition in [("false", "inline"), ("true", "attachment")]:
        response = client.get(path, headers=OWNER, params={"download": download})
        assert response.status_code == 200 and response.content == PDF
        assert response.headers["content-disposition"].startswith(disposition)
        assert "filename*=UTF-8''" + quote("中文资料.pdf") in response.headers["content-disposition"]
        assert response.headers["x-content-type-options"] == "nosniff"
    assert client.get(path, headers=auth_headers()).status_code == 403
    assert client.get(ROOT, headers=OWNER).json()["items"][0]["hasFile"]
    assert client.post(f"{ROOT}/{item['id']}/review", headers=OWNER, json={"decision": "remove"}).status_code == 200
    assert client.get(path, headers=auth_headers()).status_code == 403
    assert client.get(path, headers=OWNER).content == PDF


def test_admin_references_pagination_and_filters(client):
    ids = [create(client, title=f"资料{i}", subject="math" if i % 2 else "english")["id"] for i in range(5)]
    first = client.get(ROOT, headers=OWNER, params={"limit": 2}).json()
    assert [row["id"] for row in first["items"]] == ids[::-1][:2]
    create(client, title="new")
    second = client.get(ROOT, headers=OWNER, params={"limit": 100, "cursor": first["nextCursor"]}).json()
    assert [row["id"] for row in second["items"]] == ids[::-1][2:] and second["nextCursor"] is None
    filtered = client.get(ROOT, headers=OWNER, params={"subject": "math", "q": "资料"}).json()
    assert len(filtered["items"]) == 2
    assert client.get(ROOT, headers=OWNER, params={"q": "%"}).json()["items"] == []
    for params in ({"cursor": "-1"}, {"cursor": "0"}, {"cursor": "１２"}, {"limit": 101}):
        assert client.get(ROOT, headers=OWNER, params=params).status_code == 422


def test_admin_references_context_failure_does_not_break_caller_transaction(client, monkeypatch):
    async def broken(db, *args):
        await db.execute(text("SELECT * FROM missing_reference_table"))
    monkeypatch.setattr(retrieval, "search_references", broken)
    async def check():
        async with SessionLocal() as db:
            assert await retrieval.reference_context(db, "函数", "math") is None
            assert await db.scalar(select(func.count()).select_from(ReferenceDocument)) == 0
            await db.commit()
    asyncio.run(check())


def test_admin_references_import_hash_and_removed_is_not_reactivated(client, monkeypatch, tmp_path):
    path = Path(__file__).resolve().parents[2] / "scripts" / "import_references.py"
    spec = importlib.util.spec_from_file_location("reference_import_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "MemoryProviderClient", Provider)
    source = tmp_path / "references.jsonl"
    source.write_text(json.dumps({"source_key": "source", "subject": "math", "title": "资料", "content": "正文", "content_hash": "untrusted", "status": "quarantined"}))
    args = SimpleNamespace(input=str(source), no_embeddings=True)
    asyncio.run(module.run(args))
    row = client.get(ROOT, headers=OWNER).json()["items"][0]
    assert row["status"] == "active" and row["reviewStatus"] == "pending"
    detail = client.get(f"{ROOT}/{row['id']}", headers=OWNER).json()
    assert detail["contentHash"] == hashlib.sha256("正文".encode()).hexdigest()
    client.post(f"{ROOT}/{row['id']}/review", headers=OWNER, json={"decision": "remove"})
    asyncio.run(module.run(args))
    row = client.get(f"{ROOT}/{row['id']}", headers=OWNER).json()
    assert row["status"] == "quarantined" and row["reviewStatus"] == "removed"
