import asyncio
import json

import pytest
from sqlalchemy import select

from app.ai import providers
from app.ai.config import ai_settings
from app.db.engine import SessionLocal
from app.models import Job, WritingWork
from app.workers.english import _framework_fields
from tests.conftest import auth_headers

EN_FRAMEWORK_JSON = {
    "verdict": "需调整",
    "slots": [
        {"key": "characters", "verdict": "可行", "comment": "人物动机清楚。"},
        {"key": "paragraphPlans", "verdict": "需调整", "comment": "第二段缺少转折。"},
    ],
    "overall": "Add a concrete turning point before the resolution.",
}

EN_ESSAY_JSON = {
    "title": "The Gift",
    "prompt": "Write a continuation of the story.",
    "paragraphs": [
        {
            "text": "I opened the box and found a worn notebook.",
            "comments": [
                {
                    "anchor": "a worn notebook",
                    "note": "Good concrete detail.",
                    "kind": "highlight",
                }
            ],
        }
    ],
    "dimensions": [
        {"name": "Content", "score": 7, "max": 10, "comment": "Relevant and complete."},
        {"name": "Organization", "score": 6, "max": 10, "comment": "Clear but simple."},
        {"name": "Language", "score": 6, "max": 10, "comment": "Some repetition."},
        {"name": "Cohesion", "score": 5, "max": 10, "comment": "Linkers are limited."},
    ],
    "totalScore": 24,
    "totalMax": 40,
    "grade": "B",
    "overall": "A readable continuation. Work on varied sentence patterns and linking words.",
}


def chat_body(data: dict, fenced: bool = False, total_tokens: int = 1500) -> dict:
    content = json.dumps(data, ensure_ascii=False)
    if fenced:
        content = f"以下是结果：\n```json\n{content}\n```\n请查收。"
    return {
        "choices": [{"message": {"content": content}}],
        "usage": {
            "prompt_tokens": total_tokens - 700,
            "completion_tokens": 700,
            "total_tokens": total_tokens,
        },
    }


@pytest.fixture()
def ai_ready(monkeypatch: pytest.MonkeyPatch):
    ai = ai_settings()
    monkeypatch.setattr(ai, "upstream_api_key", "sk-test")
    return ai


def wait_job(client, job_id: int, timeout: float = 8.0) -> dict:
    import time

    deadline = time.monotonic() + timeout
    while True:
        body = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers()).json()
        assert body["status"] in ("pending", "running", "done", "failed"), body
        if body["status"] in ("done", "failed"):
            return body
        assert time.monotonic() < deadline, body
        time.sleep(0.05)


def fetch_job_params(job_id: int) -> dict:
    async def run() -> dict:
        async with SessionLocal() as db:
            job = await db.get(Job, job_id)
            assert job is not None
            return dict(job.params or {})

    return asyncio.run(run())


def fetch_work_types() -> list[str]:
    async def run() -> list[str]:
        async with SessionLocal() as db:
            return [work.work_type for work in (await db.scalars(select(WritingWork))).all()]

    return asyncio.run(run())


def test_writing_submit_endpoint_enqueues_stage_and_runs(client, ai_ready, monkeypatch):
    async def fake_completion(payload, invocation=None):
        assert "英语写作阅卷教师" in payload["messages"][0]["content"]
        return chat_body(EN_ESSAY_JSON)

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    response = client.post(
        "/api/v1/english/writing/submit",
        headers=auth_headers(),
        json={"taskType": "application", "title": "A Letter", "text": "Dear Sir, ..."},
    )
    assert response.status_code == 202
    job_id = response.json()["jobId"]

    params = fetch_job_params(job_id)
    assert params["stage"] == "submit"
    assert params["taskType"] == "application"
    assert params["text"] == "Dear Sir, ..."

    job = wait_job(client, job_id)
    assert job["status"] == "done", job
    result = job["result"]
    assert result["promptVersion"] == "english-writing-v2"
    assert result["workId"] > 0 and result["versionId"] > 0

    assert fetch_work_types() == ["application"]


def test_framework_review_endpoint_enqueues_stage_and_reaches_prompt(client, ai_ready, monkeypatch):
    seen = {}

    async def fake_completion(payload, invocation=None):
        seen["user_text"] = payload["messages"][1]["content"]
        return chat_body(EN_FRAMEWORK_JSON, fenced=True)

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    framework = {
        "taskId": "7",
        "characters": ["Li Hua"],
        "conflict": "时间冲突",
        "paragraphPlans": ["说明目的", "提出请求"],
        "audience": "foreign friend",
        "purpose": "invite",
        "keyPoints": ["time", "place"],
    }
    response = client.post(
        "/api/v1/english/writing/framework-review",
        headers=auth_headers(),
        json={"taskType": "application", "framework": framework},
    )
    assert response.status_code == 202
    job_id = response.json()["jobId"]

    params = fetch_job_params(job_id)
    assert params["stage"] == "framework"
    assert params["taskType"] == "application"
    assert params["framework"] == framework

    job = wait_job(client, job_id)
    assert job["status"] == "done", job
    assert job["result"]["verdict"] == "需调整"
    assert len(job["result"]["slots"]) == 2

    data = json.loads(seen["user_text"])
    assert data["type"] == "application"
    assert data["characters"] == ["Li Hua"]
    assert data["conflict"] == "时间冲突"
    assert data["paragraphPlans"] == ["说明目的", "提出请求"]
    assert data["audience"] == "foreign friend"
    assert data["purpose"] == "invite"
    assert data["keyPoints"] == ["time", "place"]


def test_framework_fields_reads_nested_dict_with_top_level_compat():
    nested = _framework_fields(
        {
            "taskType": "application",
            "framework": {"taskId": "7", "characters": ["Li Hua"], "paragraphPlans": ["p1", "p2"]},
        }
    )
    assert nested["taskId"] == "7"
    assert nested["type"] == "application"
    assert nested["characters"] == ["Li Hua"]
    assert nested["paragraphPlans"] == ["p1", "p2"]
    assert nested["conflict"] is None
    assert nested["audience"] is None
    assert nested["purpose"] is None
    assert nested["keyPoints"] == []

    flat = _framework_fields(
        {
            "type": "continuation",
            "characters": ["Lily 与母亲"],
            "conflict": "项链失窃",
        }
    )
    assert flat["type"] == "continuation"
    assert flat["characters"] == ["Lily 与母亲"]
    assert flat["conflict"] == "项链失窃"

    empty = _framework_fields({"taskType": "continuation"})
    assert empty["type"] == "continuation"
    assert empty["characters"] == []
    assert empty["conflict"] is None
