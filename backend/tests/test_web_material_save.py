import asyncio

import pytest
from sqlalchemy import func, select

from app.core import idempotency
from app.db.engine import SessionLocal
from app.models import ContentItem, Job, MemoryItem, WritingMaterial
from tests.conftest import auth_headers

API = "/api/v1/chinese/materials"
LIBRARY_API = "/api/v1/me/library"
STUDENT = auth_headers()
OTHER = auth_headers(uid="uid-other", username="other")
WEB_URL = "https://example.com/articles/sushi"


@pytest.fixture(autouse=True)
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


def _run(coro):
    return asyncio.run(coro)


def _count(model, *where) -> int:
    async def run():
        async with SessionLocal() as db:
            stmt = select(func.count()).select_from(model)
            if where:
                stmt = stmt.where(*where)
            return int(await db.scalar(stmt) or 0)

    return _run(run())


def _material_row(material_id: int):
    async def run():
        async with SessionLocal() as db:
            row = await db.get(WritingMaterial, material_id)
            if row is None:
                return None
            return (row.id, row.user_id, row.origin, row.source, row.content, row.verification)

    return _run(run())


def _memory_meta(material_id: int):
    async def run():
        async with SessionLocal() as db:
            item = await db.scalar(
                select(MemoryItem).where(
                    MemoryItem.source_type == "writing_material",
                    MemoryItem.source_id == str(material_id),
                )
            )
            return dict(item.meta or {}) if item is not None else None

    return _run(run())


def _index_jobs() -> int:
    return _count(Job, Job.kind == "memory.index")


def _library_tokens(client, headers) -> set[str]:
    response = client.get(f"{LIBRARY_API}?kind=writing_material", headers=headers)
    assert response.status_code == 200, response.text
    return {item["id"] for item in response.json()["items"]}


def self_payload(**overrides) -> dict:
    base = {
        "kind": "event",
        "title": "自己整理的素材",
        "content": "自己整理的素材内容。",
        "themes": ["成长"],
    }
    base.update(overrides)
    return base


def web_payload(**overrides) -> dict:
    base = {
        "kind": "quote",
        "title": "网页搜索结果",
        "content": "苏轼在黄州写下《赤壁赋》，以旷达化解困顿。",
        "themes": ["旷达"],
        "angles": ["逆境"],
        "source": WEB_URL,
        "note": "来自网页搜索",
        "origin": "web",
    }
    base.update(overrides)
    return base


def test_web_material_saves_origin_unverified_and_memory_source(client):
    response = client.post(API, headers=STUDENT, json=web_payload())
    assert response.status_code == 200, response.text
    material = response.json()
    assert material["origin"] == "web"
    assert material["verification"] == "unverified"
    assert material["source"] == WEB_URL

    row = _material_row(material["id"])
    assert row[2:] == ("web", WEB_URL, web_payload()["content"], "unverified")

    meta = _memory_meta(material["id"])
    assert meta["source"] == WEB_URL
    assert meta["verification"] == "unverified"
    assert meta["themes"] == ["旷达"]
    assert _index_jobs() == 1

    assert _count(ContentItem) == 0
    assert f"writing_material:{material['id']}" in _library_tokens(client, STUDENT)
    assert _library_tokens(client, OTHER) == set()

    stranger = client.patch(
        f"{API}/{material['id']}", headers=OTHER, json={"title": "偷改"}
    )
    assert stranger.status_code == 404
    assert stranger.json()["error"]["code"] == "material_not_found"


def test_web_material_verification_cannot_be_overridden_and_origin_is_validated(client):
    created = client.post(API, headers=STUDENT, json=web_payload(verification="verified"))
    assert created.status_code == 200, created.text
    assert created.json()["verification"] == "unverified"

    invalid = client.post(API, headers=STUDENT, json=web_payload(origin="library"))
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"
    assert _count(WritingMaterial) == 1


@pytest.mark.parametrize(
    "source",
    [
        None,
        "",
        "http://localhost/article",
        "http://127.0.0.1/article",
        "http://10.0.0.1/article",
        "https://user:pass@example.com/article",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://example.com/article\nnext",
    ],
)
def test_web_material_rejects_unsafe_source(client, source):
    payload = web_payload()
    payload["source"] = source
    response = client.post(API, headers=STUDENT, json=payload)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "material_source_invalid"
    assert _count(WritingMaterial) == 0
    assert _count(MemoryItem) == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", "   "),
        ("content", "  \n "),
    ],
)
def test_web_material_rejects_blank_title_or_content(client, field, value):
    payload = web_payload()
    payload[field] = value
    response = client.post(API, headers=STUDENT, json=payload)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "material_content_required"
    assert _count(WritingMaterial) == 0
    assert _count(MemoryItem) == 0


def test_self_material_keeps_empty_input_acceptance(client):
    response = client.post(API, headers=STUDENT, json=self_payload(title="", content=""))
    assert response.status_code == 200, response.text
    assert response.json()["origin"] == "self"


def test_web_exact_source_content_replay_dedupes_but_other_excerpts_are_allowed(client):
    first = client.post(API, headers=STUDENT, json=web_payload()).json()

    replay = client.post(API, headers=STUDENT, json=web_payload())
    assert replay.status_code == 200
    assert replay.json()["id"] == first["id"]
    assert _count(WritingMaterial) == 1
    assert _index_jobs() == 1

    idempotency.reset_store()
    reloaded = client.post(API, headers=STUDENT, json=web_payload())
    assert reloaded.status_code == 200
    assert reloaded.json()["id"] == first["id"]
    assert _count(WritingMaterial) == 1
    assert _index_jobs() == 1

    different_excerpt = client.post(
        API,
        headers=STUDENT,
        json=web_payload(content=web_payload()["content"] + "补充一句。"),
    )
    assert different_excerpt.status_code == 200
    assert different_excerpt.json()["id"] != first["id"]

    different_source = client.post(
        API, headers=STUDENT, json=web_payload(source="https://example.org/other")
    )
    assert different_source.status_code == 200
    assert different_source.json()["id"] != first["id"]

    self_duplicate = client.post(API, headers=STUDENT, json=web_payload(origin="self"))
    assert self_duplicate.status_code == 200
    assert self_duplicate.json()["id"] != first["id"]
    assert self_duplicate.json()["origin"] == "self"
    assert _count(WritingMaterial) == 4


def test_material_create_idempotency_replay_conflict_and_user_scope(client):
    headers = {**STUDENT, "Idempotency-Key": "web-material-key"}
    first = client.post(API, headers=headers, json=web_payload())
    assert first.status_code == 200, first.text

    replay = client.post(API, headers=headers, json=web_payload())
    assert replay.status_code == 200
    assert replay.json()["id"] == first.json()["id"]
    assert replay.json()["origin"] == "web"
    assert replay.json()["verification"] == "unverified"
    assert _count(WritingMaterial) == 1
    assert _index_jobs() == 1

    conflict = client.post(
        API, headers=headers, json=web_payload(content="不同的摘录内容。")
    )
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "idempotency_key_conflict"
    assert _count(WritingMaterial) == 1

    other = client.post(
        API,
        headers={**OTHER, "Idempotency-Key": "web-material-key"},
        json=web_payload(),
    )
    assert other.status_code == 200, other.text
    assert other.json()["id"] != first.json()["id"]
    assert other.json()["origin"] == "web"
    assert _count(WritingMaterial) == 2


def test_web_replay_is_returned_before_quota_but_new_content_is_charged(client, monkeypatch):
    headers = {**STUDENT, "Idempotency-Key": "web-quota-key"}
    first = client.post(API, headers=headers, json=web_payload()).json()

    monkeypatch.setattr(
        "app.routers.chinese.storage_quota.storage_limit_bytes", lambda plan: 0
    )
    replay = client.post(API, headers=headers, json=web_payload())
    assert replay.status_code == 200
    assert replay.json()["id"] == first["id"]

    replay_without_key = client.post(API, headers=STUDENT, json=web_payload())
    assert replay_without_key.status_code == 200
    assert replay_without_key.json()["id"] == first["id"]

    blocked = client.post(
        API,
        headers={**STUDENT, "Idempotency-Key": "web-quota-key-2"},
        json=web_payload(content="另一段网页摘录。"),
    )
    assert blocked.status_code == 413
    assert blocked.json()["error"]["code"] == "storage_quota_exceeded"
    assert _count(WritingMaterial) == 1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("title", "x" * 256),
        ("content", "x" * 100_001),
        ("source", "https://example.com/" + "a" * 1000),
        ("note", "x" * 4001),
    ],
)
def test_material_input_bounds(client, field, value):
    payload = self_payload()
    payload[field] = value
    response = client.post(API, headers=STUDENT, json=payload)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "validation_error"
    assert _count(WritingMaterial) == 0


def test_self_material_keeps_default_origin_and_metadata_shape(client):
    created = client.post(API, headers=STUDENT, json=self_payload())
    assert created.status_code == 200, created.text
    material = created.json()
    assert material["origin"] == "self"
    assert material["verification"] == "unverified"
    assert _memory_meta(material["id"]) == {
        "themes": ["成长"],
        "angles": [],
        "verification": "unverified",
    }


def test_create_material_uses_user_write_lock(client, monkeypatch):
    calls = []

    async def fake_lock(db, model, lock_id):
        calls.append((model, lock_id))

    monkeypatch.setattr("app.routers.chinese.lock_resource_write", fake_lock)
    created = client.post(API, headers=STUDENT, json=self_payload())
    assert created.status_code == 200, created.text

    user_id = _material_row(created.json()["id"])[1]
    assert calls == [(WritingMaterial, user_id)]
