import asyncio
import hashlib

import pytest
from sqlalchemy import select

from app.core import storage
from app.db.engine import SessionLocal
from app.models.asset import Asset
from app.models.asset_blob import AssetBlob
from app.models.user import User


def _seed(content: bytes) -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            user = User(authentik_uid="uid-storage-unit", role="student", plan="free")
            db.add(user)
            await db.flush()
            asset = Asset(
                user_id=user.id,
                mime="image/png",
                size_bytes=len(content),
                sha256=hashlib.sha256(content).hexdigest(),
                filename="legacy.png",
            )
            db.add(asset)
            await db.flush()
            await storage.put_blob(db, asset, content)
            await db.commit()
            return asset.id

    return asyncio.run(run())


def test_put_get_blob_roundtrip():
    content = b"\x89PNG fake bytes"
    asset_id = _seed(content)

    async def scenario():
        async with SessionLocal() as db:
            assert await storage.get_blob(db, asset_id) == content
            asset = await db.scalar(select(Asset).where(Asset.id == asset_id))
            await storage.put_blob(db, asset, b"replaced")
            await db.commit()
            assert await storage.get_blob(db, asset_id) == b"replaced"
            rows = (await db.scalars(select(AssetBlob))).all()
            assert len(rows) == 1

    asyncio.run(scenario())


def test_get_blob_missing_raises_not_found():
    async def scenario():
        async with SessionLocal() as db:
            with pytest.raises(storage.StorageError) as excinfo:
                await storage.get_blob(db, 4242)
            assert excinfo.value.code == "ASSET_NOT_FOUND"
            assert excinfo.value.status_code == 404

    asyncio.run(scenario())


def test_check_upload_rejects_bad_mime_and_size():
    with pytest.raises(storage.StorageError) as excinfo:
        storage.check_upload("image/gif", b"x")
    assert excinfo.value.code == "ASSET_UNSUPPORTED_MEDIA"
    with pytest.raises(storage.StorageError) as excinfo:
        storage.check_upload("image/png", b"")
    assert excinfo.value.code == "ASSET_EMPTY_FILE"
    with pytest.raises(storage.StorageError) as excinfo:
        storage.check_upload("image/png", b"x" * (storage.MAX_BYTES + 1))
    assert excinfo.value.code == "ASSET_TOO_LARGE"
    assert excinfo.value.status_code == 413


def test_compute_sha256():
    assert storage.compute_sha256(b"hello") == hashlib.sha256(b"hello").hexdigest()


def test_sanitize_name():
    assert storage.sanitize_name(None) is None
    assert storage.sanitize_name("  ") is None
    assert storage.sanitize_name("a/b\\c.png") == "a_b_c.png"
    assert storage.sanitize_name("x" * 300) == "x" * 255
