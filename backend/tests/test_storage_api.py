import asyncio
import shutil
from pathlib import Path

import pytest
from sqlalchemy import func, select, update

from app.core.config import settings
from app.db.engine import SessionLocal
from app.models.ai import AiModel
from app.models.asset_blob import AssetBlob
from app.models.user import User
from app.models.writing import WritingMaterial, WritingVersion, WritingWork
from tests.conftest import auth_headers

UPLOADS_ROOT = Path("/tmp/opencode/hs_uploads_storage")
PNG_BYTES = b"\x89PNG\r\n\x1a\n storage quota payload"
PNG_OTHER = b"\x89PNG\r\n\x1a\n another payload"
FREE = auth_headers()
PREMIUM = auth_headers(uid="uid-premium", username="premium", groups="study-users,study-premium")
OWNER = auth_headers(uid="uid-owner", username="owner", groups="admins,study-users")


def _blob_count() -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return await db.scalar(select(func.count()).select_from(AssetBlob))

    return asyncio.run(run())


@pytest.fixture()
def storage_dir(monkeypatch: pytest.MonkeyPatch) -> Path:
    if UPLOADS_ROOT.exists():
        shutil.rmtree(UPLOADS_ROOT)
    monkeypatch.setattr(settings, "storage_dir", str(UPLOADS_ROOT))
    return UPLOADS_ROOT


def _upload(client, headers=FREE, content: bytes = PNG_BYTES, name: str = "page.png"):
    return client.post(
        "/api/v1/assets",
        headers=headers,
        files={"file": (name, content, "image/png")},
    )


def _user_id(uid: str) -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return (
                await db.execute(select(User.id).where(User.authentik_uid == uid))
            ).scalar_one()

    return asyncio.run(run())


def _add_writing(user_id: int, material: str, text: str) -> None:
    async def run() -> None:
        async with SessionLocal() as db:
            work = WritingWork(
                user_id=user_id, subject="chinese", work_type="composition", title="习作"
            )
            db.add(work)
            await db.flush()
            db.add(
                WritingMaterial(
                    user_id=user_id, kind="note", title="素材", content=material
                )
            )
            db.add(WritingVersion(work_id=work.id, version_no=1, text=text))
            await db.commit()

    asyncio.run(run())


def test_me_storage_empty_user(client, storage_dir: Path):
    response = client.get("/api/v1/me/storage", headers=FREE)
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "plan": "free",
        "usedBytes": 0,
        "limitBytes": settings.storage_mb_free * 1024 * 1024,
        "maxUploadMb": settings.asset_max_mb_free,
        "assets": {"count": 0, "bytes": 0},
        "texts": {"bytes": 0},
        "library": {"count": 0, "bytes": 0},
    }


def test_me_storage_max_upload_mb_follows_plan(client, storage_dir: Path):
    free = client.get("/api/v1/me/storage", headers=FREE).json()
    premium = client.get("/api/v1/me/storage", headers=PREMIUM).json()
    owner = client.get("/api/v1/me/storage", headers=OWNER).json()
    assert free["maxUploadMb"] == 10
    assert premium["maxUploadMb"] == 25
    assert owner["maxUploadMb"] == 100


def test_me_storage_tracks_assets_and_texts(client, storage_dir: Path):
    created = _upload(client)
    assert created.status_code == 201
    user_id = _user_id("uid-student")
    _add_writing(user_id, "中文素材", "第一篇作文")

    body = client.get("/api/v1/me/storage", headers=FREE).json()
    assert body["assets"] == {"count": 1, "bytes": len(PNG_BYTES)}
    assert body["texts"]["bytes"] == len("中文素材".encode()) + len("第一篇作文".encode())
    assert body["texts"]["bytes"] == 27
    assert body["usedBytes"] == len(PNG_BYTES) + 27
    assert body["limitBytes"] == settings.storage_mb_free * 1024 * 1024


def test_upload_blocked_when_quota_exceeded(client, storage_dir: Path, monkeypatch: pytest.MonkeyPatch):
    first = _upload(client)
    assert first.status_code == 201
    assert _blob_count() == 1

    monkeypatch.setattr(settings, "storage_mb_free", 0)
    response = _upload(client, content=PNG_OTHER, name="other.png")
    assert response.status_code == 413
    error = response.json()["error"]
    assert error["code"] == "storage_quota_exceeded"
    assert error["detail"] == {"usedBytes": len(PNG_BYTES), "limitBytes": 0}
    assert error["request_id"]
    assert _blob_count() == 1
    assert len(client.get("/api/v1/assets", headers=FREE).json()) == 1


def test_dedup_upload_allowed_when_over_quota(client, storage_dir: Path, monkeypatch: pytest.MonkeyPatch):
    first = _upload(client)
    assert first.status_code == 201
    monkeypatch.setattr(settings, "storage_mb_free", 0)
    response = _upload(client, name="copy.png")
    assert response.status_code == 200
    assert response.json()["id"] == first.json()["id"]
    assert _blob_count() == 1


def test_single_file_limit_follows_plan(client, storage_dir: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "asset_max_mb_free", 0)
    blocked = _upload(client)
    assert blocked.status_code == 413
    assert blocked.json()["error"]["code"] == "ASSET_TOO_LARGE"

    allowed = _upload(client, headers=PREMIUM, content=PNG_OTHER)
    assert allowed.status_code == 201


def test_plans_public_and_gate_filtered(client):
    async def seed() -> None:
        async with SessionLocal() as db:
            await db.execute(update(AiModel).values(enabled=False))
            db.add_all(
                [
                    AiModel(name="gpt-4o-mini", rate=1, enabled=True),
                    AiModel(name="o3-pro", rate=1, min_plan="premium", enabled=True),
                    AiModel(name="gpt-disabled", rate=1, enabled=False),
                ]
            )
            await db.commit()

    asyncio.run(seed())

    response = client.get("/api/v1/account/plans")
    assert response.status_code == 200
    plans = {item["key"]: item for item in response.json()["plans"]}
    assert set(plans) == {"free", "premium", "ultra"}

    assert plans["premium"]["monthlyAf"] == 3000
    assert plans["premium"]["dailyAf"] == 200
    assert plans["premium"]["storageMb"] == 10240
    assert plans["premium"]["maxUploadMb"] == 25
    assert plans["premium"]["memoryLimit"] == 5000
    assert plans["premium"]["rateMultiplier"] == 3
    assert plans["premium"]["models"] == ["gpt-4o-mini", "o3-pro"]

    assert plans["ultra"]["monthlyAf"] == 6000
    assert plans["ultra"]["dailyAf"] == 400
    assert plans["ultra"]["storageMb"] == 20480
    assert plans["ultra"]["maxUploadMb"] == 50
    assert plans["ultra"]["memoryLimit"] == 10000
    assert plans["ultra"]["rateMultiplier"] == 5
    assert plans["ultra"]["models"] == ["gpt-4o-mini", "o3-pro"]

    assert plans["free"]["monthlyAf"] == 500
    assert plans["free"]["storageMb"] == 1024
    assert plans["free"]["maxUploadMb"] == 10
    assert plans["free"]["memoryLimit"] == 200
    assert plans["free"]["rateMultiplier"] == 1
    assert plans["free"]["models"] == ["gpt-4o-mini"]
    assert "gpt-disabled" not in plans["free"]["models"]
