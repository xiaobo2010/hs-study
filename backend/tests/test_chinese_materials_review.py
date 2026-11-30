import asyncio
import json
import time

import pytest
from sqlalchemy import select

from app.ai import providers
from app.ai.config import ai_settings
from app.db.engine import SessionLocal
from app.models import Job, User
from app.models.writing import WritingFeedback, WritingVersion, WritingWork
from tests.conftest import auth_headers

REVIEW_JSON = {
    "title": "选择与坚持",
    "prompt": "",
    "paragraphs": [
        {"text": "那年夏天，我站在报名表前久久没有落笔。", "comments": []},
    ],
    "dimensions": [
        {"name": "立意", "score": 9, "max": 10, "comment": "切题。"},
        {"name": "结构", "score": 7, "max": 10, "comment": "两段之间缺少过渡。"},
        {"name": "语言", "score": 6, "max": 10, "comment": "描写偏概括。"},
        {"name": "素材", "score": 6, "max": 10, "comment": "素材单薄。"},
    ],
    "totalScore": 28,
    "totalMax": 40,
    "grade": "二类文",
    "overall": "叙事完整，情感真实。",
}


@pytest.fixture()
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


def _run(coro):
    return asyncio.run(coro)


def seed(*rows):
    async def run():
        async with SessionLocal() as db:
            db.add_all(rows)
            await db.commit()
            return [row.id for row in rows]

    return _run(run())


def fetch(model):
    async def run():
        async with SessionLocal() as db:
            return (await db.execute(select(model))).scalars().all()

    return _run(run())


def test_submit_with_material_ids_injects_summaries_into_job_params(client, idle_worker):
    headers = auth_headers()
    owned = client.post(
        "/api/v1/chinese/materials",
        headers=headers,
        json={
            "kind": "quote",
            "title": "锲而不舍",
            "content": "锲而舍之，朽木不折；锲而不舍，金石可镂。",
            "themes": ["坚持"],
            "source": "《劝学》荀子",
        },
    ).json()
    foreign = client.post(
        "/api/v1/chinese/materials",
        headers=auth_headers(uid="uid-other", username="other"),
        json={"kind": "event", "title": "别人的素材", "content": "内容", "themes": ["科技"]},
    ).json()

    accepted = client.post(
        "/api/v1/chinese/composition/submit",
        headers=headers,
        json={"text": "正文内容", "materialIds": [owned["id"]]},
    )
    assert accepted.status_code == 202
    assert accepted.json()["status"] == "pending"
    jobs = [job for job in fetch(Job) if job.kind == "composition.review"]
    assert len(jobs) == 1
    assert jobs[0].kind == "composition.review"
    params = jobs[0].params
    assert params["text"] == "正文内容"
    assert params["materialIds"] == [owned["id"]]
    assert params["materials"] == [
        {
            "id": owned["id"],
            "title": "锲而不舍",
            "source": "《劝学》荀子",
            "verification": "unverified",
        }
    ]

    denied = client.post(
        "/api/v1/chinese/composition/submit",
        headers=headers,
        json={"text": "正文", "materialIds": [foreign["id"]]},
    )
    assert denied.status_code == 404
    assert denied.json()["error"]["code"] == "material_not_found"

    missing = client.post(
        "/api/v1/chinese/composition/submit",
        headers=headers,
        json={"text": "正文", "materialIds": [99999]},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "material_not_found"

    overflow = client.post(
        "/api/v1/chinese/composition/submit",
        headers=headers,
        json={"text": "正文", "materialIds": list(range(1, 12))},
    )
    assert overflow.status_code == 422
    assert overflow.json()["error"]["code"] == "validation_error"

    plain = client.post(
        "/api/v1/chinese/composition/submit",
        headers=headers,
        json={"text": "无素材正文"},
    )
    assert plain.status_code == 202
    jobs = [job for job in fetch(Job) if job.kind == "composition.review"]
    assert len(jobs) == 2
    plain_job = next(job for job in jobs if job.params.get("text") == "无素材正文")
    assert "materials" not in plain_job.params
    assert plain_job.params.get("materialIds") is None


def test_works_listing_embeds_latest_feedback_and_null(client, idle_worker):
    headers = auth_headers()
    work_a, work_b = seed(
        WritingWork(user_id=1, subject="chinese", work_type="essay", title="第一篇"),
        WritingWork(user_id=1, subject="chinese", work_type="essay", title="第二篇"),
    )
    version_a1, version_a2, version_b1 = seed(
        WritingVersion(work_id=work_a, version_no=1, text="初稿"),
        WritingVersion(work_id=work_a, version_no=2, text="二稿"),
        WritingVersion(work_id=work_b, version_no=1, text="单版"),
    )
    seed(
        WritingFeedback(
            version_id=version_a1,
            score={"totalScore": 30, "totalMax": 40},
            dimensions=[{"name": "立意", "score": 8, "max": 10, "comment": "稳"}],
            paragraph_notes=[[{"anchor": "初", "note": "开头略平", "kind": "suggestion"}]],
            overall="初稿总评",
        ),
        WritingFeedback(version_id=version_b1, score={"totalScore": 20, "totalMax": 40}, overall="旧批改"),
        WritingFeedback(version_id=version_b1, score={"totalScore": 25, "totalMax": 40}, overall="最新批改"),
    )

    listing = client.get("/api/v1/chinese/works", headers=headers)
    assert listing.status_code == 200
    by_id = {work["id"]: work for work in listing.json()}
    versions_a = {version["versionNo"]: version for version in by_id[work_a]["versions"]}
    assert versions_a[1]["feedback"]["score"] == {"totalScore": 30, "totalMax": 40}
    assert versions_a[1]["feedback"]["dimensions"][0]["name"] == "立意"
    assert versions_a[1]["feedback"]["paragraphNotes"][0][0]["kind"] == "suggestion"
    assert versions_a[1]["feedback"]["overall"] == "初稿总评"
    assert versions_a[2]["feedback"] is None
    version_b = by_id[work_b]["versions"][0]
    assert version_b["feedback"]["score"] == {"totalScore": 25, "totalMax": 40}
    assert version_b["feedback"]["overall"] == "最新批改"

    single = client.get(f"/api/v1/chinese/works/{work_a}", headers=headers)
    assert single.status_code == 200
    single_versions = {version["versionNo"]: version for version in single.json()["versions"]}
    assert single_versions[1]["feedback"]["overall"] == "初稿总评"
    assert single_versions[2]["feedback"] is None


def _insert_job(kind: str, params: dict) -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            user = await db.scalar(select(User).where(User.authentik_uid == "uid-student"))
            assert user is not None
            job = Job(
                user_id=user.id,
                kind=kind,
                params=params,
                status="pending",
                prompt_version="v1",
            )
            db.add(job)
            await db.commit()
            return int(job.id)

    return asyncio.run(run())


def _wait_job(client, job_id: int, timeout: float = 8.0) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        body = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers()).json()
        assert body["status"] in ("pending", "running", "done", "failed"), body
        if body["status"] in ("done", "failed"):
            return body
        assert time.monotonic() < deadline, body
        time.sleep(0.05)


def _chat_body() -> dict:
    return {
        "choices": [{"message": {"content": json.dumps(REVIEW_JSON, ensure_ascii=False)}}],
        "usage": {"prompt_tokens": 800, "completion_tokens": 700, "total_tokens": 1500},
    }


def test_review_worker_annotates_materials_and_bumps_prompt_version(client, monkeypatch):
    ai = ai_settings()
    monkeypatch.setattr(ai, "upstream_api_key", "sk-test")
    captured: dict[str, str] = {}

    async def fake_completion(payload, invocation=None):
        captured["user_text"] = payload["messages"][1]["content"]
        return _chat_body()

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    assert client.get("/api/v1/ai/quota", headers=auth_headers()).status_code == 200
    params = {
        "topicId": 12,
        "title": "我的选择",
        "text": "那年夏天，我站在报名表前久久没有落笔。",
        "materialIds": [7, 8],
        "materials": [
            {"id": 7, "title": "锲而不舍", "source": "《劝学》荀子", "verification": "unverified"},
            {"id": 8, "title": "航天精神", "source": None, "verification": "verified"},
        ],
    }
    job = _wait_job(client, _insert_job("composition.review", params))
    assert job["status"] == "done", job
    assert job["result"]["promptVersion"] == "composition-review-argumentative-v3-materials"
    assert "锲而不舍" in captured["user_text"]
    assert "《劝学》荀子" in captured["user_text"]
    assert "未核实，仅作参考" in captured["user_text"]
    assert "已核实" in captured["user_text"]
    assert "materials" in captured["user_text"]


def test_review_worker_without_materials_keeps_v1_prompt(client, monkeypatch):
    ai = ai_settings()
    monkeypatch.setattr(ai, "upstream_api_key", "sk-test")
    captured: dict[str, str] = {}

    async def fake_completion(payload, invocation=None):
        captured["user_text"] = payload["messages"][1]["content"]
        return _chat_body()

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    assert client.get("/api/v1/ai/quota", headers=auth_headers()).status_code == 200
    job = _wait_job(
        client,
        _insert_job("composition.review", {"text": "那年夏天，我站在报名表前久久没有落笔。"}),
    )
    assert job["status"] == "done", job
    assert job["result"]["promptVersion"] == "composition-review-argumentative-v3"
    assert "materials" not in captured["user_text"]
