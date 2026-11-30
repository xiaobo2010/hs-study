import asyncio
import shutil
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.ai import ocr, quota
from app.ai.config import ai_settings
from app.core.config import settings
from app.db.engine import SessionLocal
from app.models.ai import AiModel
from app.models.asset_blob import AssetBlob
from tests.conftest import auth_headers

UPLOADS_ROOT = Path("/tmp/opencode/hs_uploads_test")
PNG_BYTES = b"\x89PNG\r\n\x1a\n fake image payload"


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


@pytest.fixture()
def vision_ready(monkeypatch: pytest.MonkeyPatch):
    ai = ai_settings()
    monkeypatch.setattr(ai, "upstream_api_key", "sk-test")
    monkeypatch.setattr(ai, "ocr_mode", "auto")

    async def seed_vision():
        async with SessionLocal() as db:
            row = await db.scalar(select(AiModel).where(AiModel.name == ai.default_model))
            if row is None:
                db.add(
                    AiModel(
                        name=ai.default_model,
                        rate=1,
                        enabled=True,
                        capabilities=["vision"],
                    )
                )
            else:
                row.enabled = True
                row.capabilities = ["vision"]
            await db.commit()

    asyncio.run(seed_vision())
    return ai


def _upload(client, content: bytes = PNG_BYTES, name: str = "page.png", mime: str = "image/png"):
    return client.post(
        "/api/v1/assets",
        headers=auth_headers(),
        files={"file": (name, content, mime)},
    )


def test_upload_creates_asset_blob(client, storage_dir: Path):
    response = _upload(client)
    assert response.status_code == 201
    body = response.json()
    assert body["mime"] == "image/png"
    assert body["sizeBytes"] == len(PNG_BYTES)
    assert body["ocrStatus"] == "none"
    assert len(body["sha256"]) == 64
    assert _blob_count() == 1

    meta = client.get(f"/api/v1/assets/{body['id']}/meta", headers=auth_headers())
    assert meta.status_code == 200
    assert meta.json()["sha256"] == body["sha256"]

    listed = client.get("/api/v1/assets", headers=auth_headers())
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [body["id"]]


def test_upload_dedups_same_content(client, storage_dir: Path):
    first = _upload(client)
    assert first.status_code == 201
    second = _upload(client, name="copy.png")
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]
    assert _blob_count() == 1


def test_upload_rejects_bad_mime(client, storage_dir: Path):
    response = _upload(client, content=b"<html>", name="x.html", mime="text/html")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "ASSET_UNSUPPORTED_MEDIA"


def test_asset_bytes_served_with_media_type(client, storage_dir: Path):
    created = _upload(client).json()
    response = client.get(f"/api/v1/assets/{created['id']}", headers=auth_headers())
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/png")
    assert response.content == PNG_BYTES


def test_assets_isolated_between_users(client, storage_dir: Path):
    created = _upload(client).json()
    other = auth_headers(uid="uid-other", username="other")
    for path in ("", f"/{created['id']}", f"/{created['id']}/meta", f"/{created['id']}/ocr"):
        response = client.get(f"/api/v1/assets{path}", headers=other)
        assert response.status_code in (200, 404)
        if path:
            assert response.status_code == 404


def test_ocr_success_stores_result(client, storage_dir: Path, vision_ready):
    async def fake_completion(payload, invocation=None):
        return {
            "choices": [{"message": {"content": "识别出的文本"}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 1500},
        }

    created = _upload(client).json()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(ocr.providers, "chat_completion", fake_completion)
        response = client.post(f"/api/v1/assets/{created['id']}/ocr", headers=auth_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "done"
    assert body["text"] == "识别出的文本"
    assert body["units"] == 2

    stored = client.get(f"/api/v1/assets/{created['id']}/ocr", headers=auth_headers())
    assert stored.status_code == 200
    assert stored.json()["status"] == "done"
    assert stored.json()["text"] == "识别出的文本"


def test_ocr_quota_exceeded_returns_error_envelope(client, storage_dir: Path, vision_ready):
    created = _upload(client).json()

    async def fake_peek(db, user_id, role, amount=1):
        return False, 0, 0

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(quota, "peek", fake_peek)
        response = client.post(f"/api/v1/assets/{created['id']}/ocr", headers=auth_headers())
    assert response.status_code == 429
    body = response.json()
    assert body["error"]["code"] == "AI_QUOTA_EXCEEDED"
    assert body["error"]["detail"]["limit"] == 0


def test_ocr_no_provider_neutral_error(client, storage_dir: Path, monkeypatch):
    ai = ai_settings()
    monkeypatch.setattr(ai, "upstream_api_key", "")
    monkeypatch.setattr(ai, "ocr_mode", "auto")
    monkeypatch.setattr(settings, "tencent_ocr_secret_id", "")
    monkeypatch.setattr(settings, "tencent_ocr_secret_key", "")

    created = _upload(client).json()
    response = client.post(f"/api/v1/assets/{created['id']}/ocr", headers=auth_headers())
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AI_NO_PROVIDER"


def test_delete_removes_row_and_blob(client, storage_dir: Path):
    created = _upload(client).json()
    assert _blob_count() == 1
    response = client.delete(f"/api/v1/assets/{created['id']}", headers=auth_headers())
    assert response.status_code == 204
    assert _blob_count() == 0

    assert client.get(f"/api/v1/assets/{created['id']}", headers=auth_headers()).status_code == 404
    listed = client.get("/api/v1/assets", headers=auth_headers()).json()
    assert listed == []


def test_upload_requires_identity(client, storage_dir: Path):
    response = client.post(
        "/api/v1/assets",
        files={"file": ("a.png", PNG_BYTES, "image/png")},
    )
    assert response.status_code == 401
