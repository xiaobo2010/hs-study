import asyncio
import hashlib
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.ai import ocr
from app.ai.config import ai_settings
from app.core.config import settings
from app.db.engine import SessionLocal
from app.models.ai import AiModel
from app.models.asset import Asset
from app.models.asset_blob import AssetBlob
from tests.conftest import auth_headers

BACKEND_ROOT = Path(__file__).resolve().parents[1]
PNG_BYTES = b"\x89PNG\r\n\x1a\n blob payload"
PNG_OTHER = b"\x89PNG\r\n\x1a\n blob payload two"


def _upload(client, content: bytes = PNG_BYTES, name: str = "page.png", headers=None):
    return client.post(
        "/api/v1/assets",
        headers=headers or auth_headers(),
        files={"file": (name, content, "image/png")},
    )


def _count(model) -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return await db.scalar(select(func.count()).select_from(model))

    return asyncio.run(run())


def _blob_content(asset_id: int) -> bytes | None:
    async def run() -> bytes | None:
        async with SessionLocal() as db:
            return await db.scalar(
                select(AssetBlob.content).where(AssetBlob.asset_id == asset_id)
            )

    return asyncio.run(run())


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


def test_upload_persists_blob_bytes(client):
    response = _upload(client)
    assert response.status_code == 201
    created = response.json()

    assert _count(AssetBlob) == 1
    assert _blob_content(created["id"]) == PNG_BYTES

    served = client.get(f"/api/v1/assets/{created['id']}", headers=auth_headers())
    assert served.status_code == 200
    assert served.content == PNG_BYTES
    assert served.headers["content-type"].startswith("image/png")
    assert served.headers["content-disposition"] == f'inline; filename="asset-{created["id"]}"'


def test_dedup_upload_keeps_single_blob(client):
    first = _upload(client)
    assert first.status_code == 201
    second = _upload(client, name="copy.png")
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]

    assert _count(Asset) == 1
    assert _count(AssetBlob) == 1
    assert _blob_content(first.json()["id"]) == PNG_BYTES


def test_storage_quota_rejection_writes_no_rows(client, monkeypatch: pytest.MonkeyPatch):
    first = _upload(client)
    assert first.status_code == 201
    monkeypatch.setattr(settings, "storage_mb_free", 0)

    blocked = _upload(client, content=PNG_OTHER, name="other.png")
    assert blocked.status_code == 413
    error = blocked.json()["error"]
    assert error["code"] == "storage_quota_exceeded"
    assert error["detail"] == {"usedBytes": len(PNG_BYTES), "limitBytes": 0}

    assert _count(Asset) == 1
    assert _count(AssetBlob) == 1
    assert _blob_content(first.json()["id"]) == PNG_BYTES


def test_single_file_limit_rejection_writes_no_rows(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "asset_max_mb_free", 0)

    blocked = _upload(client)
    assert blocked.status_code == 413
    assert blocked.json()["error"]["code"] == "ASSET_TOO_LARGE"

    assert _count(Asset) == 0
    assert _count(AssetBlob) == 0


def test_delete_removes_blob(client):
    created = _upload(client).json()
    assert _count(AssetBlob) == 1

    response = client.delete(f"/api/v1/assets/{created['id']}", headers=auth_headers())
    assert response.status_code == 204
    assert _count(Asset) == 0
    assert _count(AssetBlob) == 0
    assert client.get(f"/api/v1/assets/{created['id']}", headers=auth_headers()).status_code == 404


def test_ocr_endpoint_reads_blob(client, vision_ready):
    created = _upload(client).json()

    async def fake_completion(payload, invocation=None):
        return {
            "choices": [{"message": {"content": "识别出的文本"}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 1500},
        }

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(ocr.providers, "chat_completion", fake_completion)
        response = client.post(f"/api/v1/assets/{created['id']}/ocr", headers=auth_headers())

    assert response.status_code == 200
    assert response.json()["status"] == "done"
    assert response.json()["text"] == "识别出的文本"


def _alembic(db_path: Path, *args: str, storage_dir: Path | None = None) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path}"
    if storage_dir is not None:
        env["STORAGE_DIR"] = str(storage_dir)
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )


def _has_table(db_path: Path, table: str) -> bool:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
    return row is not None


def _seed_asset(db_path: Path, filename: str, payload: bytes) -> int:
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO users (authentik_uid, role, plan) "
            "VALUES ('mig-uid', 'student', 'free')"
        )
        user_id = conn.execute("SELECT id FROM users").fetchone()[0]
        cursor = conn.execute(
            "INSERT INTO assets (user_id, mime, size_bytes, sha256, filename, ocr_status) "
            "VALUES (?, 'image/png', ?, ?, ?, 'none')",
            (user_id, len(payload), hashlib.sha256(filename.encode()).hexdigest(), filename),
        )
        conn.commit()
        return cursor.lastrowid


def test_clean_upgrade_head_creates_blob_table(tmp_path: Path):
    db_path = tmp_path / "clean.db"
    result = _alembic(db_path, "upgrade", "head", storage_dir=tmp_path / "uploads")
    assert result.returncode == 0, result.stderr
    assert _has_table(db_path, "assets")
    assert _has_table(db_path, "asset_blobs")


def test_backfill_reads_legacy_files(tmp_path: Path):
    db_path = tmp_path / "backfill.db"
    storage_dir = tmp_path / "uploads"
    storage_dir.mkdir()
    payload = b"\x89PNG\r\n\x1a\n legacy bytes"
    (storage_dir / ("b" * 32 + ".png")).write_bytes(payload)

    result = _alembic(db_path, "upgrade", "f2c8d5b70a14", storage_dir=storage_dir)
    assert result.returncode == 0, result.stderr
    assert not _has_table(db_path, "asset_blobs")

    filled_id = _seed_asset(db_path, "b" * 32 + ".png", payload)
    missing_id = _seed_asset(db_path, "c" * 32 + ".png", b"gone")

    result = _alembic(db_path, "upgrade", "head", storage_dir=storage_dir)
    assert result.returncode == 0, result.stderr
    assert _has_table(db_path, "asset_blobs")

    with sqlite3.connect(db_path) as conn:
        rows = dict(conn.execute("SELECT asset_id, content FROM asset_blobs").fetchall())
    assert bytes(rows[filled_id]) == payload
    assert missing_id not in rows


def test_downgrade_drops_blob_table(tmp_path: Path):
    db_path = tmp_path / "downgrade.db"
    result = _alembic(db_path, "upgrade", "head", storage_dir=tmp_path / "uploads")
    assert result.returncode == 0, result.stderr
    assert _has_table(db_path, "asset_blobs")

    result = _alembic(db_path, "downgrade", "f2c8d5b70a14", storage_dir=tmp_path / "uploads")
    assert result.returncode == 0, result.stderr
    assert not _has_table(db_path, "asset_blobs")
    assert _has_table(db_path, "assets")
