import asyncio
import base64
import json

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.ai import providers, quota
from app.ai.config import ai_settings
from app.ai.provider_crypto import encrypt_key
from app.db.engine import SessionLocal
from app.models import Job
from app.models.ai import AiModel, AiProvider, AiUsageLog
from app.models.asset import Asset
from app.models.asset_blob import AssetBlob
from app.services import math_solution
from app.workers import WorkerError
from app.workers.math import solution_grade
from tests.conftest import auth_headers
from tests.test_math_diagnose import wait_job

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aCj8AAAAASUVORK5CYII="
)
GRADED = {
    "status": "graded",
    "score": 8,
    "maxScore": 10,
    "transcription": "x² = 4，x = 2",
    "steps": [{"title": "解方程", "feedback": "漏掉负根 -2", "status": "partial"}],
    "feedback": "开平方时应保留正负两根。",
}


@pytest.fixture(autouse=True)
def upstream(monkeypatch):
    ai = ai_settings()
    monkeypatch.setattr(ai, "upstream_api_key", "test-key")
    monkeypatch.setattr(ai, "default_model", "vision-test")
    monkeypatch.setattr(ai, "ocr_vision_model", "vision-test")
    monkeypatch.setattr(ai, "models", "vision-test")
    state = {"requests": [], "result": GRADED.copy(), "status": 200}

    async def seed_vision_model():
        async with SessionLocal() as db:
            db.add(
                AiModel(
                    name="vision-test",
                    rate=1,
                    enabled=True,
                    capabilities=["vision"],
                )
            )
            await db.commit()

    asyncio.run(seed_vision_model())

    def respond(request):
        assert request.url.path == "/v1/chat/completions"
        state["requests"].append(json.loads(request.content))
        content = state.get("raw", json.dumps(state["result"], ensure_ascii=False))
        body = {
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 800, "completion_tokens": 700, "total_tokens": 1500},
        }
        if state.get("no_usage"):
            body.pop("usage")
        return httpx.Response(state["status"], json=body)

    def fake_client(candidate):
        return httpx.AsyncClient(
            base_url="https://fake.invalid/v1", transport=httpx.MockTransport(respond)
        )

    monkeypatch.setattr(providers, "_client", fake_client)
    return state


def upload(client):
    response = client.post(
        "/api/v1/assets", headers=auth_headers(),
        files={"file": ("solution.png", PNG, "image/png")},
    )
    assert response.status_code in (200, 201), response.text
    return str(response.json()["id"])


def submit(client, asset_id, **kwargs):
    return client.post(
        "/api/v1/math/solutions/grade", headers=auth_headers(),
        json={"answerAssetId": asset_id, **kwargs},
    )


def grade(client, **kwargs):
    response = submit(client, upload(client), **kwargs)
    assert response.status_code == 202, response.text
    return wait_job(client, response.json()["jobId"])


def logs():
    async def read_logs():
        async with SessionLocal() as db:
            return list((await db.scalars(select(AiUsageLog))).all())
    return asyncio.run(read_logs())


def test_real_image_chat_completion_and_usage(client, upstream):
    asset_id = upload(client)

    async def set_ocr():
        async with SessionLocal() as db:
            asset = await db.get(Asset, int(asset_id))
            asset.ocr_status = "done"
            asset.ocr_text = "这是不可替代图片的 OCR"
            await db.commit()
    asyncio.run(set_ocr())
    response = submit(client, asset_id, problemText="解方程 x² = 4")
    assert response.status_code == 202, response.text
    job = wait_job(client, response.json()["jobId"])
    assert job["status"] == "done", job
    assert job["kind"] == "math.solution_grade"
    result = job["result"]
    assert {key: result[key] for key in GRADED} == GRADED
    assert result["model"] == "vision-test"
    assert result["requestId"]
    payload = upstream["requests"][0]
    assert payload["model"] == "vision-test"
    parts = payload["messages"][1]["content"]
    assert parts[0]["type"] == "text"
    assert "解方程 x² = 4" in parts[0]["text"]
    assert parts[1]["type"] == "image_url"
    prefix, data = parts[1]["image_url"]["url"].split(",", 1)
    assert prefix == "data:image/png;base64"
    assert base64.b64decode(data) == PNG
    row, = logs()
    assert row.endpoint == "math.solution_grade"
    assert row.status == "success"
    assert row.total_tokens == 1500
    assert row.units == 2
    assert row.request_id == result["requestId"]
    snapshot = client.get("/api/v1/ai/quota", headers=auth_headers()).json()
    assert snapshot["fuel"]["used"] == 2


@pytest.mark.parametrize("status", ["needs_clearer_image", "insufficient_context"])
def test_unjudgeable_always_null_score(client, upstream, status):
    upstream["result"] = {
        **GRADED, "status": status, "score": 7, "transcription": "", "steps": [],
        "feedback": "请补充清晰完整的题目和解答图片。",
    }
    job = grade(client)
    assert job["status"] == "done", job
    assert job["result"]["status"] == status
    assert job["result"]["score"] is None


def test_cross_user_asset_and_job_rejected(client, upstream):
    asset_id = upload(client)
    other = auth_headers(uid="other-user", username="other-user")
    response = client.post(
        "/api/v1/math/solutions/grade", headers=other, json={"answerAssetId": asset_id}
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "asset_not_found"
    assert upstream["requests"] == []
    accepted = submit(client, asset_id)
    assert accepted.status_code == 202
    job_id = accepted.json()["jobId"]
    assert client.get(f"/api/v1/jobs/{job_id}", headers=other).status_code == 404
    wait_job(client, job_id)


def test_worker_rechecks_asset_owner(client, upstream):
    asset_id = upload(client)

    async def scenario():
        async with SessionLocal() as db:
            asset = await db.get(Asset, int(asset_id))
            job = Job(user_id=asset.user_id, kind="math.solution_grade", params={
                "answerAssetId": asset_id,
            })
            asset.user_id += 1000
            await db.flush()
            with pytest.raises(WorkerError) as exc:
                await solution_grade(db, job)
            assert exc.value.code == "asset_not_found"
            await db.rollback()
    asyncio.run(scenario())
    assert upstream["requests"] == []


@pytest.mark.parametrize("raw", [
    "not json", "[]", '{"status":"graded"}',
    json.dumps({**GRADED, "score": None}),
    json.dumps({**GRADED, "score": 11}),
    json.dumps({**GRADED, "score": "8"}),
    json.dumps({**GRADED, "score": True}),
    json.dumps({**GRADED, "score": float("nan")}),
    json.dumps({**GRADED, "steps": [{"title": "步骤", "feedback": "不确定", "status": "maybe"}]}),
])
def test_bad_json_fails_and_bills_usage(client, upstream, raw):
    upstream["raw"] = raw
    job = grade(client)
    assert job["status"] == "failed", job
    assert job["result"]["error"]["code"] == "AI_BAD_JSON"
    row, = logs()
    assert row.status == "error"
    assert row.error_code == "AI_BAD_JSON"
    assert row.units == 2


def test_no_provider_fails_clearly_without_charge(client, upstream, monkeypatch):
    monkeypatch.setattr(ai_settings(), "upstream_api_key", "")
    job = grade(client)
    assert job["status"] == "failed", job
    assert job["result"]["error"]["code"] == "AI_NO_PROVIDER"
    assert "vision" in job["result"]["error"]["message"]
    assert upstream["requests"] == []
    row, = logs()
    assert row.units == 0


def test_unavailable_vision_model_fails(client, upstream, monkeypatch):
    monkeypatch.setattr(ai_settings(), "ocr_vision_model", "not-enabled")
    job = grade(client)
    assert job["status"] == "failed", job
    assert job["result"]["error"]["code"] == "AI_NO_PROVIDER"
    assert upstream["requests"] == []


def test_database_provider_and_model_without_environment_key(client, upstream, monkeypatch):
    monkeypatch.setattr(ai_settings(), "upstream_api_key", "")
    monkeypatch.setattr(ai_settings(), "master_key", Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(ai_settings(), "ocr_vision_model", "registry-vision")

    async def configure():
        async with SessionLocal() as db:
            db.add(AiProvider(
                name="fake-vision", base_url="https://fake.invalid/v1",
                key_encrypted=encrypt_key("fake-registry-key"), key_hint="fake",
                enabled=True,
            ))
            db.add(AiModel(name="registry-vision", rate=1, enabled=True, capabilities=["vision"]))
            await db.commit()
    asyncio.run(configure())
    job = grade(client)
    assert job["status"] == "done", job
    assert job["result"]["model"] == "registry-vision"
    assert upstream["requests"][0]["model"] == "registry-vision"


def test_upstream_rejection_zero_charge(client, upstream):
    upstream["status"] = 400
    job = grade(client)
    assert job["status"] == "failed", job
    assert job["result"]["error"]["code"] == "AI_UPSTREAM_ERROR"
    row, = logs()
    assert row.units == 0


def test_idempotency_body_header_and_conflicts(client, upstream):
    asset_id = upload(client)
    first = submit(client, asset_id, idempotencyKey="same", problemText="题目")
    assert first.status_code == 202, first.text
    again = submit(client, asset_id, idempotencyKey="same", problemText="题目")
    assert again.status_code == 202
    assert again.json() == first.json()
    conflict = submit(client, asset_id, idempotencyKey="same", problemText="另一题")
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "idempotency_key_conflict"
    header = client.post(
        "/api/v1/math/solutions/grade", headers={**auth_headers(), "Idempotency-Key": "same"},
        json={"answerAssetId": asset_id, "problemText": "题目"},
    )
    assert header.json() == first.json()
    mismatch = client.post(
        "/api/v1/math/solutions/grade", headers={**auth_headers(), "Idempotency-Key": "different"},
        json={"answerAssetId": asset_id, "idempotencyKey": "same"},
    )
    assert mismatch.status_code == 422
    wait_job(client, first.json()["jobId"])
    assert len(upstream["requests"]) == 1


def test_quota_blocks_submission(client, upstream, monkeypatch):
    async def exhausted(*args, **kwargs):
        return False, 0, 0
    monkeypatch.setattr(quota, "peek", exhausted)
    response = submit(client, upload(client))
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "AI_QUOTA_EXCEEDED"
    assert upstream["requests"] == []


@pytest.mark.parametrize("payload", [
    {}, {"answerAssetId": 1}, {"answerAssetId": "-1"}, {"answerAssetId": "abc"},
    {"answerAssetId": "9999999999999999999"},
    {"answerAssetId": "1", "problemText": "x" * 6001},
    {"answerAssetId": "1", "idempotencyKey": ""},
])
def test_input_validation(client, upstream, payload):
    response = client.post("/api/v1/math/solutions/grade", headers=auth_headers(), json=payload)
    assert response.status_code == 422
    assert upstream["requests"] == []


def test_image_size_rejected_before_upstream(client, upstream, monkeypatch):
    asset_id = upload(client)
    monkeypatch.setattr(math_solution, "MAX_IMAGE_BYTES", 1)
    response = submit(client, asset_id)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "AI_IMAGE_TOO_LARGE"
    assert upstream["requests"] == []


def test_worker_checks_actual_blob_size(client, upstream):
    asset_id = upload(client)

    async def inflate_blob():
        async with SessionLocal() as db:
            blob = await db.get(AssetBlob, int(asset_id))
            blob.content = b"x" * (math_solution.MAX_IMAGE_BYTES + 1)
            await db.commit()
    asyncio.run(inflate_blob())
    response = submit(client, asset_id)
    assert response.status_code == 202, response.text
    job = wait_job(client, response.json()["jobId"])
    assert job["status"] == "failed", job
    assert job["result"]["error"]["code"] == "AI_IMAGE_TOO_LARGE"
    assert upstream["requests"] == []


def test_unknown_provider_usage_uses_text_estimate(client, upstream):
    upstream["no_usage"] = True
    job = grade(client)
    assert job["status"] == "done", job
    row, = logs()
    assert row.total_tokens is None
    assert row.units >= 1
    assert row.status == "success"


def test_billing_estimate_excludes_base64():
    payload = math_solution.grading_payload(b"x" * 100000, "image/png", "题目", "vision")
    assert math_solution.billing_prompt_chars(payload) < 5000
