import asyncio
import json
import shutil
import time
from pathlib import Path

import pytest
from sqlalchemy import select

from app.ai import providers, quota
from app.ai.config import ai_settings
from app.ai.providers import UpstreamError
from app.core.config import settings
from app.db.engine import SessionLocal
from app.models import ContentItem, Job, KnowledgePoint
from app.models.ai import AiUsageLog
from app.models.asset import Asset
import app.workers as workers
from tests.conftest import auth_headers

UPLOADS_ROOT = Path("/tmp/opencode/hs_worker_uploads")

DIAG_JSON = {
    "stem": "已知二次函数 f(x)=x²-2ax+3，求其顶点坐标。",
    "source": "课本例题",
    "knowledge": "二次函数的图像与性质",
    "levels": {
        "approach": "先想想抛物线的开口方向，再看顶点位置由什么决定。",
        "hint": "把 f(x) 配方成 (x-a)² + 常数 的形式。",
        "solution": "f(x)=(x-a)²+3-a²，顶点为 (a, 3-a²)。",
    },
    "finalQuestion": "若顶点在 x 轴下方，a 的取值范围是什么？",
    "misconceptions": [
        {"errorType": "配方符号错误", "description": "配方时漏掉平方项前面的负号。"}
    ],
}


def good_body(fenced: bool = False) -> dict:
    content = json.dumps(DIAG_JSON, ensure_ascii=False)
    if fenced:
        content = f"识别结果：\n```json\n{content}\n```\n以上。"
    return {
        "choices": [{"message": {"content": content}}],
        "usage": {"prompt_tokens": 800, "completion_tokens": 700, "total_tokens": 1500},
    }


@pytest.fixture(autouse=True)
def storage_dir(monkeypatch: pytest.MonkeyPatch) -> Path:
    if UPLOADS_ROOT.exists():
        shutil.rmtree(UPLOADS_ROOT)
    monkeypatch.setattr(settings, "storage_dir", str(UPLOADS_ROOT))
    return UPLOADS_ROOT


@pytest.fixture()
def ai_ready(monkeypatch: pytest.MonkeyPatch):
    ai = ai_settings()
    monkeypatch.setattr(ai, "upstream_api_key", "sk-test")
    return ai


def wait_job(client, job_id: int, timeout: float = 8.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        body = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers()).json()
        assert body["status"] in ("pending", "running", "done", "failed"), body
        if body["status"] in ("done", "failed"):
            return body
        assert time.monotonic() < deadline, body
        time.sleep(0.05)


def run_diagnose(client, payload: dict) -> dict:
    response = client.post("/api/v1/math/diagnose", headers=auth_headers(), json=payload)
    assert response.status_code == 202, response.text
    return wait_job(client, response.json()["jobId"])


def fetch_logs_and_rows():
    async def run():
        async with SessionLocal() as db:
            logs = list((await db.scalars(select(AiUsageLog))).all())
            kps = list((await db.scalars(select(KnowledgePoint))).all())
            items = list((await db.scalars(select(ContentItem))).all())
        return logs, kps, items

    return asyncio.run(run())


def upload(client, content: bytes = b"img-bytes") -> dict:
    return client.post(
        "/api/v1/assets",
        headers=auth_headers(),
        files={"file": ("page.png", content, "image/png")},
    ).json()


def test_text_diagnose_end_to_end(client, ai_ready, monkeypatch):
    async def fake_completion(payload, invocation=None):
        assert payload["messages"][1]["content"].startswith("已知")
        return good_body()

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    job = run_diagnose(client, {"text": "已知二次函数 f(x)=x²-2ax+3，求顶点。"})
    assert job["status"] == "done", job
    result = job["result"]
    assert result["problem"]["knowledge"] == "二次函数的图像与性质"
    assert result["problem"]["levels"]["hint"].startswith("把 f(x)")
    assert result["contentItemId"] > 0
    assert result["misconceptionCandidates"][0]["errorType"] == "配方符号错误"
    assert result["units"] == 2

    logs, kps, items = fetch_logs_and_rows()
    assert len(logs) == 1
    assert logs[0].endpoint == "math.diagnose"
    assert logs[0].status == "success"
    assert logs[0].total_tokens == 1500
    assert len(kps) == 1
    assert kps[0].subject == "math"
    assert kps[0].name == "二次函数的图像与性质"
    assert len(items) == 1
    assert items[0].knowledge_point_ids == [kps[0].id]
    assert items[0].source_type == "ai_generated"
    assert items[0].created_by is not None

    variants = client.get("/api/v1/math/variants", headers=auth_headers())
    assert variants.status_code == 200
    assert variants.json()[0]["id"] == str(result["contentItemId"])


def test_fenced_json_still_parsed(client, ai_ready, monkeypatch):
    async def fake_completion(payload, invocation=None):
        return good_body(fenced=True)

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    job = run_diagnose(client, {"text": "题目文本"})
    assert job["status"] == "done", job
    assert job["result"]["problem"]["finalQuestion"].endswith("？")


def test_image_asset_with_stored_ocr(client, ai_ready, monkeypatch):
    created = upload(client)

    async def set_ocr():
        async with SessionLocal() as db:
            asset = await db.scalar(select(Asset).where(Asset.id == created["id"]))
            asset.ocr_status = "done"
            asset.ocr_text = "题面文本 ABC"
            await db.commit()

    asyncio.run(set_ocr())
    captured = {}

    async def fake_completion(payload, invocation=None):
        captured["text"] = payload["messages"][1]["content"]
        return good_body()

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    job = run_diagnose(client, {"imageAssetId": created["id"]})
    assert job["status"] == "done", job
    assert captured["text"] == "题面文本 ABC"


def test_image_asset_runs_ocr_when_missing(client, ai_ready, monkeypatch):
    from app.workers import math as math_worker

    created = upload(client)

    async def fake_recognize(db, principal, content, mime, request_id):
        assert content == b"img-bytes"
        return {"text": "OCR 出的题面", "engine": "vision-x", "units": 2}

    async def fake_completion(payload, invocation=None):
        return good_body()

    monkeypatch.setattr(math_worker.ocr_service, "recognize", fake_recognize)
    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    job = run_diagnose(client, {"imageAssetId": created["id"]})
    assert job["status"] == "done", job

    stored = client.get(f"/api/v1/assets/{created['id']}/ocr", headers=auth_headers())
    assert stored.status_code == 200
    assert stored.json()["status"] == "done"
    assert stored.json()["text"] == "OCR 出的题面"


def test_knowledge_point_reused_across_diagnoses(client, ai_ready, monkeypatch):
    async def fake_completion(payload, invocation=None):
        return good_body()

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    first = run_diagnose(client, {"text": "题目一"})
    second = run_diagnose(client, {"text": "题目二"})
    assert first["status"] == "done" and second["status"] == "done"
    assert first["result"]["knowledgePointId"] == second["result"]["knowledgePointId"]

    _, kps, items = fetch_logs_and_rows()
    assert len(kps) == 1
    assert len(items) == 2


def test_bad_json_marks_failed_and_bills_tokens(client, ai_ready, monkeypatch):
    async def fake_completion(payload, invocation=None):
        return {
            "choices": [{"message": {"content": "抱歉，我无法输出 JSON。"}}],
            "usage": {"prompt_tokens": 800, "completion_tokens": 700, "total_tokens": 1500},
        }

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    job = run_diagnose(client, {"text": "题目"})
    assert job["status"] == "failed"
    assert job["result"]["error"]["code"] == "AI_BAD_JSON"

    logs, _, items = fetch_logs_and_rows()
    assert len(logs) == 1
    assert logs[0].status == "error"
    assert logs[0].error_code == "AI_BAD_JSON"
    assert logs[0].units == 2
    assert items == []


def fetch_job_attempts() -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return (await db.scalar(select(Job.attempts))) or 0

    return asyncio.run(run())


def test_upstream_error_marks_failed_zero_charge(client, ai_ready, monkeypatch):
    async def failing(payload, invocation=None):
        raise UpstreamError("AI_UPSTREAM_UNAVAILABLE", 502)

    monkeypatch.setattr(providers, "chat_completion", failing)
    monkeypatch.setattr(workers, "BACKOFF_BASE_S", 0.0)
    job = run_diagnose(client, {"text": "题目"})
    assert job["status"] == "failed", job
    assert job["result"]["error"]["code"] == "AI_UPSTREAM_UNAVAILABLE"
    assert fetch_job_attempts() == settings.job_max_attempts

    snapshot = client.get("/api/v1/ai/quota", headers=auth_headers()).json()
    assert snapshot["fuel"]["used"] == 0

    logs, _, items = fetch_logs_and_rows()
    assert len(logs) == settings.job_max_attempts
    assert all(log.status == "error" for log in logs)
    assert all(log.units == 0 for log in logs)
    assert items == []


def test_router_requires_text_or_asset(client, ai_ready):
    response = client.post("/api/v1/math/diagnose", headers=auth_headers(), json={})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "diagnose_requires_text_or_image"
    assert response.json()["error"]["code"] != "asset_not_found"


def test_router_rejects_missing_asset(client, ai_ready):
    response = client.post(
        "/api/v1/math/diagnose", headers=auth_headers(), json={"imageAssetId": 999}
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "asset_not_found"


def test_router_rejects_when_quota_exceeded(client, ai_ready, monkeypatch):
    async def fake_peek(db, user_id, role, amount=1):
        return False, 0, 0

    monkeypatch.setattr(quota, "peek", fake_peek)
    response = client.post(
        "/api/v1/math/diagnose", headers=auth_headers(), json={"text": "题目"}
    )
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "AI_QUOTA_EXCEEDED"


def test_extract_json_tolerates_fences_and_prose():
    from app.workers.math import _extract_json

    raw = "结果如下：\n```json\n" + json.dumps(DIAG_JSON, ensure_ascii=False) + "\n```\n以上。"
    assert _extract_json(raw)["knowledge"] == "二次函数的图像与性质"
    assert _extract_json(json.dumps(DIAG_JSON, ensure_ascii=False))["stem"].startswith("已知")
    with pytest.raises(Exception):
        _extract_json("完全没有花括号")
