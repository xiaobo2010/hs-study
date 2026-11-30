import asyncio
import json
import time
import uuid

import pytest
from sqlalchemy import select

from app.ai import providers, quota
from app.ai.config import ai_settings
from app.ai.providers import UpstreamError
from app.core.config import settings
from app.db.engine import SessionLocal
from app.models import (
    Attempt,
    ContentItem,
    Job,
    KnowledgePoint,
    Mastery,
    Misconception,
    ReviewTask,
    User,
)
from app.models.ai import AiUsageLog
import app.workers as workers
from tests.conftest import auth_headers

UID = "uid-student"

VARIANT_JSON = {
    "label": "变式一",
    "stem": "已知二次函数 g(x)=x²-4x+1，求其顶点坐标。",
    "hint": "先配方成 (x-2)² + 常数。",
    "answer": "(2, -3)",
    "explanation": "g(x)=(x-2)²-3，顶点为 (2,-3)。",
}


def variant_body() -> dict:
    return {
        "choices": [{"message": {"content": json.dumps(VARIANT_JSON, ensure_ascii=False)}}],
        "usage": {"prompt_tokens": 600, "completion_tokens": 400, "total_tokens": 1000},
    }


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


def run_variant(client, source_item_id: int, idempotency_key: str | None = None):
    headers = auth_headers()
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    return client.post(
        "/api/v1/math/variants", headers=headers, json={"sourceItemId": source_item_id}
    )


def seed_source_item(answer_text: str = "42") -> dict:
    async def run():
        async with SessionLocal() as db:
            user = await db.scalar(select(User).where(User.authentik_uid == UID))
            if user is None:
                user = User(authentik_uid=UID, username="student", role="student")
                db.add(user)
                await db.flush()
            kp = KnowledgePoint(
                subject="math", code=f"kp-{uuid.uuid4().hex[:10]}", name="二次函数的图像与性质"
            )
            db.add(kp)
            await db.flush()
            item = ContentItem(
                subject="math",
                kind="exercise",
                stem={"text": "已知 f(x)=x²-2x+3，求顶点。", "knowledge": kp.name},
                answer={"text": answer_text},
                explanation={"text": "配方得 f(x)=(x-1)²+2。"},
                knowledge_point_ids=[kp.id],
                source_type="bank",
            )
            db.add(item)
            await db.commit()
            return {"userId": user.id, "itemId": item.id, "kpId": kp.id}

    return asyncio.run(run())


def seed_mistake(source: dict, error_tags: list[str] | None = None) -> int:
    async def run():
        async with SessionLocal() as db:
            attempt = Attempt(
                user_id=source["userId"],
                content_item_id=source["itemId"],
                raw_answer={"answer": "0"},
                correct=False,
                hint_used=False,
                error_tags=error_tags if error_tags is not None else ["审题失误"],
            )
            db.add(attempt)
            await db.commit()
            return attempt.id

    return asyncio.run(run())


def fetch_state(item_id: int | None = None) -> dict:
    async def run():
        async with SessionLocal() as db:
            logs = list((await db.scalars(select(AiUsageLog))).all())
            items = list((await db.scalars(select(ContentItem).where(ContentItem.id == item_id))).all())
            all_items = list((await db.scalars(select(ContentItem))).all())
            misconceptions = list((await db.scalars(select(Misconception))).all())
            mastery = list((await db.scalars(select(Mastery))).all())
            tasks = list((await db.scalars(select(ReviewTask))).all())
            attempts = list((await db.scalars(select(Attempt))).all())
        return {
            "logs": logs,
            "items": items,
            "allItems": all_items,
            "misconceptions": misconceptions,
            "mastery": mastery,
            "tasks": tasks,
            "attempts": attempts,
        }

    return asyncio.run(run())


def test_variant_generate_end_to_end(client, ai_ready, monkeypatch):
    source = seed_source_item()

    async def fake_completion(payload, invocation=None):
        assert VARIANT_JSON["stem"] not in payload["messages"][1]["content"]
        assert "二次函数的图像与性质" in payload["messages"][1]["content"]
        return variant_body()

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    response = run_variant(client, source["itemId"])
    assert response.status_code == 202, response.text
    job = wait_job(client, response.json()["jobId"])
    assert job["status"] == "done", job
    result = job["result"]
    assert result["label"] == "变式一"
    assert result["stem"].startswith("已知二次函数 g(x)")
    assert result["hint"].startswith("先配方")
    assert result["answer"] == "(2, -3)"
    assert result["promptVersion"] == "math-variant-v2"
    assert result["units"] == 1
    variant_id = result["variantItemId"]

    state = fetch_state(variant_id)
    created = state["items"][0]
    assert created.subject == "math"
    assert created.kind == "exercise"
    assert created.source_type == "ai_generated"
    assert created.verification_status == "pending"
    assert created.stem["sourceItemId"] == source["itemId"]
    assert created.stem["knowledge"] == "二次函数的图像与性质"
    assert created.answer == {"text": "(2, -3)"}
    assert created.explanation == {"text": "g(x)=(x-2)²-3，顶点为 (2,-3)。"}
    assert created.knowledge_point_ids == [source["kpId"]]
    assert created.created_by == source["userId"]

    assert len(state["logs"]) == 1
    assert state["logs"][0].endpoint == "math.variant_generate"
    assert state["logs"][0].status == "success"


def test_variant_listing_filters_by_source(client, ai_ready, monkeypatch):
    first = seed_source_item()
    second = seed_source_item()

    async def fake_completion(payload, invocation=None):
        return variant_body()

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    job_a = wait_job(client, run_variant(client, first["itemId"]).json()["jobId"])
    job_b = wait_job(client, run_variant(client, second["itemId"]).json()["jobId"])
    assert job_a["status"] == "done" and job_b["status"] == "done"

    filtered = client.get(
        f"/api/v1/math/variants?sourceItemId={first['itemId']}", headers=auth_headers()
    )
    assert filtered.status_code == 200
    rows = filtered.json()
    assert [row["id"] for row in rows] == [str(job_a["result"]["variantItemId"])]
    assert rows[0]["sourceItemId"] == first["itemId"]
    assert rows[0]["verificationStatus"] == "pending"

    everything = client.get("/api/v1/math/variants", headers=auth_headers())
    assert everything.status_code == 200
    ids = {row["id"] for row in everything.json()}
    assert ids == {
        str(job_a["result"]["variantItemId"]),
        str(job_b["result"]["variantItemId"]),
    }


def test_variant_source_missing(client, ai_ready):
    response = run_variant(client, 999999)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "content_not_found"


def test_variant_quota_exceeded(client, ai_ready, monkeypatch):
    source = seed_source_item()

    async def fake_peek(db, user_id, role, amount=1):
        return False, 0, 0

    monkeypatch.setattr(quota, "peek", fake_peek)
    response = run_variant(client, source["itemId"])
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "AI_QUOTA_EXCEEDED"


def test_variant_idempotency_replay(client, ai_ready, monkeypatch):
    source = seed_source_item()

    async def fake_completion(payload, invocation=None):
        return variant_body()

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    first = run_variant(client, source["itemId"], idempotency_key="variant-once")
    second = run_variant(client, source["itemId"], idempotency_key="variant-once")
    assert first.status_code == 202 and second.status_code == 202
    assert first.json()["jobId"] == second.json()["jobId"]
    wait_job(client, first.json()["jobId"])

    state = fetch_state()
    assert len([job for job in state["logs"]]) >= 1
    items = [item for item in state["allItems"] if item.source_type == "ai_generated"]
    assert len(items) == 1


def test_mistake_attempt_correct(client, ai_ready):
    source = seed_source_item(answer_text="42")
    source_attempt_id = seed_mistake(source)

    response = client.post(
        f"/api/v1/math/mistakes/{source_attempt_id}/attempt",
        headers=auth_headers(),
        json={"answer": " 42 ", "durationS": 30},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["correct"] is True
    assert body["mastery"] is None
    assert body["nextReviewAt"] is None
    assert body["analysis"] == "配方得 f(x)=(x-1)²+2。"

    state = fetch_state()
    retry = [row for row in state["attempts"] if row.id == body["attemptId"]][0]
    assert retry.correct is True
    assert retry.error_tags == []
    assert retry.raw_answer == {"answer": " 42 "}
    assert retry.duration_s == 30
    assert state["misconceptions"] == []
    assert state["tasks"] == []


def test_mistake_attempt_wrong_creates_misconception_and_review(client, ai_ready):
    source = seed_source_item()
    source_attempt_id = seed_mistake(source, error_tags=["审题失误"])

    first = client.post(
        f"/api/v1/math/mistakes/{source_attempt_id}/attempt",
        headers=auth_headers(),
        json={"answer": "0", "hintUsed": True},
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["correct"] is False
    assert body["nextReviewAt"] is not None

    state = fetch_state()
    assert len(state["misconceptions"]) == 1
    assert state["misconceptions"][0].count == 1
    assert state["misconceptions"][0].error_type == "审题失误"
    assert state["misconceptions"][0].knowledge_point_id == source["kpId"]
    assert len(state["tasks"]) == 1
    assert state["tasks"][0].subject == "math"
    assert state["tasks"][0].content_item_id == source["itemId"]
    assert state["tasks"][0].origin == "mistake_retrain"
    assert state["tasks"][0].status == "pending"
    retry = [row for row in state["attempts"] if row.id == body["attemptId"]][0]
    assert retry.error_tags == ["retry_wrong"]
    assert retry.hint_used is True

    second = client.post(
        f"/api/v1/math/mistakes/{source_attempt_id}/attempt",
        headers=auth_headers(),
        json={"answer": "1"},
    )
    assert second.status_code == 200, second.text
    state = fetch_state()
    assert len(state["misconceptions"]) == 1
    assert state["misconceptions"][0].count == 2


def test_mistake_mastered_marks_evidence_and_closes_review(client, ai_ready):
    source = seed_source_item()
    source_attempt_id = seed_mistake(source)
    client.post(
        f"/api/v1/math/mistakes/{source_attempt_id}/attempt",
        headers=auth_headers(),
        json={"answer": "0"},
    )

    response = client.post(
        f"/api/v1/math/mistakes/{source_attempt_id}/mastered", headers=auth_headers()
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["acknowledged"] is True
    assert "延时复习" in body["note"]

    state = fetch_state()
    assert len(state["mastery"]) == 1
    evidence = state["mastery"][0].evidence
    assert evidence["manualMastered"] is True
    assert "at" in evidence
    assert all(task.status == "done" for task in state["tasks"])


def test_mistake_missing_attempt(client, ai_ready):
    response = client.post(
        "/api/v1/math/mistakes/999999/attempt", headers=auth_headers(), json={"answer": "1"}
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "attempt_not_found"
    mastered = client.post(
        "/api/v1/math/mistakes/999999/mastered", headers=auth_headers()
    )
    assert mastered.status_code == 404
    assert mastered.json()["error"]["code"] == "attempt_not_found"


def test_variant_bad_json_billed(client, ai_ready, monkeypatch):
    source = seed_source_item()

    async def fake_completion(payload, invocation=None):
        return {
            "choices": [{"message": {"content": "抱歉，这次不生成 JSON。"}}],
            "usage": {"prompt_tokens": 600, "completion_tokens": 400, "total_tokens": 1000},
        }

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    job = wait_job(client, run_variant(client, source["itemId"]).json()["jobId"])
    assert job["status"] == "failed"
    assert job["result"]["error"]["code"] == "AI_BAD_JSON"

    state = fetch_state()
    assert len(state["logs"]) == 1
    assert state["logs"][0].endpoint == "math.variant_generate"
    assert state["logs"][0].status == "error"
    assert state["logs"][0].error_code == "AI_BAD_JSON"
    assert state["logs"][0].units == 1
    assert [item for item in state["allItems"] if item.source_type == "ai_generated"] == []


def fetch_job_attempts() -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return (await db.scalar(select(Job.attempts))) or 0

    return asyncio.run(run())


def test_variant_upstream_error_zero_charge(client, ai_ready, monkeypatch):
    source = seed_source_item()

    async def failing(payload, invocation=None):
        raise UpstreamError("AI_UPSTREAM_UNAVAILABLE", 502)

    monkeypatch.setattr(providers, "chat_completion", failing)
    monkeypatch.setattr(workers, "BACKOFF_BASE_S", 0.0)
    job = wait_job(client, run_variant(client, source["itemId"]).json()["jobId"])
    assert job["status"] == "failed", job
    assert job["result"]["error"]["code"] == "AI_UPSTREAM_UNAVAILABLE"
    assert fetch_job_attempts() == settings.job_max_attempts

    snapshot = client.get("/api/v1/ai/quota", headers=auth_headers()).json()
    assert snapshot["fuel"]["used"] == 0

    state = fetch_state()
    assert len(state["logs"]) == settings.job_max_attempts
    assert all(log.status == "error" for log in state["logs"])
    assert all(log.units == 0 for log in state["logs"])


def test_variant_source_filter_fills_pages(client):
    async def insert():
        async with SessionLocal() as db:
            rows = []
            for index in range(6):
                source = 900 if index % 2 == 0 else 901
                item = ContentItem(
                    subject="math",
                    kind="exercise",
                    source_type="ai_generated",
                    stem={"sourceItemId": source, "text": f"变式{index}", "label": "变式"},
                    answer={"text": "1"},
                )
                db.add(item)
                rows.append(item)
            await db.commit()
            return [row.id for row in rows]

    ids = asyncio.run(insert())
    target = [ids[0], ids[2], ids[4]]
    headers = auth_headers()

    page_one = client.get("/api/v1/math/variants?sourceItemId=900&limit=2", headers=headers).json()
    assert [int(row["id"]) for row in page_one] == target[:2]
    page_two = client.get(
        f"/api/v1/math/variants?sourceItemId=900&limit=2&cursor={target[1]}", headers=headers
    ).json()
    assert [int(row["id"]) for row in page_two] == [target[2]]
    page_three = client.get(
        f"/api/v1/math/variants?sourceItemId=900&limit=2&cursor={target[2]}", headers=headers
    ).json()
    assert page_three == []
