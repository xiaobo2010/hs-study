import asyncio
import json

from cryptography.fernet import Fernet
from sqlalchemy import select

from app.ai.config import ai_settings
from app.db.engine import SessionLocal
from app.models import AdminAuditLog
from tests.conftest import auth_headers


def test_provider_changes_are_audited_without_secrets(client, monkeypatch):
    monkeypatch.setattr(ai_settings(), "master_key", Fernet.generate_key().decode())
    headers = auth_headers(uid="provider-auditor", username="provider-auditor", groups="admins")
    base = "/api/v1/admin/ai/providers"
    secret = "synthetic-provider-credential-original"
    replacement = "synthetic-provider-credential-replacement"
    response = client.post(base, headers=headers, json={
        "name": "audited-provider", "baseUrl": "https://provider.example/v1", "apiKey": secret,
    })
    assert response.status_code == 201
    provider_id = response.json()["provider"]["id"]
    assert client.patch(f"{base}/{provider_id}", headers=headers, json={"name": "audited-new", "enabled": False}).status_code == 200
    assert client.post(f"{base}/{provider_id}/key", headers=headers, json={"apiKey": replacement}).status_code == 200
    assert client.delete(f"{base}/{provider_id}", headers=headers).status_code == 204

    async def audits():
        async with SessionLocal() as db:
            return list((await db.scalars(select(AdminAuditLog).where(
                AdminAuditLog.target_type == "ai_provider",
                AdminAuditLog.target_id == str(provider_id),
            ).order_by(AdminAuditLog.id))).all())

    rows = asyncio.run(audits())
    assert [row.action for row in rows] == [
        "ai_provider.create", "ai_provider.patch", "ai_provider.rotate_key", "ai_provider.delete",
    ]
    payload = json.dumps([{ "before": row.before, "after": row.after } for row in rows])
    assert secret not in payload
    assert replacement not in payload
    assert "key_encrypted" not in payload
    assert all(row.actor_user_id and row.request_id for row in rows)
