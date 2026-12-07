"""定向覆盖 Oracle 后端素材 findings（P1/P2×2/P4）的回归用例。"""

from __future__ import annotations

import asyncio

from sqlalchemy import func, select

from app.db.engine import SessionLocal
from app.models import ContentItem, MemoryItem, WritingMaterial
from tests.conftest import auth_headers

API = "/api/v1/chinese/materials"
MATCH_API = "/api/v1/chinese/wenshu/material-matches"
LIBRARY_API = "/api/v1/me/library"
STUDENT = auth_headers()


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


def _seed_card(card_id: str, *, verification: str = "pending", source: str | None = "《苏东坡传》",
               text: str = "苏轼在黄州写下《赤壁赋》，以旷达化解困顿。ALPHATOKEN") -> None:
    payload: dict = {
        "id": card_id,
        "type": "person",
        "title": "苏轼：旷达与自持",
        "text": text,
        "themes": ["旷达", "逆境"],
    }
    if source is not None:
        payload["source"] = source

    async def run():
        async with SessionLocal() as db:
            db.add(
                ContentItem(
                    subject="chinese",
                    kind="material",
                    stem={"collection": "materials", "payload": payload},
                    source_type="bank",
                    verification_status=verification,
                    source_key=f"wenshu:materials:{card_id}",
                )
            )
            await db.commit()

    _run(run())


def _payload(card_id: str = "m01", **overrides) -> dict:
    base = {
        "cardId": card_id,
        "kind": "person",
        "title": "苏轼：旷达与自持",
        "content": "客户端自报的正文，必须被服务端快照覆盖。",
        "themes": ["旷达"],
        "angles": [],
        "source": "客户端自报的来源",
        "note": "个人备注",
    }
    base.update(overrides)
    return base


# P1：运营下架（failed）不可被普通收藏恢复 -------------------------------


def test_failed_collect_is_not_revived_by_plain_collect(client):
    _seed_card("m01")
    owned = client.post(f"{API}/collect", headers=STUDENT, json=_payload()).json()

    async def review_remove():
        async with SessionLocal() as db:
            row = await db.get(WritingMaterial, owned["id"])
            row.verification = "failed"
            memory = await db.scalar(
                select(MemoryItem).where(
                    MemoryItem.source_type == "writing_material",
                    MemoryItem.source_id == str(row.id),
                )
            )
            if memory is not None:
                await db.delete(memory)
            await db.commit()

    _run(review_remove())
    assert _count(MemoryItem) == 0

    replay = client.post(f"{API}/collect", headers=STUDENT, json=_payload())
    assert replay.status_code == 200, replay.text
    assert replay.json()["id"] == owned["id"]
    # failed 仅审核恢复：verification 不变、不同步记忆。
    assert replay.json()["verification"] == "failed"

    async def state():
        async with SessionLocal() as db:
            row = await db.get(WritingMaterial, owned["id"])
            return row.verification, row.uncollected_at

    verification, _ = _run(state())
    assert verification == "failed"
    assert _count(MemoryItem) == 0


# P2：取消收藏后不可再匹配 / 通用更新与详情不可见 -------------------------


def test_uncollected_material_excluded_from_match_and_library(client):
    _seed_card("m01")
    owned = client.post(f"{API}/collect", headers=STUDENT, json=_payload()).json()

    before = client.post(
        MATCH_API, headers=STUDENT, json={"text": "ALPHATOKEN 黄州", "scope": "personal"}
    )
    assert before.status_code == 200, before.text
    assert any(
        match["scope"] == "personal" and match["materialId"] == str(owned["id"])
        for match in before.json()["matches"]
    )

    assert client.delete(f"{API}/collect/m01", headers=STUDENT).status_code == 204

    after = client.post(
        MATCH_API, headers=STUDENT, json={"text": "ALPHATOKEN 黄州", "scope": "personal"}
    )
    assert after.status_code == 200, after.text
    assert all(
        not (match["scope"] == "personal" and match["materialId"] == str(owned["id"]))
        for match in after.json()["matches"]
    )

    token = f"writing_material:{owned['id']}"
    detail = client.get(f"{LIBRARY_API}/{token}", headers=STUDENT)
    assert detail.status_code == 404, detail.text
    assert detail.json()["error"]["code"] == "library_not_found"

    patched = client.patch(
        f"{LIBRARY_API}/{token}", headers=STUDENT, json={"title": "改名"}
    )
    assert patched.status_code == 404, patched.text
    assert patched.json()["error"]["code"] == "library_not_found"


# P3：旧副本歧义必须明确冲突 --------------------------------------------


def test_legacy_ambiguity_returns_explicit_conflict(client):
    _seed_card("m01")
    snapshot_content = "苏轼在黄州写下《赤壁赋》，以旷达化解困顿。ALPHATOKEN"
    for _ in range(2):
        response = client.post(
            API,
            headers=STUDENT,
            json={
                "kind": "person",
                "title": "苏轼：旷达与自持",
                "content": snapshot_content,
                "themes": ["旷达"],
                "source": "《苏东坡传》",
            },
        )
        assert response.status_code == 200, response.text

    conflict = client.post(f"{API}/collect", headers=STUDENT, json=_payload())
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["error"]["code"] == "material_legacy_conflict"
    assert _count(WritingMaterial) == 2


def test_sourceless_note_is_not_claimed(client):
    _seed_card("m01")
    snapshot_content = "苏轼在黄州写下《赤壁赋》，以旷达化解困顿。ALPHATOKEN"
    legacy = client.post(
        API,
        headers=STUDENT,
        json={
            "kind": "person",
            "title": "苏轼：旷达与自持",
            "content": snapshot_content,
            "themes": ["旷达"],
        },
    ).json()
    assert legacy["source"] is None

    collected = client.post(f"{API}/collect", headers=STUDENT, json=_payload())
    assert collected.status_code == 200, collected.text
    assert collected.json()["id"] != legacy["id"]
    assert _count(WritingMaterial) == 2


def test_collect_without_card_source_evidence_creates_new(client):
    _seed_card("m09", source=None)
    legacy = client.post(
        API,
        headers=STUDENT,
        json={
            "kind": "person",
            "title": "苏轼：旷达与自持",
            "content": "苏轼在黄州写下《赤壁赋》，以旷达化解困顿。ALPHATOKEN",
            "themes": ["旷达"],
            "source": "《苏东坡传》",
        },
    ).json()

    collected = client.post(f"{API}/collect", headers=STUDENT, json=_payload("m09"))
    assert collected.status_code == 200, collected.text
    assert collected.json()["id"] != legacy["id"]
    assert collected.json()["source"] is None
    assert _count(WritingMaterial) == 2


# P4：客户端自报公开卡必须以服务端快照建素材 -----------------------------


def test_collect_uses_server_snapshot_not_client_claims(client):
    _seed_card("m01")
    forged = _payload(
        kind="quote",
        title="伪造的标题",
        content="伪造的正文，与公开卡完全不同。",
        themes=["伪造"],
        source="https://evil.example/x",
    )
    response = client.post(f"{API}/collect", headers=STUDENT, json=forged)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["kind"] == "person"
    assert body["title"] == "苏轼：旷达与自持"
    assert "伪造" not in body["content"]
    assert "ALPHATOKEN" in body["content"]
    assert body["themes"] == ["旷达", "逆境"]
    assert body["source"] == "《苏东坡传》"


def test_collect_unknown_card_is_not_found(client):
    response = client.post(f"{API}/collect", headers=STUDENT, json=_payload("no-such-card"))
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "material_card_not_found"
    assert _count(WritingMaterial) == 0


def test_collect_failed_card_is_not_found(client):
    _seed_card("m01", verification="failed")
    response = client.post(f"{API}/collect", headers=STUDENT, json=_payload())
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "material_card_not_found"
    assert _count(WritingMaterial) == 0
