import ast
import asyncio
import base64
import importlib.util
import io
import json
import random
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, inspect, select, text

from app.ai.config import ai_settings
from app.db.engine import SessionLocal
from app.models import AdminAuditLog
from app.models.ai import AiModel
from tests.conftest import auth_headers

OWNER = auth_headers(uid="uid-ai-logo", username="ai-logo", groups="study-users,admins")
BASE = "/api/v1/admin/ai"
MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "a4d8e2c7f901_ai_model_logo_url.py"
)
LOGO_FORMATS = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "WEBP": "image/webp",
}


@pytest.fixture()
def master_key(monkeypatch: pytest.MonkeyPatch) -> str:
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(ai_settings(), "master_key", key)
    return key


def image_data_url(format_name: str, *, media_type: str | None = None, color=(20, 90, 180)) -> str:
    image = Image.new("RGB", (64, 40), color)
    buffer = io.BytesIO()
    image.save(buffer, format=format_name)
    payload = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:{media_type or LOGO_FORMATS[format_name]};base64,{payload}"


def oversized_png_data_url() -> str:
    image = Image.frombytes("RGB", (900, 900), random.Random(7).randbytes(900 * 900 * 3))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    payload = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{payload}"


def create_provider(client: TestClient, name: str = "logo-provider") -> dict:
    response = client.post(
        f"{BASE}/providers",
        headers=OWNER,
        json={"name": name, "baseUrl": "https://api.example.com/v1", "apiKey": "sk-logo-test"},
    )
    assert response.status_code == 201, response.text
    return response.json()["provider"]


def create_model(client: TestClient, provider_id: int, name: str, logo_url: str | None = None):
    body = {
        "name": name,
        "rate": 1.5,
        "providerId": provider_id,
        "upstreamName": f"{name}-upstream",
    }
    if logo_url is not None:
        body["logoUrl"] = logo_url
    return client.post(f"{BASE}/models", headers=OWNER, json=body)


def stored_model(name: str) -> AiModel:
    async def run() -> AiModel:
        async with SessionLocal() as db:
            row = await db.scalar(select(AiModel).where(AiModel.name == name))
            assert row is not None
            return row

    return asyncio.run(run())


def audit_logs() -> list[AdminAuditLog]:
    async def run() -> list[AdminAuditLog]:
        async with SessionLocal() as db:
            return list(
                (
                    await db.scalars(
                        select(AdminAuditLog)
                        .where(AdminAuditLog.action.in_(("ai_model.create", "ai_model.patch")))
                        .order_by(AdminAuditLog.id)
                    )
                ).all()
            )

    return asyncio.run(run())


@pytest.mark.parametrize("format_name", sorted(LOGO_FORMATS))
def test_create_model_accepts_real_logo_images(
    client: TestClient, master_key: str, format_name: str
) -> None:
    provider = create_provider(client, f"logo-{format_name.lower()}")
    name = f"logo-model-{format_name.lower()}"
    logo = image_data_url(format_name)

    response = create_model(client, provider["id"], name, logo)

    assert response.status_code == 201, response.text
    assert response.json()["model"]["logoUrl"] == logo
    assert stored_model(name).logo_url == logo


def test_jpg_alias_is_canonicalized(client: TestClient, master_key: str) -> None:
    provider = create_provider(client, "logo-jpg-alias")
    logo = image_data_url("JPEG", media_type="image/jpg")

    response = create_model(client, provider["id"], "logo-model-jpg-alias", logo)

    assert response.status_code == 201, response.text
    assert response.json()["model"]["logoUrl"] == logo.replace("image/jpg", "image/jpeg")


def test_model_logo_patch_replace_and_remove(client: TestClient, master_key: str) -> None:
    provider = create_provider(client)
    name = "logo-model-patch"
    png = image_data_url("PNG")
    webp = image_data_url("WEBP", color=(10, 160, 90))
    jpeg = image_data_url("JPEG", color=(120, 20, 60))
    created = create_model(client, provider["id"], name, png)
    model_id = created.json()["model"]["id"]

    patched = client.patch(
        f"{BASE}/models/{model_id}", headers=OWNER, json={"logoUrl": webp}
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["model"]["logoUrl"] == webp
    assert stored_model(name).logo_url == webp

    emptied = client.patch(
        f"{BASE}/models/{model_id}", headers=OWNER, json={"logoUrl": ""}
    )
    assert emptied.status_code == 200, emptied.text
    assert emptied.json()["model"]["logoUrl"] is None
    assert stored_model(name).logo_url is None

    replaced = client.patch(
        f"{BASE}/models/{model_id}", headers=OWNER, json={"logoUrl": jpeg}
    )
    assert replaced.status_code == 200, replaced.text
    nulled = client.patch(
        f"{BASE}/models/{model_id}", headers=OWNER, json={"logoUrl": None}
    )
    assert nulled.status_code == 200, nulled.text
    assert nulled.json()["model"]["logoUrl"] is None
    assert stored_model(name).logo_url is None


def test_public_model_info_includes_logo(client: TestClient, master_key: str) -> None:
    provider = create_provider(client)
    name = "logo-model-public"
    logo = image_data_url("WEBP")
    assert create_model(client, provider["id"], name, logo).status_code == 201

    body = client.get("/api/v1/ai/models", headers=auth_headers()).json()
    assert body["modelInfo"][name]["logoUrl"] == logo

    admin_body = client.get(f"{BASE}/models", headers=OWNER).json()
    row = next(item for item in admin_body["items"] if item["name"] == name)
    assert row["logoUrl"] == logo


def test_model_logo_rejects_unsafe_or_invalid_images(client: TestClient, master_key: str) -> None:
    provider = create_provider(client)
    fake_png = base64.b64encode(b"not really an image").decode("ascii")
    cases = [
        "https://cdn.example.com/logo.png",
        "data:image/svg+xml;base64,PHN2Zy8+",
        "data:image/png;base64," + fake_png,
        "data:image/png;base64,!!!!",
        image_data_url("PNG", media_type="image/jpeg"),
        oversized_png_data_url(),
    ]
    gif_buffer = io.BytesIO()
    Image.new("RGB", (32, 32), (255, 0, 0)).save(gif_buffer, format="GIF")
    cases.append(
        "data:image/gif;base64," + base64.b64encode(gif_buffer.getvalue()).decode("ascii")
    )

    for index, logo in enumerate(cases):
        response = create_model(client, provider["id"], f"bad-logo-{index}", logo)
        assert response.status_code == 422, f"{index}: {response.text}"


def test_invalid_logo_patch_keeps_existing_logo(client: TestClient, master_key: str) -> None:
    provider = create_provider(client)
    name = "logo-model-patch-invalid"
    logo = image_data_url("PNG")
    created = create_model(client, provider["id"], name, logo)
    model_id = created.json()["model"]["id"]

    response = client.patch(
        f"{BASE}/models/{model_id}",
        headers=OWNER,
        json={"logoUrl": "https://cdn.example.com/logo.png"},
    )

    assert response.status_code == 422, response.text
    assert stored_model(name).logo_url == logo


def test_logo_audit_redacts_image_payload(client: TestClient, master_key: str) -> None:
    provider = create_provider(client)
    name = "logo-model-audit"
    png = image_data_url("PNG")
    jpeg = image_data_url("JPEG")
    created = create_model(client, provider["id"], name, png)
    model_id = created.json()["model"]["id"]
    assert (
        client.patch(f"{BASE}/models/{model_id}", headers=OWNER, json={"logoUrl": jpeg}).status_code
        == 200
    )

    logs = audit_logs()
    assert {log.action for log in logs} == {"ai_model.create", "ai_model.patch"}
    payloads = [png.split(",", 1)[1], jpeg.split(",", 1)[1]]
    for log in logs:
        dumped = json.dumps({"before": log.before, "after": log.after})
        for payload in payloads:
            assert payload not in dumped
        assert png not in dumped
        assert jpeg not in dumped
        for side in (log.before, log.after):
            if side is not None and side.get("logoUrl") is not None:
                assert "bytes>" in side["logoUrl"]


def test_logo_migration_upgrade_and_downgrade(tmp_path) -> None:
    tree = ast.parse(MIGRATION.read_text())
    assignments = {
        node.target.id: ast.literal_eval(node.value)
        for node in tree.body
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)
    }
    assert assignments["revision"] == "a4d8e2c7f901"
    assert assignments["down_revision"] == "c9d1e5a7b3f2"

    engine = create_engine(f"sqlite:///{tmp_path / 'logo-migration.db'}")
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE ai_models (
                    id INTEGER PRIMARY KEY,
                    name VARCHAR(128) NOT NULL UNIQUE,
                    display_name VARCHAR(128),
                    rate FLOAT NOT NULL DEFAULT 1,
                    enabled BOOLEAN NOT NULL DEFAULT 1
                )
                """
            )
        )
        conn.execute(
            text(
                "INSERT INTO ai_models (name, display_name, rate) "
                "VALUES ('legacy', '旧模型', 2.5)"
            )
        )

        spec = importlib.util.spec_from_file_location("ai_model_logo_url", MIGRATION)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        context = MigrationContext.configure(conn)
        with Operations.context(context):
            module.upgrade()

        columns = {column["name"]: column for column in inspect(conn).get_columns("ai_models")}
        assert "logo_url" in columns
        assert columns["logo_url"]["nullable"] is True
        assert type(columns["logo_url"]["type"]).__name__.upper() == "TEXT"
        conn.execute(
            text("UPDATE ai_models SET logo_url = 'data:image/png;base64,AAAA' WHERE name = 'legacy'")
        )
        assert conn.execute(text("SELECT logo_url FROM ai_models")).scalar_one() == (
            "data:image/png;base64,AAAA"
        )

        with Operations.context(context):
            module.downgrade()
        columns = {column["name"] for column in inspect(conn).get_columns("ai_models")}
        assert "logo_url" not in columns
        assert conn.execute(text("SELECT name, rate FROM ai_models")).one() == ("legacy", 2.5)
    engine.dispose()
