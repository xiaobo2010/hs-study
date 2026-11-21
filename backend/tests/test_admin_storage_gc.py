import shutil
import uuid
from pathlib import Path

import pytest

from app.core.config import settings
from tests.conftest import auth_headers

UPLOADS_ROOT = Path("/tmp/opencode/hs_uploads_gc")
PNG_BYTES = b"\x89PNG\r\n\x1a\n gc payload"
PNG_OTHER = b"\x89PNG\r\n\x1a\n gc payload two"
ORPHAN_BYTES = b"\xff\xd8\xff orphan jpeg payload"
INVALID_NAME = "not-an-asset.jpg"

STUDENT = auth_headers()
PREMIUM = auth_headers(uid="uid-premium2", username="premium2", groups="study-users,study-premium")
OWNER = auth_headers(uid="uid-owner-gc", username="ownergc", groups="study-users,admins")

GC_URL = "/api/v1/admin/storage/gc"


@pytest.fixture()
def storage_dir(monkeypatch: pytest.MonkeyPatch) -> Path:
    if UPLOADS_ROOT.exists():
        shutil.rmtree(UPLOADS_ROOT)
    monkeypatch.setattr(settings, "storage_dir", str(UPLOADS_ROOT))
    return UPLOADS_ROOT


def _upload(client, headers=STUDENT, content: bytes = PNG_BYTES, name: str = "page.png"):
    response = client.post(
        "/api/v1/assets",
        headers=headers,
        files={"file": (name, content, "image/png")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _seed(storage_dir: Path) -> tuple[str, str]:
    storage_dir.mkdir(parents=True, exist_ok=True)
    orphan = uuid.uuid4().hex + ".jpg"
    (storage_dir / orphan).write_bytes(ORPHAN_BYTES)
    (storage_dir / INVALID_NAME).write_bytes(b"invalid name payload")
    return orphan, INVALID_NAME


def test_gc_preview_keeps_orphans(client, storage_dir: Path):
    _upload(client)
    _upload(client, headers=PREMIUM, content=PNG_OTHER, name="other.png")
    orphan, invalid = _seed(storage_dir)

    response = client.post(GC_URL, headers=OWNER, json={})
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "dryRun": True,
        "scannedFiles": 1,
        "orphanCount": 1,
        "orphanBytes": len(ORPHAN_BYTES),
        "removedCount": 0,
        "removedBytes": 0,
        "missingBlobCount": 0,
    }
    assert (storage_dir / orphan).exists()
    assert (storage_dir / invalid).exists()
    assert len(list(storage_dir.iterdir())) == 2


def test_gc_execute_removes_orphans_only(client, storage_dir: Path):
    asset = _upload(client)
    orphan, invalid = _seed(storage_dir)

    response = client.post(GC_URL, headers=OWNER, json={"dryRun": False})
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "dryRun": False,
        "scannedFiles": 1,
        "orphanCount": 1,
        "orphanBytes": len(ORPHAN_BYTES),
        "removedCount": 1,
        "removedBytes": len(ORPHAN_BYTES),
        "missingBlobCount": 0,
    }
    assert not (storage_dir / orphan).exists()
    assert (storage_dir / invalid).exists()
    assert asset["sizeBytes"] == len(PNG_BYTES)
    assert client.get(f"/api/v1/assets/{asset['id']}/meta", headers=STUDENT).status_code == 200


def test_gc_defaults_to_dry_run_without_body(client, storage_dir: Path):
    _seed(storage_dir)

    response = client.post(GC_URL, headers=OWNER)
    assert response.status_code == 200
    body = response.json()
    assert body["dryRun"] is True
    assert body["orphanCount"] == 1
    assert body["removedCount"] == 0


def test_gc_requires_owner(client, storage_dir: Path):
    _seed(storage_dir)

    response = client.post(GC_URL, headers=STUDENT, json={"dryRun": False})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "owner_required"
