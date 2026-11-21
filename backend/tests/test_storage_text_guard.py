import asyncio

import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.db.engine import SessionLocal
from app.models.user import User
from app.models.writing import WritingMaterial
from tests.conftest import auth_headers

FREE = auth_headers()


def _count_materials(uid: str = "uid-student") -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            user_id = (
                await db.execute(select(User.id).where(User.authentik_uid == uid))
            ).scalar_one()
            return await db.scalar(
                select(func.count())
                .select_from(WritingMaterial)
                .where(WritingMaterial.user_id == user_id)
            )

    return asyncio.run(run())


def _seed_material(content: str) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            user_id = (
                await db.execute(select(User.id).where(User.authentik_uid == "uid-student"))
            ).scalar_one()
            db.add(
                WritingMaterial(user_id=user_id, kind="note", title="seed", content=content)
            )
            await db.commit()

    asyncio.run(run())


def _create(client, content: str, title: str = "素材"):
    return client.post(
        "/api/v1/chinese/materials",
        headers=FREE,
        json={"kind": "note", "title": title, "content": content},
    )


def test_create_material_blocked_when_over_quota(client, monkeypatch: pytest.MonkeyPatch):
    client.get("/api/v1/me/storage", headers=FREE)
    monkeypatch.setattr(settings, "storage_mb_free", 0)

    response = _create(client, "一段素材")
    assert response.status_code == 413
    error = response.json()["error"]
    assert error["code"] == "storage_quota_exceeded"
    assert error["message"] == "storage quota exceeded"
    assert error["request_id"]
    assert error["detail"] == {"usedBytes": 0, "limitBytes": 0}
    assert _count_materials() == 0


def test_patch_material_increment_blocked(client, monkeypatch: pytest.MonkeyPatch):
    client.get("/api/v1/me/storage", headers=FREE)
    _seed_material("短句")
    monkeypatch.setattr(settings, "storage_mb_free", 0)
    material_id = client.get("/api/v1/chinese/materials", headers=FREE).json()[0]["id"]

    grown = _patch(client, material_id, "短句加长了很多内容")
    assert grown.status_code == 413
    error = grown.json()["error"]
    assert error["code"] == "storage_quota_exceeded"
    assert error["detail"] == {"usedBytes": len("短句".encode()), "limitBytes": 0}
    assert client.get("/api/v1/chinese/materials", headers=FREE).json()[0]["content"] == "短句"


def test_patch_material_decrease_or_equal_allowed(client, monkeypatch: pytest.MonkeyPatch):
    client.get("/api/v1/me/storage", headers=FREE)
    _seed_material("短句加长了很多内容")
    monkeypatch.setattr(settings, "storage_mb_free", 0)
    material_id = client.get("/api/v1/chinese/materials", headers=FREE).json()[0]["id"]

    shrunk = _patch(client, material_id, "短句")
    assert shrunk.status_code == 200
    assert shrunk.json()["content"] == "短句"

    equal = _patch(client, material_id, "短句")
    assert equal.status_code == 200
    assert equal.json()["content"] == "短句"

    other_field = client.patch(
        f"/api/v1/chinese/materials/{material_id}", headers=FREE, json={"title": "新标题"}
    )
    assert other_field.status_code == 200
    assert other_field.json()["title"] == "新标题"


def test_material_write_within_quota(client):
    created = _create(client, "正常素材")
    assert created.status_code == 200
    assert created.json()["content"] == "正常素材"

    material_id = created.json()["id"]
    updated = _patch(client, material_id, "正常素材扩展")
    assert updated.status_code == 200
    assert updated.json()["content"] == "正常素材扩展"


def _patch(client, material_id: int, content: str):
    return client.patch(
        f"/api/v1/chinese/materials/{material_id}",
        headers=FREE,
        json={"content": content},
    )
