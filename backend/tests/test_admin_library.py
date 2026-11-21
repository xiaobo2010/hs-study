import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.engine import SessionLocal
from app.models import AdminAuditLog, ContentItem, WritingMaterial
from tests.conftest import auth_headers

ROOT = "/api/v1/admin"
OWNER = auth_headers(uid="uid-owner", username="owner", groups="study-users,admins")
STUDENT = auth_headers()


def seed(*rows):
    async def save():
        async with SessionLocal() as db:
            db.add_all(rows)
            await db.commit()
            return [row.id for row in rows]

    return asyncio.run(save())


def item(key="math-001", **changes):
    return {"sourceKey": key, "subject": "math", "kind": "exercise", "stem": {"text": "1+1"},
            "answer": {"text": "2"}, "verificationStatus": "verified", **changes}


def batch(client, *items, dry_run=False):
    return client.post(f"{ROOT}/library/import", headers=OWNER, json={"items": items, "dryRun": dry_run})


def library(client, **params):
    response = client.get(f"{ROOT}/library", headers=OWNER, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def audits(client, **params):
    response = client.get(f"{ROOT}/audit-logs", headers=OWNER, params=params)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("method,path,body", [
    ("GET", "/audit-logs", None), ("GET", "/library", None), ("GET", "/library/1", None),
    ("PATCH", "/library/1", {"expectedVersion": 1, "difficulty": 2}),
    ("POST", "/library/import", {"items": [item()]}),
])
def test_library_and_audit_require_owner(client, method, path, body):
    response = client.request(method, ROOT + path, headers=STUDENT, json=body)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "owner_required"


def test_library_lists_all_kinds_and_has_stable_pages_and_details(client):
    ids = seed(*[
        ContentItem(subject="chinese", kind="dictation", stem={"title": f"古诗{i}"}, answer={"text": "诗句"},
                    explanation={"text": "100%释义"}, verification_status="verified")
        for i in range(25)
    ], ContentItem(subject="math", kind="exercise", source_type="ai_generated", verification_status="failed"),
        ContentItem(subject="english", kind="writing_prompt"))
    first = library(client)
    assert [row["id"] for row in first["items"]] == ids[::-1][:20]
    seed(ContentItem(subject="english", kind="exercise"))
    second = library(client, cursor=first["nextCursor"])
    assert [row["id"] for row in second["items"]] == ids[::-1][20:]
    assert second["nextCursor"] is None
    matches = library(client, subject="chinese", kind="dictation", verification="verified", q="100%释义", limit=100)
    assert len(matches["items"]) == 25
    assert library(client, subject="math", verification="failed")["items"][0]["id"] == ids[-2]
    assert not library(client, q="100_释义")["items"]
    detail = client.get(f"{ROOT}/library/{ids[0]}", headers=OWNER).json()
    assert detail["stem"] == {"title": "古诗0"}
    assert detail["answer"] == {"text": "诗句"}
    assert detail["explanation"] == {"text": "100%释义"}
    assert detail["version"] == 1 and detail["sourceKey"] is None
    assert datetime.fromisoformat(detail["updatedAt"]) >= datetime.fromisoformat(detail["createdAt"])


def test_patch_optimistic_lock_and_before_after(client):
    [item_id] = seed(ContentItem(subject="math", kind="exercise", stem={"text": "old"}))
    path = f"{ROOT}/library/{item_id}"
    for invalid in ({"expectedVersion": 1}, {"expectedVersion": 1, "stem": {"text": "old"}},
                    {"expectedVersion": 1, "subject": "english"}, {"expectedVersion": "1", "difficulty": 2},
                    {"expectedVersion": 1, "difficulty": None}, {"expectedVersion": 1, "knowledgePointIds": [False]}):
        assert client.patch(path, headers=OWNER, json=invalid).status_code == 422
    old = client.get(path, headers=OWNER).json()

    def patch(value):
        return client.patch(path, headers=OWNER, json={"expectedVersion": 1, "difficulty": value})

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(patch, (2, 3)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    updated = next(response.json() for response in responses if response.status_code == 200)
    assert updated["version"] == 2
    assert updated["createdAt"] == old["createdAt"]
    [log] = audits(client, action="library.patch", targetType="content_item", targetId=item_id)["items"]
    assert log["before"] == old and log["after"] == updated
    assert log["actorUsername"] == "owner" and log["actorRole"] == "owner"


def test_import_preview_idempotency_legacy_and_invalid_batch(client):
    [legacy] = seed(ContentItem(subject="math", kind="exercise", stem={"title": "旧题"}, difficulty=3))
    first = item(stem={"title": "旧题", "text": "1+1"})
    second = item("eng-001", subject="english", kind="writing_prompt", stem={"title": "A"}, answer=None)
    expected = {"created": 1, "updated": 1, "skipped": 0, "errors": []}
    preview = client.post(f"{ROOT}/library/import", headers=OWNER, json={"items": [first, second]})
    assert preview.json() == expected
    assert library(client)["items"][0]["sourceKey"] is None and not audits(client)["items"]
    for invalid in (item("bad", difficulty=True), item("bad", sourceKey=" "), item("bad", answer="2"),
                    item("bad", stem={"text": "汉" * 32_000}), item("bad", explanation={"text": "x" * 32_001})):
        response = batch(client, first, invalid)
        assert response.status_code == 422
        assert response.json()["errors"][0]["index"] == 1
    assert [row["id"] for row in library(client)["items"]] == [legacy]
    assert library(client)["items"][0]["version"] == 1 and not audits(client)["items"]
    assert batch(client, *([first] * 501)).status_code == 422
    assert batch(client, first, first).status_code == 409
    assert batch(client, first, second).json() == expected
    updated = client.get(f"{ROOT}/library/{legacy}", headers=OWNER).json()
    assert updated["version"] == 2 and updated["difficulty"] == 3 and updated["sourceKey"] == "math-001"
    assert batch(client, first, second).json() == {"created": 0, "updated": 0, "skipped": 2, "errors": []}
    logs = audits(client, action="library.import")["items"]
    assert len(logs) == 2 and len({log["requestId"] for log in logs}) == 1
    assert next(log for log in logs if log["targetId"] == str(legacy))["before"]["sourceKey"] is None
    assert next(log for log in logs if log["targetId"] != str(legacy))["before"] is None


def test_dictation_and_context_validate_final_batch_and_legacy_question_id(client):
    title = "静夜思"
    original = {"text": "床前明月光，疑是地上霜。"}
    hint = f"李白《{title}》中写月光的句子是：________。"
    prompt = {"title": title, "question_id": "q001", "hint": hint}
    poem_id, context_id = seed(
        ContentItem(subject="chinese", kind="dictation", stem={"title": title}, answer=original),
        ContentItem(subject="chinese", kind="context", stem=prompt, answer={"text": "床前明月光"}),
    )
    poem = item("p001", subject="chinese", kind="dictation", stem={"title": title}, answer=original)
    context = item("separate-source-key", subject="chinese", kind="context", stem=prompt,
                   answer={"text": "床前 明月光，疑是地上霜。"})
    assert batch(client, context, poem).json()["updated"] == 2
    context_path = f"{ROOT}/library/{context_id}"
    poem_path = f"{ROOT}/library/{poem_id}"
    for change, code in [({"stem": {**prompt, "hint": "________"}}, "invalid_context_prompt"),
                         ({"stem": {**prompt, "hint": f"李白《{title}》"}}, "invalid_context_prompt"),
                         ({"answer": {"text": "白日依山尽"}}, "context_answer_mismatch")]:
        response = client.patch(context_path, headers=OWNER, json={"expectedVersion": 2, **change})
        assert response.status_code == 409 and response.json()["error"]["code"] == code
    rewritten = {"text": "举头望明月，低头思故乡。"}
    response = client.patch(poem_path, headers=OWNER, json={"expectedVersion": 2, "answer": rewritten})
    assert response.status_code == 409
    response = batch(client, item(), {**poem, "answer": rewritten})
    assert response.status_code == 409
    assert response.json()["errors"] == [{"index": 1, "code": "context_answer_mismatch", "itemId": context_id}]
    assert len(library(client)["items"]) == len(audits(client)["items"]) == 2
    assert client.get(poem_path, headers=OWNER).json()["answer"] == original
    assert batch(client, {**context, "answer": {"text": "低头思故乡"}}, {**poem, "answer": rewritten}).json()["updated"] == 2
    assert client.get(context_path, headers=OWNER).json()["version"] == 3
    assert client.get(poem_path, headers=OWNER).json()["answer"] == rewritten


def test_audit_filtering_redaction_and_existing_admin_actions(client, tmp_path, monkeypatch):
    student = client.get("/api/v1/ai/quota", headers=STUDENT)
    assert student.status_code == 200
    user_id = client.get(f"{ROOT}/users?q=uid-student", headers=OWNER).json()["items"][0]["id"]
    [variant_id, material_id] = seed(
        ContentItem(subject="math", kind="exercise"),
        WritingMaterial(user_id=user_id, kind="essay", title="A", content="body"),
    )
    base = f"{ROOT}/users/{user_id}"
    assert client.put(f"{base}/quota/limit", headers=OWNER, json={"limit": 250}).status_code == 200
    assert client.post(f"{base}/quota/reset", headers=OWNER).status_code == 200
    assert client.put(f"{base}/plan", headers=OWNER, json={"plan": "premium"}).status_code == 200
    code = client.post(f"{ROOT}/redeem-codes", headers=OWNER, json={"grants": {"af": 10}}).json()
    assert client.patch(f"{ROOT}/redeem-codes/{code['id']}", headers=OWNER,
                        json={"enabled": False, "note": code["code"]}).status_code == 200
    assert client.patch(f"{ROOT}/content/variants/{variant_id}/verification", headers=OWNER,
                        json={"status": "verified"}).status_code == 200
    assert client.patch(f"{ROOT}/content/materials/{material_id}/verification", headers=OWNER,
                        json={"status": "failed", "note": code["code"]}).status_code == 200
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    orphan = tmp_path / ("a" * 32 + ".jpg")
    orphan.write_bytes(b"orphan")
    assert client.post(f"{ROOT}/storage/gc", headers=OWNER, json={"dryRun": True}).status_code == 200
    assert orphan.exists()
    assert client.post(f"{ROOT}/storage/gc", headers=OWNER, json={"dryRun": False}).status_code == 200
    assert not orphan.exists()
    sentinels = [f"dummy-value-{index}" for index in range(5)]
    patch = client.patch(f"{ROOT}/library/{variant_id}", headers={**OWNER, "Cookie": f"sample={sentinels[4]}"},
                         json={"expectedVersion": 2, "stem": {"text": "exercise", "nested": [
                             {"apiKey": sentinels[0], "password": sentinels[1], "access_token": sentinels[2],
                              "value": f"Bearer {sentinels[3]}", "embedded": code["code"]},
                         ]}})
    assert patch.status_code == 200, patch.text
    first = audits(client, limit=3)
    rest = audits(client, cursor=first["nextCursor"])
    logs = first["items"] + rest["items"]
    assert [row["id"] for row in logs] == sorted({row["id"] for row in logs}, reverse=True)
    by_action = {row["action"]: row for row in logs}
    assert len(logs) == 9
    assert by_action["quota.limit"]["after"]["limit"] == 250
    assert by_action["quota.reset"]["before"]["used"] == by_action["quota.reset"]["after"]["used"] == 0
    assert by_action["plan.set"]["after"]["effectivePlan"] == "premium"
    assert by_action["redeem_code.create"]["after"]["grants"] == {"af": 10}
    assert by_action["redeem_code.patch"]["before"]["enabled"] is True
    assert by_action["redeem_code.patch"]["after"]["enabled"] is False
    assert by_action["storage.gc"]["after"]["state"] == "completed"
    assert by_action["storage.gc"]["after"]["removedCount"] == 1
    assert {row["targetType"] for row in audits(client, action="content.verify")["items"]} == {"content_item", "writing_material"}
    stored = json.dumps(logs)
    assert all(secret not in stored for secret in [*sentinels, code["code"], code["codeHint"]])
    actor = logs[0]["actorUserId"]
    when = logs[0]["createdAt"]
    assert audits(client, **{"actorId": actor, "action": "library.patch", "targetId": variant_id,
                             "targetType": "content_item", "from": when, "to": when})["items"] == [logs[0]]
    assert not audits(client, actorId=user_id)["items"]
    assert not audits(client, **{"from": "2099-01-01T00:00:00Z"})["items"]
    assert not audits(client, to="2000-01-01T00:00:00Z")["items"]


def test_import_rolls_back_all_rows_if_audit_write_fails(client):
    def fail_audit(session, _flush_context, _instances):
        if any(isinstance(row, AdminAuditLog) for row in session.new):
            raise RuntimeError("audit unavailable")

    event.listen(Session, "before_flush", fail_audit)
    try:
        with pytest.raises(RuntimeError, match="audit unavailable"):
            batch(client, item("one"), item("two"))
    finally:
        event.remove(Session, "before_flush", fail_audit)
    assert not library(client)["items"] and not audits(client)["items"]
