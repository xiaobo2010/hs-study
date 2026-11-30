import asyncio
import copy
import json
import time

import pytest
from sqlalchemy import select

from app.ai import providers
from app.ai.config import ai_settings
from app.ai.providers import UpstreamError
from app.core.config import settings
from app.db.engine import SessionLocal
from app.models import Job, User
from app.models.ai import AiUsageLog
from app.models.writing import WritingFeedback, WritingMaterial, WritingVersion, WritingWork
import app.workers as workers
from tests.conftest import auth_headers

FRAMEWORK_JSON = {
    "thesis": {"verdict": "可行", "comment": "论点清晰，可再收紧范围。"},
    "points": [
        {"verdict": "可行", "comment": "分论点一有递进。"},
        {"verdict": "需调整", "comment": "分论点二与论点一重复。"},
    ],
    "overall": "整体框架成立，建议把第二个分论点改成反向论证。",
}

OUTLINE_JSON = {
    "title": "在取舍中成长",
    "sections": [
        {"stage": "提出论点", "content": "选择需要比较目标与代价，而非只凭一时热情。"},
        {"stage": "论据与分析", "content": "以学习时间有限时的任务取舍为例，分析比较依据。"},
        {"stage": "条件与结论", "content": "信息变化时应重新判断，坚持不等于拒绝调整。"},
    ],
}

REVIEW_JSON = {
    "title": "选择与坚持",
    "prompt": "以选择为话题写一篇不少于 800 字的议论文。",
    "paragraphs": [
        {
            "text": "选择需要比较目标与代价，不能只凭一时热情。",
            "comments": [
                {
                    "anchor": "比较目标与代价",
                    "note": "判断清楚，可补充一个论据并分析比较的依据。",
                    "kind": "suggestion",
                }
            ],
        },
        {
            "text": "判断所依据的信息变化时，调整选择也是负责，而非轻易放弃。",
            "comments": [
                {
                    "anchor": "信息变化时",
                    "note": "交代判断的条件，避免把坚持绝对化。",
                    "kind": "highlight",
                }
            ],
        },
    ],
    "dimensions": [
        {"name": "立意", "score": 9, "max": 10, "comment": "观点切题且明确。"},
        {"name": "结构", "score": 7, "max": 10, "comment": "两段之间缺少过渡。"},
        {"name": "语言", "score": 6, "max": 10, "comment": "部分概念需要界定。"},
        {"name": "素材", "score": 6, "max": 10, "comment": "缺少具体论据及其分析。"},
    ],
    "totalScore": 28,
    "totalMax": 40,
    "grade": "二类文",
    "overall": "论点清楚，也说明了调整选择的条件。下一步补充具体论据，解释论据如何支持判断。",
}

MATERIAL_JSON = {
    "kind": "quote",
    "title": "苟有恒，何必三更眠五更起",
    "content": "明代学者胡居仁以「苟有恒，何必三更眠五更起」自勉，强调学习的持续性。",
    "themes": ["坚持", "学习"],
    "angles": ["以恒心对抗焦虑"],
    "source": "《居业录》",
}

VERIFY_JSON = {"verification": "verified", "note": "出处可查，引文与原文一致。"}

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
    deadline = time.monotonic() + timeout
    while True:
        body = client.get(f"/api/v1/jobs/{job_id}", headers=auth_headers()).json()
        assert body["status"] in ("pending", "running", "done", "failed"), body
        if body["status"] in ("done", "failed"):
            return body
        assert time.monotonic() < deadline, body
        time.sleep(0.05)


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


def run_job(client, kind: str, params: dict) -> dict:
    quota = client.get("/api/v1/ai/quota", headers=auth_headers())
    assert quota.status_code == 200, quota.text
    return wait_job(client, _insert_job(kind, params))


def load_rows() -> dict:
    async def run() -> dict:
        async with SessionLocal() as db:
            return {
                "works": list((await db.scalars(select(WritingWork))).all()),
                "versions": list((await db.scalars(select(WritingVersion))).all()),
                "feedbacks": list((await db.scalars(select(WritingFeedback))).all()),
                "materials": list((await db.scalars(select(WritingMaterial))).all()),
                "logs": list((await db.scalars(select(AiUsageLog))).all()),
            }

    return asyncio.run(run())


def seed_material() -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            user = await db.scalar(select(User).where(User.authentik_uid == "uid-student"))
            assert user is not None
            material = WritingMaterial(
                user_id=user.id,
                kind="event",
                title="敦煌守护者",
                content="常书鸿放弃巴黎生活，赴敦煌守护石窟数十年。",
                themes=["坚守", "选择"],
                angles=["个人理想与时代责任"],
                origin="self",
                source="敦煌研究院院史",
                verification="unverified",
                note="我的批注：可用于「坚守」主题。",
            )
            db.add(material)
            await db.commit()
            return int(material.id)

    return asyncio.run(run())


def test_framework_review_done_with_usage_log(client, ai_ready, monkeypatch):
    async def fake_completion(payload, invocation=None):
        assert "只按议论文的逻辑展开" in payload["messages"][0]["content"]
        return chat_body(FRAMEWORK_JSON, fenced=True)

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    job = run_job(
        client,
        "composition.framework_review",
        {
            "topicId": 12,
            "thesis": "真正的成长来自主动的取舍。",
            "points": ["取舍需要判断力。", "取舍需要承担代价。"],
            "evidences": ["苏轼被贬黄州后完成自我重建。"],
        },
    )
    assert job["status"] == "done", job
    result = job["result"]
    assert set(result) == {"thesis", "points", "overall", "promptVersion", "units"}
    assert result["thesis"]["verdict"] == "可行"
    assert result["thesis"]["comment"]
    assert [item["verdict"] for item in result["points"]] == ["可行", "需调整"]
    assert result["overall"].startswith("整体框架成立")
    assert result["promptVersion"] == "composition-framework-argumentative-v2"
    assert result["units"] == 2

    rows = load_rows()
    assert len(rows["logs"]) == 1
    log = rows["logs"][0]
    assert log.endpoint == "composition.framework_review"
    assert log.status == "success"
    assert log.units == 2
    assert log.total_tokens == 1500


@pytest.mark.parametrize(
    "path,payload,field,answer,persisted",
    [
        (
            "/api/v1/chinese/composition/framework-review",
            {"thesis": "学习需要坚持", "points": ["坚持观察"], "evidences": []},
            "topicText", FRAMEWORK_JSON, False,
        ),
        (
            "/api/v1/chinese/composition/outline",
            {"mode": "guided"},
            "topicText", OUTLINE_JSON, False,
        ),
        (
            "/api/v1/chinese/composition/submit",
            {"title": "我的观察", "text": "我在日常观察中发现了成长的意义。"},
            "topicText", REVIEW_JSON, True,
        ),
        (
            "/api/v1/english/writing/framework-review",
            {"taskType": "continuation", "framework": {"characters": ["Tom"]}},
            "taskMaterial", EN_FRAMEWORK_JSON, False,
        ),
        (
            "/api/v1/english/writing/submit",
            {"taskType": "application", "text": "Dear Tom, please join our school reading club."},
            "taskMaterial", EN_ESSAY_JSON, True,
        ),
    ],
)
def test_photo_question_reaches_worker_and_saved_version(
    client, ai_ready, monkeypatch, path, payload, field, answer, persisted,
):
    question = "拍照识别题面：阅读下面的材料，根据要求写作。Write about learning through observation."
    captured = []

    async def fake_completion(request, invocation=None):
        user_message = next(message["content"] for message in request["messages"] if message["role"] == "user")
        captured.append(json.loads(user_message))
        return chat_body(answer)

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    response = client.post(path, headers=auth_headers(), json={**payload, field: f"  {question}\n"})
    assert response.status_code == 202, response.text
    job = wait_job(client, response.json()["jobId"])
    assert job["status"] == "done", job
    assert len(captured) == 1
    assert captured[0][field] == question
    if persisted:
        versions = load_rows()["versions"]
        assert len(versions) == 1
        assert versions[0].framework[field] == question


@pytest.mark.parametrize("field,schema", [
    ("topicText", "FrameworkReviewIn"),
    ("topicText", "OutlineIn"),
    ("topicText", "CompositionSubmitIn"),
    ("taskMaterial", "WritingFrameworkReviewIn"),
    ("taskMaterial", "WritingSubmitIn"),
])
def test_question_text_contract_rejects_blank_and_oversize(field, schema):
    from pydantic import ValidationError

    from app.schemas import chinese, english

    model = getattr(chinese, schema, None) or getattr(english, schema)
    defaults = {
        "thesis": "论点", "points": [], "evidences": [], "mode": "guided",
        "text": "正文", "taskType": "application",
    }
    assert model.model_validate(defaults).model_dump(by_alias=True)[field] is None
    for invalid in [" \n\t", "题" * 20001]:
        with pytest.raises(ValidationError):
            model.model_validate({**defaults, field: invalid})


def test_outline_done_with_sections(client, ai_ready, monkeypatch):
    async def fake_completion(payload, invocation=None):
        assert "议论文提纲" in payload["messages"][0]["content"]
        assert "论据并解释其证明关系" in payload["messages"][0]["content"]
        return chat_body(OUTLINE_JSON)

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    job = run_job(
        client, "composition.outline", {"topicId": 12, "mode": "guided", "materialIds": ["m1"]}
    )
    assert job["status"] == "done", job
    result = job["result"]
    assert result["title"] == "在取舍中成长"
    assert len(result["sections"]) == 3
    assert all(section["stage"] and section["content"] for section in result["sections"])
    assert result["promptVersion"] == "composition-outline-argumentative-v2"
    assert result["units"] == 2


def test_review_creates_work_version_feedback_and_second_version(client, ai_ready, monkeypatch):
    async def fake_completion(payload, invocation=None):
        assert "只按议论文的逻辑展开" in payload["messages"][0]["content"]
        return chat_body(REVIEW_JSON)

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    text = "选择需要比较目标与代价，不能只凭一时热情。\n\n判断所依据的信息变化时，调整选择也是负责，而非轻易放弃。"
    first = run_job(
        client,
        "composition.review",
        {"topicId": 12, "title": "我的选择", "text": text, "outlineId": 3},
    )
    assert first["status"] == "done", first
    result = first["result"]
    assert result["workId"] > 0
    assert result["versionId"] > 0
    assert result["promptVersion"] == "composition-review-argumentative-v3"
    assert result["units"] == 2
    essay = result["essay"]
    assert essay["title"] == "选择与坚持"
    assert len(essay["paragraphs"]) == 2
    assert essay["paragraphs"][0]["comments"][0]["kind"] == "suggestion"
    assert len(essay["dimensions"]) == 4
    assert essay["totalScore"] == 28 and essay["totalMax"] == 40
    assert essay["grade"] == "二类文"

    rows = load_rows()
    assert len(rows["works"]) == 1
    work = rows["works"][0]
    assert work.id == result["workId"]
    assert work.subject == "chinese"
    assert work.work_type == "essay"
    assert work.title == "我的选择"
    assert len(rows["versions"]) == 1
    version = rows["versions"][0]
    assert version.id == result["versionId"]
    assert version.work_id == work.id
    assert version.version_no == 1
    assert version.framework == {"outlineId": 3}
    assert version.text == text
    assert len(rows["feedbacks"]) == 1
    feedback = rows["feedbacks"][0]
    assert feedback.version_id == version.id
    assert feedback.score == {"totalScore": 28, "totalMax": 40}
    assert feedback.dimensions == essay["dimensions"]
    assert feedback.paragraph_notes == [p["comments"] for p in essay["paragraphs"]]
    assert feedback.overall == essay["overall"]

    second = run_job(
        client,
        "composition.review",
        {"workId": result["workId"], "title": "我的选择", "text": text + "\n\n我仍记得那天的风。"},
    )
    assert second["status"] == "done", second
    assert second["result"]["workId"] == result["workId"]
    assert second["result"]["versionId"] != result["versionId"]

    rows = load_rows()
    assert len(rows["works"]) == 1
    assert sorted(version.version_no for version in rows["versions"]) == [1, 2]
    assert len(rows["feedbacks"]) == 2


def test_material_generate_persists_ai_material(client, ai_ready, monkeypatch):
    async def fake_completion(payload, invocation=None):
        assert "高中议论文论据编辑" in payload["messages"][0]["content"]
        return chat_body(MATERIAL_JSON)

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    job = run_job(
        client, "composition.material_generate", {"theme": "坚持", "angle": "以恒心对抗焦虑"}
    )
    assert job["status"] == "done", job
    result = job["result"]
    material = result["material"]
    assert material["kind"] == "quote"
    assert material["origin"] == "ai"
    assert material["verification"] == "unverified"
    assert material["source"] == "《居业录》"
    assert material["themes"] == ["坚持", "学习"]
    assert result["promptVersion"] == "material-generate-argumentative-v2"
    assert result["units"] == 2

    rows = load_rows()
    assert len(rows["materials"]) == 1
    row = rows["materials"][0]
    assert row.id == result["materialId"]
    assert row.origin == "ai"
    assert row.verification == "unverified"
    assert row.kind == "quote"
    assert row.source == "《居业录》"
    assert row.themes == ["坚持", "学习"]


def test_material_generate_missing_source_fails_with_bad_json_billing(client, ai_ready, monkeypatch):
    bad = copy.deepcopy(MATERIAL_JSON)
    bad["source"] = ""

    async def fake_completion(payload, invocation=None):
        return chat_body(bad)

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    job = run_job(client, "composition.material_generate", {"theme": "坚持"})
    assert job["status"] == "failed", job
    assert job["result"]["error"]["code"] == "AI_BAD_JSON"

    rows = load_rows()
    assert rows["materials"] == []
    assert len(rows["logs"]) == 1
    assert rows["logs"][0].status == "error"
    assert rows["logs"][0].error_code == "AI_BAD_JSON"
    assert rows["logs"][0].units > 0
    snapshot = client.get("/api/v1/ai/quota", headers=auth_headers()).json()
    assert snapshot["fuel"]["used"] > 0


def test_material_verify_signals_only_and_missing_material_fails(client, ai_ready, monkeypatch):
    client.get("/api/v1/ai/quota", headers=auth_headers())
    material_id = seed_material()

    async def fake_completion(payload, invocation=None):
        assert "敦煌守护者" in payload["messages"][1]["content"]
        return chat_body(VERIFY_JSON)

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    job = run_job(client, "composition.material_verify", {"materialId": material_id})
    assert job["status"] == "done", job
    result = job["result"]
    assert result["materialId"] == material_id
    assert result["verification"] == "unverified"
    assert result["note"] == "我的批注：可用于「坚守」主题。"
    assert result["qualitySignal"] == VERIFY_JSON
    assert result["units"] == 2

    rows = load_rows()
    assert len(rows["materials"]) == 1
    assert rows["materials"][0].verification == "unverified"
    assert rows["materials"][0].note == "我的批注：可用于「坚守」主题。"

    owner = auth_headers(uid="verify-owner", username="owner", groups="study-users,admins")
    retained = client.patch(
        f"/api/v1/admin/content/material/{material_id}/review", headers=owner,
        json={"decision": "retain", "note": "人工保留"},
    )
    assert retained.status_code == 200

    async def negative_signal(payload, invocation=None):
        return chat_body({"verification": "failed", "note": "AI 质疑"})

    monkeypatch.setattr(providers, "chat_completion", negative_signal)
    retained_job = run_job(client, "composition.material_verify", {"materialId": material_id})
    assert retained_job["status"] == "done"
    assert retained_job["result"]["verification"] == "verified"
    assert retained_job["result"]["note"] == "人工保留"
    assert retained_job["result"]["qualitySignal"]["verification"] == "failed"
    assert load_rows()["materials"][0].verification == "verified"
    assert client.patch(
        f"/api/v1/admin/content/material/{material_id}/review", headers=owner,
        json={"decision": "remove", "note": "人工移除"},
    ).status_code == 200

    called = {"count": 0}

    async def failing_if_called(payload, invocation=None):
        called["count"] += 1
        return chat_body(VERIFY_JSON)

    monkeypatch.setattr(providers, "chat_completion", failing_if_called)
    missing = run_job(client, "composition.material_verify", {"materialId": 9999})
    assert missing["status"] == "failed", missing
    assert missing["result"]["error"]["code"] == "material_not_found"
    removed = run_job(client, "composition.material_verify", {"materialId": material_id})
    assert removed["status"] == "failed", removed
    assert removed["result"]["error"]["code"] == "material_not_found"
    assert load_rows()["materials"][0].verification == "failed"
    assert load_rows()["materials"][0].note == "人工移除"
    assert called["count"] == 0


def fetch_job_attempts() -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return (await db.scalar(select(Job.attempts))) or 0

    return asyncio.run(run())


def test_upstream_error_fails_without_charging_quota(client, ai_ready, monkeypatch):
    async def failing(payload, invocation=None):
        raise UpstreamError("AI_UPSTREAM_UNAVAILABLE", 502)

    monkeypatch.setattr(providers, "chat_completion", failing)
    monkeypatch.setattr(workers, "BACKOFF_BASE_S", 0.0)
    job = run_job(
        client,
        "composition.framework_review",
        {"thesis": "论点", "points": ["分论点"], "evidences": []},
    )
    assert job["status"] == "failed", job
    assert job["result"]["error"]["code"] == "AI_UPSTREAM_UNAVAILABLE"
    assert fetch_job_attempts() == settings.job_max_attempts

    snapshot = client.get("/api/v1/ai/quota", headers=auth_headers()).json()
    assert snapshot["fuel"]["used"] == 0
    rows = load_rows()
    assert len(rows["logs"]) == settings.job_max_attempts
    assert all(log.status == "error" for log in rows["logs"])
    assert all(log.units == 0 for log in rows["logs"])
    assert all(log.error_code == "AI_UPSTREAM_UNAVAILABLE" for log in rows["logs"])


def test_english_submit_creates_english_work_with_four_dimensions(client, ai_ready, monkeypatch):
    async def fake_completion(payload, invocation=None):
        assert "英语写作阅卷教师" in payload["messages"][0]["content"]
        return chat_body(EN_ESSAY_JSON)

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    job = run_job(
        client,
        "english.writing_review",
        {
            "taskId": 5,
            "stage": "submit",
            "type": "continuation",
            "title": "The Gift",
            "text": "I opened the box and found a worn notebook.",
        },
    )
    assert job["status"] == "done", job
    result = job["result"]
    assert result["promptVersion"] == "english-writing-v2"
    assert result["units"] == 2
    assert [d["name"] for d in result["essay"]["dimensions"]] == [
        "Content",
        "Organization",
        "Language",
        "Cohesion",
    ]
    assert len(result["essay"]["dimensions"]) == 4
    assert result["workId"] > 0 and result["versionId"] > 0

    rows = load_rows()
    assert len(rows["works"]) == 1
    work = rows["works"][0]
    assert work.subject == "english"
    assert work.work_type == "continuation"
    assert work.title == "The Gift"
    assert rows["versions"][0].work_id == work.id
    assert rows["versions"][0].version_no == 1
    assert len(rows["feedbacks"]) == 1


def test_english_framework_stage_done(client, ai_ready, monkeypatch):
    async def fake_completion(payload, invocation=None):
        return chat_body(EN_FRAMEWORK_JSON, fenced=True)

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    job = run_job(
        client,
        "english.writing_review",
        {
            "taskId": 5,
            "stage": "framework",
            "type": "application",
            "characters": ["Li Hua"],
            "conflict": "时间冲突",
            "paragraphPlans": ["说明目的", "提出请求"],
            "audience": "foreign friend",
            "purpose": "invite",
            "keyPoints": ["time", "place"],
        },
    )
    assert job["status"] == "done", job
    result = job["result"]
    assert result["verdict"] == "需调整"
    assert len(result["slots"]) == 2
    assert result["slots"][0]["key"] == "characters"
    assert result["overall"]
    assert result["promptVersion"] == "english-writing-v2"
    assert result["units"] == 2
    rows = load_rows()
    assert rows["works"] == []


def test_optional_fields_can_be_omitted(client, ai_ready, monkeypatch):
    async def framework_completion(payload, invocation=None):
        return chat_body(FRAMEWORK_JSON)

    monkeypatch.setattr(providers, "chat_completion", framework_completion)
    framework = run_job(
        client,
        "composition.framework_review",
        {"thesis": "论点", "points": ["分论点一"], "evidences": []},
    )
    assert framework["status"] == "done", framework

    async def outline_completion(payload, invocation=None):
        return chat_body(OUTLINE_JSON)

    monkeypatch.setattr(providers, "chat_completion", outline_completion)
    outline = run_job(client, "composition.outline", {"mode": "reference"})
    assert outline["status"] == "done", outline

    async def material_completion(payload, invocation=None):
        assert "angle" in payload["messages"][1]["content"]
        return chat_body(MATERIAL_JSON)

    monkeypatch.setattr(providers, "chat_completion", material_completion)
    material = run_job(client, "composition.material_generate", {"theme": "坚持"})
    assert material["status"] == "done", material
    assert material["result"]["material"]["origin"] == "ai"
