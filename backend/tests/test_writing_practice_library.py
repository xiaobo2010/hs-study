from __future__ import annotations

import asyncio
import json

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.db.engine import SessionLocal
from app.models.jobs import Job
from app.models.user import User
from app.models.writing import WritingFeedback, WritingVersion, WritingWork
from tests.conftest import auth_headers

API = "/api/v1/me/library"
STUDENT = auth_headers()
OTHER = auth_headers(uid="uid-practice-other", username="practice-other")


@pytest.fixture(autouse=True)
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


def _run(coro):
    return asyncio.run(coro)


def _user_id(uid: str = "uid-student") -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return (
                await db.execute(select(User.id).where(User.authentik_uid == uid))
            ).scalar_one()

    return _run(run())


def _practice_body(
    kind: str = "outline",
    content: str = "开头点题，中间分层，结尾升华。",
    title: str = "作文提纲",
    **extra,
) -> dict:
    payload = {"kind": kind, "content": content}
    payload.update(extra)
    return {"kind": "writing_practice", "title": title, "payload": payload}


def _create_practice(client, headers: dict = STUDENT, **overrides):
    body = _practice_body(**overrides)
    return client.post(API, headers=headers, json=body)


def _plot_body() -> dict:
    return {
        "kind": "function_plot",
        "title": "回归函数图",
        "payload": {
            "functions": ["x^2"],
            "xRange": [-5, 5],
            "yRange": [-2, 10],
            "svg": '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0L1 1"/></svg>',
        },
    }


def test_writing_practice_create_list_detail_and_hrefs(client):
    outline = _create_practice(client)
    assert outline.status_code == 201, outline.text
    outline_body = outline.json()
    assert outline_body["kind"] == "writing_practice"
    assert outline_body["id"].startswith("writing_practice:")
    assert outline_body["purpose"] == "outline"
    assert outline_body["href"] == (
        f"/chinese/composition/outline?practice={outline_body['id']}"
    )
    assert outline_body["payload"]["kind"] == "outline"
    assert outline_body["payload"]["content"] == "开头点题，中间分层，结尾升华。"
    assert outline_body["renamable"] is True
    assert outline_body["deletable"] is True
    assert outline_body["downloadable"] is False
    assert outline_body["summary"]
    assert outline_body["sizeBytes"] > 0

    paragraph = _create_practice(
        client,
        kind="paragraph",
        content="细节描写段落。",
        title="段落练习",
        source="月考作文",
        metadata={"score": 42, "tags": ["描写"]},
    )
    assert paragraph.status_code == 201, paragraph.text
    paragraph_body = paragraph.json()
    assert paragraph_body["purpose"] == "paragraph"
    assert paragraph_body["href"] == f"/library?tab=practice&item={paragraph_body['id']}"
    assert paragraph_body["payload"]["source"] == "月考作文"
    assert paragraph_body["payload"]["metadata"] == {"score": 42, "tags": ["描写"]}

    listed = client.get(f"{API}?kind=writing_practice", headers=STUDENT)
    assert listed.status_code == 200, listed.text
    data = listed.json()
    assert {item["id"] for item in data["items"]} == {
        outline_body["id"],
        paragraph_body["id"],
    }
    assert {item["purpose"] for item in data["items"]} == {"outline", "paragraph"}
    assert data["storage"]["library"]["count"] == 2
    assert data["storage"]["library"]["bytes"] == (
        outline_body["sizeBytes"] + paragraph_body["sizeBytes"]
    )
    assert data["storage"]["usedBytes"] == data["storage"]["library"]["bytes"]

    detail = client.get(f"{API}/{outline_body['id']}", headers=STUDENT)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["payload"]["kind"] == "outline"
    assert detail_body["purpose"] == "outline"
    assert detail_body["href"] == outline_body["href"]


def test_writing_practice_validation(client):
    invalid_purposes = ["story", "", "outline "]
    for purpose in invalid_purposes:
        response = _create_practice(client, kind=purpose)
        assert response.status_code == 422, response.text
        assert response.json()["error"]["code"] == "library_payload_invalid"

    empty = _create_practice(client, content="   ")
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "library_payload_invalid"

    too_long = _create_practice(client, content="字" * 100_001)
    assert too_long.status_code == 422
    assert too_long.json()["error"]["code"] == "library_payload_invalid"

    long_source = _create_practice(client, source="s" * 1001)
    assert long_source.status_code == 422
    assert long_source.json()["error"]["code"] == "library_payload_invalid"

    extra = _create_practice(client, unexpected=True)
    assert extra.status_code == 422
    assert extra.json()["error"]["code"] == "library_payload_invalid"

    oversized = _create_practice(
        client, metadata={"blob": "x" * (1024 * 1024)}, title="超大练习"
    )
    assert oversized.status_code == 413, oversized.text
    assert oversized.json()["error"]["code"] == "library_payload_too_large"

    invalid_library_kind = client.post(
        API,
        headers=STUDENT,
        json={"kind": "story", "title": "非法", "payload": {"kind": "outline", "content": "x"}},
    )
    assert invalid_library_kind.status_code == 422
    assert invalid_library_kind.json()["error"]["code"] == "validation_error"


def test_writing_practice_patch_quota_and_version(client, monkeypatch: pytest.MonkeyPatch):
    created = _create_practice(client, content="a" * 10)
    assert created.status_code == 201, created.text
    token = created.json()["id"]

    renamed = client.patch(f"{API}/{token}", headers=STUDENT, json={"title": "新提纲"})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["title"] == "新提纲"
    assert renamed.json()["payload"]["content"] == "a" * 10
    current_updated = renamed.json()["updatedAt"]

    missing_version = client.patch(
        f"{API}/{token}",
        headers=STUDENT,
        json={"payload": {"kind": "collection", "content": "无版本"}},
    )
    assert missing_version.status_code == 409
    assert missing_version.json()["error"]["code"] == "library_version_required"

    by_purpose = client.patch(
        f"{API}/{token}",
        headers=STUDENT,
        json={
            "payload": {
                "kind": "collection",
                "content": "b" * 20,
                "source": "练习册",
            },
            "updatedAt": current_updated,
        },
    )
    assert by_purpose.status_code == 200, by_purpose.text
    body = by_purpose.json()
    assert body["purpose"] == "collection"
    assert body["href"] == f"/library?tab=practice&item={token}"
    assert body["payload"]["content"] == "b" * 20
    assert body["payload"]["source"] == "练习册"
    assert body["sizeBytes"] > created.json()["sizeBytes"]
    assert body["updatedAt"] > current_updated

    cas_version = body["updatedAt"]
    first_write = client.patch(
        f"{API}/{token}",
        headers=STUDENT,
        json={
            "payload": {"kind": "collection", "content": "e" * 15},
            "updatedAt": cas_version,
        },
    )
    assert first_write.status_code == 200, first_write.text
    losing_write = client.patch(
        f"{API}/{token}",
        headers=STUDENT,
        json={
            "payload": {"kind": "collection", "content": "f" * 25},
            "updatedAt": cas_version,
        },
    )
    assert losing_write.status_code == 409
    assert losing_write.json()["error"]["code"] == "library_version_conflict"
    latest_version = first_write.json()["updatedAt"]

    stale = client.patch(
        f"{API}/{token}",
        headers=STUDENT,
        json={"title": "旧版本", "updatedAt": "2000-01-01T00:00:00+00:00"},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "library_version_conflict"

    unsupported_payload_on_math = client.post(API, headers=STUDENT, json=_plot_body())
    assert unsupported_payload_on_math.status_code == 201
    plot_token = unsupported_payload_on_math.json()["id"]
    rejected = client.patch(
        f"{API}/{plot_token}",
        headers=STUDENT,
        json={"payload": {"kind": "outline", "content": "不应写入"}},
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "library_patch_unsupported"

    wrong_field = client.patch(
        f"{API}/{token}", headers=STUDENT, json={"content": "不应接受"}
    )
    assert wrong_field.status_code == 422
    assert wrong_field.json()["error"]["code"] == "library_patch_unsupported"

    original_limit = settings.storage_mb_free
    monkeypatch.setattr(settings, "storage_mb_free", 0)
    blocked = client.patch(
        f"{API}/{token}",
        headers=STUDENT,
        json={
            "payload": {"kind": "collection", "content": "c" * 500},
            "updatedAt": latest_version,
        },
    )
    assert blocked.status_code == 413, blocked.text
    assert blocked.json()["error"]["code"] == "storage_quota_exceeded"
    monkeypatch.setattr(settings, "storage_mb_free", original_limit)

    shrunk = client.patch(
        f"{API}/{token}",
        headers=STUDENT,
        json={
            "payload": {"kind": "collection", "content": "d"},
            "updatedAt": latest_version,
        },
    )
    assert shrunk.status_code == 200, shrunk.text
    assert shrunk.json()["sizeBytes"] < body["sizeBytes"]


def test_writing_practice_isolation_idempotency_and_delete(client):
    assert client.get(API, headers=OTHER).status_code == 200

    headers = dict(STUDENT)
    headers["Idempotency-Key"] = "practice-idem-1"
    body = _practice_body(title="幂等练习")
    first = client.post(API, headers=headers, json=body)
    second = client.post(API, headers=headers, json=body)
    assert first.status_code == 201
    assert second.status_code == 201
    assert second.json()["id"] == first.json()["id"]

    conflict = client.post(API, headers=headers, json={**body, "title": "不同"})
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "idempotency_key_conflict"

    token = first.json()["id"]
    assert client.get(f"{API}/{token}", headers=OTHER).status_code == 404
    assert (
        client.patch(f"{API}/{token}", headers=OTHER, json={"title": "偷改"}).status_code
        == 404
    )
    assert client.delete(f"{API}/{token}", headers=OTHER).status_code == 404

    deleted = client.delete(f"{API}/{token}", headers=STUDENT)
    assert deleted.status_code == 204
    assert client.get(f"{API}/{token}", headers=STUDENT).status_code == 404
    storage = client.get(API, headers=STUDENT).json()["storage"]
    assert storage["library"] == {"count": 0, "bytes": 0}


def test_writing_practice_create_blocked_by_storage_quota(
    client, monkeypatch: pytest.MonkeyPatch
):
    assert client.get(API, headers=STUDENT).status_code == 200
    monkeypatch.setattr(settings, "storage_mb_free", 0)
    response = _create_practice(client)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "storage_quota_exceeded"


def test_writing_material_patch_and_delete_via_library(client, monkeypatch: pytest.MonkeyPatch):
    created = client.post(
        "/api/v1/chinese/materials",
        headers=STUDENT,
        json={
            "kind": "quote",
            "title": "原素材",
            "content": "原素材正文",
            "themes": ["坚持"],
            "angles": ["青年"],
            "source": "原出处",
            "note": "原批注",
        },
    )
    assert created.status_code == 200, created.text
    material_id = created.json()["id"]
    token = f"writing_material:{material_id}"

    listed = client.get(f"{API}?kind=writing_material", headers=STUDENT).json()["items"]
    assert [item["id"] for item in listed] == [token]
    assert listed[0]["renamable"] is True
    assert listed[0]["deletable"] is True
    assert listed[0]["href"] == "/chinese/materials"

    material_updated = client.get(f"{API}/{token}", headers=STUDENT).json()["updatedAt"]
    updated = client.patch(
        f"{API}/{token}",
        headers=STUDENT,
        json={
            "title": "新素材",
            "content": "新素材正文更长一些",
            "themes": ["成长"],
            "angles": ["责任"],
            "source": "新出处",
            "note": "新批注",
            "updatedAt": material_updated,
        },
    )
    assert updated.status_code == 200, updated.text
    detail = updated.json()
    assert detail["title"] == "新素材"
    assert detail["material"]["content"] == "新素材正文更长一些"
    assert detail["material"]["themes"] == ["成长"]
    assert detail["material"]["angles"] == ["责任"]
    assert detail["material"]["source"] == "新出处"
    assert detail["material"]["note"] == "新批注"

    listing = client.get(f"{API}?kind=writing_material", headers=STUDENT).json()["items"]
    assert listing[0]["title"] == "新素材"
    assert "新素材正文" in listing[0]["summary"]

    rejected = client.patch(
        f"{API}/{token}",
        headers=STUDENT,
        json={"payload": {"kind": "outline", "content": "不应写入"}},
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "library_patch_unsupported"

    original_limit = settings.storage_mb_free
    monkeypatch.setattr(settings, "storage_mb_free", 0)
    blocked = client.patch(
        f"{API}/{token}", headers=STUDENT, json={"content": "扩容" * 1000}
    )
    assert blocked.status_code == 413, blocked.text
    assert blocked.json()["error"]["code"] == "storage_quota_exceeded"
    monkeypatch.setattr(settings, "storage_mb_free", original_limit)

    assert (
        client.patch(f"{API}/{token}", headers=OTHER, json={"title": "偷改"}).status_code
        == 404
    )
    assert client.delete(f"{API}/{token}", headers=OTHER).status_code == 404

    deleted = client.delete(f"{API}/{token}", headers=STUDENT)
    assert deleted.status_code == 204
    assert client.get(f"{API}/{token}", headers=STUDENT).status_code == 404
    assert client.get("/api/v1/chinese/materials", headers=STUDENT).json() == []
    assert client.get(f"{API}?kind=writing_material", headers=STUDENT).json()["items"] == []


def test_writing_work_rename_and_safe_delete(client):
    assert client.get(API, headers=STUDENT).status_code == 200
    user_id = _user_id()

    async def seed() -> tuple[int, int]:
        async with SessionLocal() as db:
            work = WritingWork(
                user_id=user_id, subject="chinese", work_type="composition", title="旧作文"
            )
            db.add(work)
            await db.flush()
            version = WritingVersion(work_id=work.id, version_no=1, text="作文正文")
            db.add(version)
            await db.flush()
            db.add(WritingFeedback(version_id=version.id, overall="不错"))
            job = Job(
                user_id=user_id,
                kind="composition.review",
                params={"workId": work.id, "text": "作文正文"},
                status="pending",
            )
            db.add(job)
            await db.commit()
            return work.id, job.id

    work_id, job_id = _run(seed())
    token = f"writing_work:{work_id}"

    listed = client.get(f"{API}?kind=writing_work", headers=STUDENT).json()["items"]
    assert [item["id"] for item in listed] == [token]
    assert listed[0]["renamable"] is True
    assert listed[0]["deletable"] is True

    renamed = client.patch(
        f"{API}/{token}",
        headers=STUDENT,
        json={"title": "新作文名", "updatedAt": listed[0]["updatedAt"]},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["title"] == "新作文名"
    assert renamed.json()["work"]["title"] == "新作文名"

    rejected = client.patch(
        f"{API}/{token}", headers=STUDENT, json={"content": "不应写入"}
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "library_patch_unsupported"

    assert client.delete(f"{API}/{token}", headers=OTHER).status_code == 404
    blocked = client.delete(f"{API}/{token}", headers=STUDENT)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "work_has_active_job"
    assert client.get(f"{API}/{token}", headers=STUDENT).status_code == 200

    async def finish_job() -> None:
        async with SessionLocal() as db:
            job = await db.get(Job, job_id)
            assert job is not None
            job.status = "done"
            await db.commit()

    _run(finish_job())
    deleted = client.delete(f"{API}/{token}", headers=STUDENT)
    assert deleted.status_code == 204
    assert client.get(f"{API}/{token}", headers=STUDENT).status_code == 404
    assert client.get(f"{API}?kind=writing_work", headers=STUDENT).json()["items"] == []

    async def remaining() -> tuple[int, int, int]:
        async with SessionLocal() as db:
            version_count = await db.scalar(
                select(func.count())
                .select_from(WritingVersion)
                .where(WritingVersion.work_id == work_id)
            )
            feedback_count = await db.scalar(
                select(func.count())
                .select_from(WritingFeedback)
                .join(WritingVersion, WritingVersion.id == WritingFeedback.version_id)
                .where(WritingVersion.work_id == work_id)
            )
            return (
                int(await db.scalar(select(func.count()).select_from(WritingWork).where(WritingWork.id == work_id)) or 0),
                int(version_count or 0),
                int(feedback_count or 0),
            )

    assert _run(remaining()) == (0, 0, 0)
    assert client.get(API, headers=STUDENT).json()["storage"]["texts"]["bytes"] == 0


def test_legacy_math_save_rename_and_delete_still_work(client):
    created = client.post(API, headers=STUDENT, json=_plot_body())
    assert created.status_code == 201, created.text
    plot = created.json()
    assert plot["payload"]["functions"] == ["x^2"]
    assert plot["renamable"] is True
    assert plot["deletable"] is True
    assert plot["purpose"] is None

    renamed = client.patch(
        f"{API}/{plot['id']}", headers=STUDENT, json={"title": "改名函数图"}
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "改名函数图"
    assert renamed.json()["payload"]["functions"] == ["x^2"]

    detail = client.get(f"{API}/{plot['id']}", headers=STUDENT)
    assert detail.status_code == 200
    assert detail.json()["payload"]["xRange"] == [-5, 5]

    deleted = client.delete(f"{API}/{plot['id']}", headers=STUDENT)
    assert deleted.status_code == 204

    calculation = client.post(
        API,
        headers=STUDENT,
        json={
            "kind": "calculation",
            "title": "旧计算",
            "payload": {
                "expression": "sin(30)",
                "result": 0.5,
                "angleMode": "DEG",
                "history": [{"expression": "1+1", "result": 2, "angleMode": "deg"}],
            },
        },
    )
    assert calculation.status_code == 201, calculation.text
    calc = calculation.json()
    assert calc["payload"]["angleMode"] == "deg"
    assert calc["summary"] == "sin(30) = 0.5"
    calc_rename = client.patch(
        f"{API}/{calc['id']}", headers=STUDENT, json={"title": "新计算"}
    )
    assert calc_rename.status_code == 200
    assert calc_rename.json()["title"] == "新计算"
    assert json.loads(json.dumps(calc_rename.json()["payload"]))["result"] == 0.5
