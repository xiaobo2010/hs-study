import asyncio
import json

import pytest
from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models import AdminAuditLog, Attempt, ContentItem, Job, MemoryChunk, MemoryItem, User, WritingMaterial
from app.services.memory_sync import sync_material_memory
from app.workers import WorkerError
from app.workers import chinese
from tests.conftest import auth_headers

OWNER = auth_headers(uid="review-owner", username="owner", groups="study-users,admins")
STUDENT = auth_headers()
BASE = "/api/v1/admin/content"


@pytest.fixture(autouse=True)
def idle_workers(monkeypatch):
    async def idle(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", idle)


def seed(client):
    assert client.get("/api/v1/ai/quota", headers=STUDENT).status_code == 200

    async def run():
        async with SessionLocal() as db:
            user = await db.scalar(select(User).where(User.authentik_uid == "uid-student"))
            material = WritingMaterial(
                user_id=user.id, kind="quote", title="素材", content="素材正文",
                origin="ai", themes=["坚持"], angles=["成长"], source="可查来源",
            )
            variant = ContentItem(
                subject="math", kind="exercise", source_type="ai_generated",
                stem={"text": "待审核变式", "label": "变式"},
            )
            db.add_all([material, variant])
            await db.flush()
            memory = await sync_material_memory(db, user, material)
            memory.status = "active"
            memory.active_revision = memory.latest_revision
            db.add(MemoryChunk(
                memory_id=memory.id, user_id=user.id, revision=memory.latest_revision,
                chunk_index=0, content=material.content, token_count=4, content_hash="review-test",
            ))
            await db.commit()
            return material.id, variant.id, memory.id, user.id

    return asyncio.run(run())


def test_default_available_pending_queue(client):
    material_id, variant_id, _, _ = seed(client)
    variants = client.get(f"{BASE}/pending", headers=OWNER).json()["items"]
    variant = next(row for row in variants if row["id"] == variant_id)
    assert variant["verificationStatus"] == "pending"
    assert variant["reviewStatus"] == "pending"
    assert variant["available"] is True
    assert variant["version"] == 1
    material = client.get(f"{BASE}/pending?itemType=material", headers=OWNER).json()["items"][0]
    assert material["id"] == material_id
    assert material["verification"] == "unverified"
    assert material["reviewStatus"] == "pending"
    assert material["available"] is True
    assert material_id in [row["id"] for row in client.get("/api/v1/chinese/materials", headers=STUDENT).json()]


def test_variant_retain_remove_version_conflict_and_audit(client):
    _, variant_id, _, _ = seed(client)
    url = f"{BASE}/variant/{variant_id}/review"
    retained = client.patch(url, headers=OWNER, json={"decision": "retain", "expectedVersion": 1, "note": "保留"})
    assert retained.status_code == 200, retained.text
    assert retained.json() == {
        "id": variant_id, "itemType": "variant", "decision": "retain",
        "verificationStatus": "verified", "version": 2, "available": True,
        "reviewStatus": "retained",
    }
    stale = client.patch(url, headers=OWNER, json={"decision": "remove", "expectedVersion": 1})
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "version_conflict"
    removed = client.patch(url, headers=OWNER, json={"decision": "remove", "expectedVersion": 2})
    assert removed.status_code == 200
    assert removed.json()["verificationStatus"] == "failed"
    assert removed.json()["version"] == 3
    assert removed.json()["available"] is False
    assert str(variant_id) not in [row["id"] for row in client.get("/api/v1/math/variants", headers=STUDENT).json()]

    async def audits():
        async with SessionLocal() as db:
            return (await db.scalars(select(AdminAuditLog).where(AdminAuditLog.action == "content.review").order_by(AdminAuditLog.id))).all()

    logs = asyncio.run(audits())
    assert len(logs) == 2
    assert logs[0].before["verificationStatus"] == "pending"
    assert logs[0].after["note"] == "保留"
    assert logs[1].before["verificationStatus"] == "verified"
    assert logs[1].after["reviewSource"] == "owner"


def test_material_remove_hides_all_consumption_and_restore_memory(client):
    material_id, _, memory_id, _ = seed(client)
    url = f"{BASE}/material/{material_id}/review"
    unsupported = client.patch(url, headers=OWNER, json={"decision": "retain", "expectedVersion": 1})
    assert unsupported.status_code == 422
    assert unsupported.json()["error"]["code"] == "version_not_supported"
    removed = client.patch(url, headers=OWNER, json={"decision": "remove", "note": "撤下"})
    assert removed.status_code == 200, removed.text
    assert removed.json()["reviewStatus"] == "removed"
    assert removed.json()["verification"] == "failed"
    assert client.get("/api/v1/chinese/materials", headers=STUDENT).json() == []
    assert client.get("/api/v1/chinese/materials?theme=坚持", headers=STUDENT).json() == []
    assert client.patch(f"/api/v1/chinese/materials/{material_id}", headers=STUDENT, json={"content": "绕过"}).status_code == 404
    assert client.post(f"/api/v1/chinese/materials/{material_id}/verify", headers=STUDENT).status_code == 404
    assert client.delete(f"/api/v1/chinese/materials/{material_id}", headers=STUDENT).status_code == 404
    payloads = {
        "submit": {"text": "作文", "materialIds": [material_id]},
        "framework-review": {"thesis": "中心", "points": ["分论点"], "evidences": [], "materialIds": [material_id]},
        "outline": {"mode": "guided", "materialIds": [material_id]},
    }
    for path, payload in payloads.items():
        response = client.post(f"/api/v1/chinese/composition/{path}", headers=STUDENT, json=payload)
        assert response.status_code == 404, response.text

    async def removed_memory():
        async with SessionLocal() as db:
            assert await db.get(MemoryItem, memory_id) is None
            assert (await db.scalars(select(MemoryChunk).where(MemoryChunk.memory_id == memory_id))).all() == []

    asyncio.run(removed_memory())
    restored = client.patch(url, headers=OWNER, json={"decision": "retain", "note": "重新保留"})
    assert restored.status_code == 200
    assert restored.json()["verification"] == "verified"
    assert restored.json()["available"] is True

    async def restored_memory():
        async with SessionLocal() as db:
            item = await db.scalar(select(MemoryItem).where(MemoryItem.source_id == str(material_id)))
            assert item is not None
            assert item.status == "pending"
            assert item.active_revision is None
            assert item.meta["verification"] == "verified"
            logs = (await db.scalars(select(AdminAuditLog).where(AdminAuditLog.action == "content.review").order_by(AdminAuditLog.id))).all()
            assert len(logs) == 2
            assert logs[1].before["verification"] == "failed"

    asyncio.run(restored_memory())


@pytest.mark.parametrize("item_type", ["variant", "material"])
def test_review_owner_only_and_invalid_request(client, item_type):
    assert client.patch(f"{BASE}/{item_type}/1/review", headers=STUDENT, json={"decision": "retain"}).status_code == 403
    assert client.patch(f"{BASE}/{item_type}/1/review", headers=OWNER, json={"decision": "verified"}).status_code == 422
    assert client.patch(f"{BASE}/{item_type}/999999/review", headers=OWNER, json={"decision": "retain"}).status_code == 404


def test_legacy_material_review_syncs_memory(client):
    material_id, _, memory_id, _ = seed(client)
    response = client.patch(f"{BASE}/materials/{material_id}/verification", headers=OWNER, json={"status": "failed", "note": "人工移除"})
    assert response.json() == {"id": material_id, "verification": "failed", "note": "人工移除"}

    async def check():
        async with SessionLocal() as db:
            assert await db.get(MemoryItem, memory_id) is None
            log = await db.scalar(select(AdminAuditLog).where(AdminAuditLog.action == "content.verify"))
            assert log.after["decision"] == "remove"
            assert log.after["reviewSource"] == "owner"

    asyncio.run(check())


def test_retain_updates_existing_memory_without_fabricating_index_history(client):
    material_id, _, memory_id, _ = seed(client)
    response = client.patch(f"{BASE}/material/{material_id}/review", headers=OWNER, json={"decision": "retain"})
    assert response.status_code == 200

    async def check():
        async with SessionLocal() as db:
            memory = await db.get(MemoryItem, memory_id)
            assert memory.status == "active"
            assert memory.active_revision == memory.latest_revision == 1
            assert memory.meta["verification"] == "verified"
            assert len((await db.scalars(select(MemoryChunk).where(MemoryChunk.memory_id == memory_id))).all()) == 1

    asyncio.run(check())


def test_chinese_content_removal_hides_topics_dictation_and_attempt(client):
    async def insert():
        async with SessionLocal() as db:
            topic = ContentItem(subject="chinese", kind="writing_prompt", stem={"material": "作文题"})
            dictation = ContentItem(subject="chinese", kind="dictation", stem={"source": "来源"}, answer={"text": "答案"})
            db.add_all([topic, dictation])
            await db.commit()
            return topic.id, dictation.id

    topic_id, dictation_id = asyncio.run(insert())
    assert str(topic_id) in [row["id"] for row in client.get("/api/v1/chinese/composition/topics", headers=STUDENT).json()]
    assert str(dictation_id) in [row["id"] for row in client.get("/api/v1/chinese/dictation/queue", headers=STUDENT).json()]
    for item_id in (topic_id, dictation_id):
        assert client.patch(f"{BASE}/variant/{item_id}/review", headers=OWNER, json={"decision": "remove"}).status_code == 200
    assert client.get("/api/v1/chinese/composition/topics", headers=STUDENT).json() == []
    assert client.get("/api/v1/chinese/dictation/queue", headers=STUDENT).json() == []
    assert client.post("/api/v1/chinese/dictation/attempt", headers=STUDENT, json={"itemId": dictation_id, "text": "答案"}).status_code == 404


def test_queued_review_reloads_current_material_state(client):
    material_id, _, _, user_id = seed(client)
    snapshot = {"id": material_id, "title": "旧快照", "verification": "verified"}
    assert client.patch(f"{BASE}/material/{material_id}/review", headers=OWNER, json={"decision": "remove"}).status_code == 200

    async def check():
        async with SessionLocal() as db:
            assert await chinese._current_review_materials(db, Job(user_id=user_id, params={"materials": [snapshot]})) == []

    asyncio.run(check())


@pytest.mark.parametrize("signal", ["verified", "unverified", "failed"])
@pytest.mark.parametrize("state", ["unverified", "verified"])
def test_ai_verification_is_signal_only(client, monkeypatch, signal, state):
    material_id, _, _, user_id = seed(client)

    async def fake_request(*args, **kwargs):
        return {"answer": json.dumps({"verification": signal, "note": "模型信号"})}

    async def succeed(*args, **kwargs):
        return 0

    monkeypatch.setattr(chinese, "_request", fake_request)
    monkeypatch.setattr(chinese, "_succeed", succeed)

    async def run():
        async with SessionLocal() as db:
            material = await db.get(WritingMaterial, material_id)
            material.verification = state
            material.note = "人工说明"
            await db.commit()
            result = await chinese.material_verify(db, Job(user_id=user_id, params={"materialId": material_id}))
            assert result["verification"] == state
            assert result["note"] == "人工说明"
            assert result["qualitySignal"] == {"verification": signal, "note": "模型信号"}
            await db.refresh(material)
            assert material.verification == state
            assert material.note == "人工说明"

    asyncio.run(run())


def test_ai_completion_does_not_overwrite_concurrent_owner_removal(client, monkeypatch):
    material_id, _, memory_id, user_id = seed(client)

    async def fake_request(*args, **kwargs):
        async with SessionLocal() as db:
            material = await db.get(WritingMaterial, material_id)
            material.verification = "failed"
            material.note = "人工已移除"
            from app.services.memory_sync import delete_source_memory

            await delete_source_memory(db, user_id, "writing_material", material_id)
            await db.commit()
        return {"answer": json.dumps({"verification": "verified", "note": "模型保留"})}

    async def succeed(*args, **kwargs):
        return 0

    monkeypatch.setattr(chinese, "_request", fake_request)
    monkeypatch.setattr(chinese, "_succeed", succeed)

    async def check():
        async with SessionLocal() as db:
            result = await chinese.material_verify(db, Job(user_id=user_id, params={"materialId": material_id}))
            assert result["verification"] == "failed"
            assert result["note"] == "人工已移除"
            assert await db.get(MemoryItem, memory_id) is None

    asyncio.run(check())


def test_removed_material_never_calls_ai(client, monkeypatch):
    material_id, _, _, user_id = seed(client)
    client.patch(f"{BASE}/material/{material_id}/review", headers=OWNER, json={"decision": "remove"})

    async def forbidden(*args, **kwargs):
        pytest.fail("removed material called AI")

    monkeypatch.setattr(chinese, "_request", forbidden)

    async def run():
        async with SessionLocal() as db:
            with pytest.raises(WorkerError) as exc:
                await chinese.material_verify(db, Job(user_id=user_id, params={"materialId": material_id}))
            assert exc.value.code == "material_not_found"

    asyncio.run(run())


def test_generated_material_stays_available_unverified(client, monkeypatch):
    _, _, _, user_id = seed(client)
    data = {"kind": "expression", "title": "新素材", "content": "新内容", "themes": ["坚持"], "angles": ["成长"], "source": ""}

    async def fake_request(*args, **kwargs):
        return {"answer": json.dumps(data)}

    async def succeed(*args, **kwargs):
        return 0

    monkeypatch.setattr(chinese, "_request", fake_request)
    monkeypatch.setattr(chinese, "_succeed", succeed)

    async def run():
        async with SessionLocal() as db:
            result = await chinese.material_generate(db, Job(user_id=user_id, params={"theme": "坚持"}))
            assert result["material"]["verification"] == "unverified"
            material = await db.get(WritingMaterial, result["materialId"])
            assert material.verification == "unverified"
            return material.id

    generated_id = asyncio.run(run())
    assert generated_id in [row["id"] for row in client.get("/api/v1/chinese/materials", headers=STUDENT).json()]


def test_english_removed_and_other_private_content_never_consumed(client):
    _, _, _, user_id = seed(client)
    other_headers = auth_headers(uid="review-other", username="other")
    assert client.get("/api/v1/ai/quota", headers=other_headers).status_code == 200

    async def insert():
        async with SessionLocal() as db:
            other = await db.scalar(select(User).where(User.authentik_uid == "review-other"))
            rows = {}
            for kind in ("practice_vocab", "practice_grammar", "practice_grammar_cloze", "practice_cloze", "practice_reading", "writing_prompt"):
                for name, creator, state in (
                    ("public", None, "pending"), ("own", user_id, "pending"),
                    ("removed", None, "failed"), ("private", other.id, "pending"),
                ):
                    row = ContentItem(
                        subject="english", kind=kind, created_by=creator, verification_status=state,
                        stem={"text": name, "passage": name, "blanks": [], "questions": [], "title": name, "type": "application"},
                        answer={"index": 1, "text": "answer"},
                    )
                    db.add(row)
                    rows[kind, name] = row
            await db.commit()
            return {key: row.id for key, row in rows.items()}

    ids = asyncio.run(insert())
    result = client.get("/api/v1/english/practice/sets", headers=STUDENT).json()
    assert {row["id"] for row in result["vocab"]} == {str(ids["practice_vocab", name]) for name in ("public", "own")}
    assert {row["id"] for row in result["grammar"]} == {str(ids["practice_grammar", name]) for name in ("public", "own")}
    assert result["grammarCloze"]["passage"] == "own"
    assert result["cloze"]["passage"] == "own"
    assert result["reading"]["passage"] == "own"
    writing = client.get("/api/v1/english/writing/tasks", headers=STUDENT).json()
    assert {row["id"] for row in writing} == {str(ids["writing_prompt", name]) for name in ("public", "own")}
    answers = {str(ids["practice_vocab", name]): 1 for name in ("public", "own", "removed", "private")}
    graded = client.post("/api/v1/english/practice/submit", headers=STUDENT, json={"answers": answers}).json()
    assert graded["score"] == 2
    assert {row["id"] for row in graded["details"]} == {str(ids["practice_vocab", name]) for name in ("public", "own")}


def test_math_removed_source_and_mistake_cannot_be_reused(client, monkeypatch):
    _, variant_id, _, user_id = seed(client)

    async def insert():
        async with SessionLocal() as db:
            attempt = Attempt(user_id=user_id, content_item_id=variant_id, correct=False, raw_answer={"text": "错答"})
            db.add(attempt)
            await db.commit()
            return attempt.id

    attempt_id = asyncio.run(insert())
    assert client.patch(f"{BASE}/variant/{variant_id}/review", headers=OWNER, json={"decision": "remove"}).status_code == 200
    assert client.post("/api/v1/math/variants", headers=STUDENT, json={"sourceItemId": variant_id}).status_code == 404
    assert str(attempt_id) not in [row["id"] for row in client.get("/api/v1/math/mistakes", headers=STUDENT).json()]
    response = client.post(f"/api/v1/math/mistakes/{attempt_id}/attempt", headers=STUDENT, json={"answer": "2"})
    assert response.status_code == 404, response.text
    response = client.post(f"/api/v1/math/mistakes/{attempt_id}/mastered", headers=STUDENT)
    assert response.status_code == 404, response.text

    async def forbidden(*args, **kwargs):
        pytest.fail("removed source called AI")

    from app.ai import providers
    from app.workers import math

    monkeypatch.setattr(providers, "chat_completion", forbidden)

    async def check():
        async with SessionLocal() as db:
            with pytest.raises(WorkerError) as exc:
                await math.variant_generate(db, Job(user_id=user_id, params={"sourceItemId": variant_id}))
            assert exc.value.code == "content_not_found"
            assert (await db.get(ContentItem, variant_id)).verification_status == "failed"

    asyncio.run(check())
