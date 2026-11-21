from __future__ import annotations

import hashlib

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset
from app.models.asset_blob import AssetBlob

ALLOWED_MIME = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
MAX_BYTES = 10 * 1024 * 1024


class StorageError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def sanitize_name(value: str | None) -> str | None:
    if not value:
        return None
    name = value.strip().replace("\\", "_").replace("/", "_")
    return name[:255] or None


def compute_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def check_upload(mime: str | None, content: bytes, max_bytes: int | None = None) -> None:
    if (mime or "").lower() not in ALLOWED_MIME:
        raise StorageError("ASSET_UNSUPPORTED_MEDIA", "only jpeg, png and webp images are accepted")
    if not content:
        raise StorageError("ASSET_EMPTY_FILE", "uploaded file is empty")
    limit_bytes = MAX_BYTES if max_bytes is None else max_bytes
    if len(content) > limit_bytes:
        raise StorageError(
            "ASSET_TOO_LARGE", f"file exceeds {limit_bytes // (1024 * 1024)} MB limit", 413
        )


async def put_blob(db: AsyncSession, asset: Asset, content: bytes) -> None:
    existing = await db.scalar(select(AssetBlob).where(AssetBlob.asset_id == asset.id))
    if existing is None:
        db.add(AssetBlob(asset_id=asset.id, content=content))
    else:
        existing.content = content


async def get_blob(db: AsyncSession, asset_id: int) -> bytes:
    stored = await db.scalar(select(AssetBlob.content).where(AssetBlob.asset_id == asset_id))
    if stored is None:
        raise StorageError("ASSET_NOT_FOUND", "asset not found", 404)
    return bytes(stored)


async def drop_blob(db: AsyncSession, asset_id: int) -> None:
    existing = await db.scalar(select(AssetBlob).where(AssetBlob.asset_id == asset_id))
    if existing is not None:
        await db.delete(existing)
