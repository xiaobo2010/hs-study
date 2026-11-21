import asyncio

import pytest
from sqlalchemy import func, select

from app.db.engine import SessionLocal
from app.models.jobs import Job
from tests.conftest import auth_headers


def test_envelope_unknown_route(client):
    response = client.get("/api/v1/definitely-not-a-route", headers=auth_headers())
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert body["error"]["request_id"]


def test_envelope_validation_error(client):
    response = client.post(
        "/api/v1/math/diagnose",
        headers={**auth_headers(), "Content-Type": "application/json"},
        json={"text": 12345},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_envelope_http_detail_becomes_code(client):
    response = client.post(
        "/api/v1/math/diagnose", headers=auth_headers(), json={"imageAssetId": 999}
    )
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "asset_not_found"
    assert "detail" not in body["error"]


def test_diagnose_idempotency_replays_job(client):
    headers = {**auth_headers(), "Idempotency-Key": "seed-diag-1"}
    first = client.post("/api/v1/math/diagnose", headers=headers, json={"text": "题目"})
    second = client.post("/api/v1/math/diagnose", headers=headers, json={"text": "题目"})
    assert first.status_code == second.status_code == 202
    assert first.json()["jobId"] == second.json()["jobId"]

    async def count_jobs():
        async with SessionLocal() as db:
            return await db.scalar(select(func.count()).select_from(Job))

    assert asyncio.run(count_jobs()) == 1


def test_diagnose_idempotency_conflict_on_different_payload(client):
    headers = {**auth_headers(), "Idempotency-Key": "seed-diag-2"}
    first = client.post("/api/v1/math/diagnose", headers=headers, json={"text": "题目甲"})
    assert first.status_code == 202
    conflict = client.post("/api/v1/math/diagnose", headers=headers, json={"text": "题目乙"})
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "idempotency_key_conflict"


def test_ocr_idempotency_hits_cache(client, monkeypatch):
    from app.routers import assets as assets_router

    created = client.post(
        "/api/v1/assets",
        headers=auth_headers(),
        files={"file": ("page.png", b"img-idem", "image/png")},
    ).json()
    calls = []

    async def fake_recognize(db, principal, content, mime, request_id):
        calls.append(request_id)
        return {"text": "识别文本", "engine": "vision-x", "units": 2}

    monkeypatch.setattr(assets_router.ocr_service, "recognize", fake_recognize)
    headers = {**auth_headers(), "Idempotency-Key": "seed-ocr-1"}
    first = client.post(f"/api/v1/assets/{created['id']}/ocr", headers=headers)
    second = client.post(f"/api/v1/assets/{created['id']}/ocr", headers=headers)
    assert first.status_code == second.status_code == 200
    assert first.json()["text"] == second.json()["text"] == "识别文本"
    assert first.json()["requestId"] == second.json()["requestId"]
    assert len(calls) == 1


def test_chat_idempotency_replay_and_conflict(client, monkeypatch):
    from fastapi.responses import JSONResponse

    from app.routers import ai as ai_router

    async def fake_handle_chat(db, principal, payload, request_id):
        return JSONResponse(status_code=200, content={"id": request_id, "object": "chat.completion"})

    monkeypatch.setattr(ai_router, "handle_chat", fake_handle_chat)
    base = {"model": "test-model", "messages": [{"role": "user", "content": "hi"}]}
    headers = {**auth_headers(), "Idempotency-Key": "seed-chat-1"}

    first = client.post("/api/v1/ai/chat/completions", headers=headers, json=base)
    assert first.status_code == 200
    replay = client.post("/api/v1/ai/chat/completions", headers=headers, json=base)
    assert replay.status_code == 200
    assert replay.json()["id"] == first.json()["id"]

    conflict = client.post(
        "/api/v1/ai/chat/completions",
        headers=headers,
        json={**base, "messages": [{"role": "user", "content": "changed"}]},
    )
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "idempotency_key_conflict"

    other_user = client.post(
        "/api/v1/ai/chat/completions",
        headers={**auth_headers(uid="uid-other"), "Idempotency-Key": "seed-chat-1"},
        json=base,
    )
    assert other_user.status_code == 200
    assert other_user.json()["id"] != first.json()["id"]
