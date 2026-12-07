from __future__ import annotations

import asyncio

from sqlalchemy import func, select

from app.db.engine import SessionLocal
from app.models import ContentItem, MemoryItem, WritingMaterial
from tests.conftest import auth_headers

API = "/api/v1/chinese/materials"
STUDENT = auth_headers()
OTHER = auth_headers(uid="uid-collect-other", username="collect-other")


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


def _row(material_id: int) -> WritingMaterial | None:
    async def run():
        async with SessionLocal() as db:
            return await db.get(WritingMaterial, material_id)

    return _run(run())


def _payload(card_id: str = "m01", **overrides) -> dict:
    base = {
        "cardId": card_id,
        "kind": "person",
        "title": "苏轼：旷达与自持",
        "content": "苏轼在黄州写下《赤壁赋》，以旷达化解困顿。",
        "themes": ["旷达", "逆境"],
        "angles": [],
        "source": "《苏东坡传》",
        "note": "适用：逆境中的精神自由",
    }
    base.update(overrides)
    return base


def _seed_cards(*card_ids: str) -> None:
    """在有效公开目录中 seeding 与 _payload() 对应的卡快照（无 quote，正文即 text）。"""

    async def run():
        async with SessionLocal() as db:
            for card_id in card_ids:
                db.add(
                    ContentItem(
                        subject="chinese",
                        kind="material",
                        stem={
                            "collection": "materials",
                            "payload": {
                                "id": card_id,
                                "type": "person",
                                "title": "苏轼：旷达与自持",
                                "text": "苏轼在黄州写下《赤壁赋》，以旷达化解困顿。",
                                "themes": ["旷达", "逆境"],
                                "source": "《苏东坡传》",
                            },
                        },
                        source_type="bank",
                        verification_status="pending",
                        source_key=f"wenshu:materials:{card_id}",
                    )
                )
            await db.commit()

    _run(run())


def test_collect_is_idempotent_and_survives_reload(client):
    _seed_cards("m01")
    first = client.post(f"{API}/collect", headers=STUDENT, json=_payload())
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["wenshuCardId"] == "m01"

    replay = client.post(f"{API}/collect", headers=STUDENT, json=_payload())
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == body["id"]
    assert _count(WritingMaterial) == 1
    assert _count(MemoryItem) == 1

    listed = client.get(f"{API}/collected", headers=STUDENT)
    assert listed.status_code == 200, listed.text
    assert [item["id"] for item in listed.json()] == [body["id"]]
    normal = client.get(API, headers=STUDENT).json()
    assert [item["wenshuCardId"] for item in normal] == ["m01"]


def test_collect_reuses_exact_legacy_copy_without_duplicating(client):
    _seed_cards("m01")
    legacy = client.post(
        API,
        headers=STUDENT,
        json={
            "kind": "person",
            "title": "苏轼：旷达与自持",
            "content": "苏轼在黄州写下《赤壁赋》，以旷达化解困顿。",
            "themes": ["旷达"],
            "source": "《苏东坡传》",
        },
    ).json()

    collected = client.post(f"{API}/collect", headers=STUDENT, json=_payload())
    assert collected.status_code == 200, collected.text
    assert collected.json()["id"] == legacy["id"]
    assert collected.json()["content"] == "苏轼在黄州写下《赤壁赋》，以旷达化解困顿。"
    assert collected.json()["wenshuCardId"] == "m01"
    assert _count(WritingMaterial) == 1
    assert client.delete(f"{API}/collect/m01", headers=STUDENT).status_code == 204
    assert client.get(API, headers=STUDENT).json() == []
    assert client.get(f"{API}/collected", headers=STUDENT).json() == []
    restored = client.post(f"{API}/collect", headers=STUDENT, json=_payload()).json()
    assert restored["id"] == legacy["id"]
    assert restored["content"] == legacy["content"]


def test_collect_does_not_claim_edited_legacy_copy(client):
    _seed_cards("m01")
    legacy = client.post(
        API,
        headers=STUDENT,
        json={
            "kind": "person",
            "title": "苏轼：旷达与自持",
            "content": "用户改过的正文，不能被收藏流程覆盖。",
            "themes": ["旷达"],
            "source": "《苏东坡传》",
        },
    ).json()

    collected = client.post(f"{API}/collect", headers=STUDENT, json=_payload())
    assert collected.status_code == 200, collected.text
    assert collected.json()["id"] != legacy["id"]
    assert collected.json()["content"] == "苏轼在黄州写下《赤壁赋》，以旷达化解困顿。"
    assert _count(WritingMaterial) == 2
    assert _row(legacy["id"]).wenshu_card_id is None


def test_uncollect_is_idempotent_and_does_not_touch_other_users(client):
    _seed_cards("m01")
    owned = client.post(f"{API}/collect", headers=STUDENT, json=_payload()).json()

    stranger = client.post(f"{API}/collect", headers=OTHER, json=_payload())
    assert stranger.status_code == 200, stranger.text
    assert stranger.json()["id"] != owned["id"]
    assert _count(WritingMaterial) == 2

    removed_other = client.delete(f"{API}/collect/m01", headers=OTHER)
    assert removed_other.status_code == 204
    assert client.get(f"{API}/collected", headers=OTHER).json() == []
    assert [row["id"] for row in client.get(API, headers=STUDENT).json()] == [owned["id"]]

    removed = client.delete(f"{API}/collect/m01", headers=STUDENT)
    assert removed.status_code == 204
    assert _count(WritingMaterial, WritingMaterial.uncollected_at.is_not(None)) == 2
    assert _count(MemoryItem) == 0

    again = client.delete(f"{API}/collect/m01", headers=STUDENT)
    assert again.status_code == 204


def test_collect_requires_card_id(client):
    payload = _payload()
    payload["cardId"] = "   "
    response = client.post(f"{API}/collect", headers=STUDENT, json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert _count(WritingMaterial) == 0


def test_collected_list_is_user_scoped_and_skips_failed_rows(client):
    _seed_cards("m01", "m02")
    owned = client.post(f"{API}/collect", headers=STUDENT, json=_payload()).json()
    client.post(f"{API}/collect", headers=OTHER, json=_payload("m02"))

    listed = client.get(f"{API}/collected", headers=STUDENT).json()
    assert [item["id"] for item in listed] == [owned["id"]]

    async def mark_failed():
        async with SessionLocal() as db:
            row = await db.get(WritingMaterial, owned["id"])
            row.verification = "failed"
            await db.commit()

    _run(mark_failed())
    assert client.get(f"{API}/collected", headers=STUDENT).json() == []
