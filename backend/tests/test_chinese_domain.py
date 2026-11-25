import asyncio
import io
import zipfile

import pytest
from sqlalchemy import select

from app.ai import quota
from app.db.engine import SessionLocal
from app.models import (
    Attempt,
    ContentItem,
    Job,
    ReviewTask,
    WritingVersion,
    WritingWork,
)
from tests.conftest import auth_headers


@pytest.fixture(autouse=True)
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


def test_dictation_queue_filters_by_kind_scope_and_phenomenon(client):
    seed(
        ContentItem(
            subject="chinese",
            kind="dictation",
            stem={"source": "《劝学》荀子", "hint": "积累之喻", "module": "必修上"},
            answer={"text": "故不积跬步，无以至千里。"},
        ),
        ContentItem(
            subject="chinese",
            kind="context",
            stem={"source": "《赤壁赋》苏轼", "hint": "清风明月", "module": "必修上"},
            answer={"text": "惟江上之清风，与山间之明月。"},
        ),
        ContentItem(
            subject="chinese",
            kind="word_meaning",
            stem={"title": "通假字", "phenomenon": "通假"},
            answer={"text": "同“曝”，晒"},
        ),
        ContentItem(
            subject="chinese",
            kind="word_meaning",
            stem={"title": "古今异义", "phenomenon": "古今异义"},
            answer={"text": "古义：即使"},
        ),
        ContentItem(
            subject="chinese",
            kind="translation",
            stem={"title": "翻译", "phenomenon": "特殊句式"},
            answer={"text": "学习是不可以停止的。"},
        ),
    )

    default = client.get("/api/v1/chinese/dictation/queue", headers=auth_headers())
    assert default.status_code == 200
    assert len(default.json()) == 1
    assert default.json()[0]["source"] == "《劝学》荀子"

    context = client.get("/api/v1/chinese/dictation/queue?kind=context", headers=auth_headers())
    assert [item["source"] for item in context.json()] == ["《赤壁赋》苏轼"]

    words = client.get("/api/v1/chinese/dictation/queue?kind=word_meaning", headers=auth_headers())
    assert len(words.json()) == 2

    phenomenon = client.get(
        "/api/v1/chinese/dictation/queue?kind=word_meaning&phenomenon=通假",
        headers=auth_headers(),
    )
    assert len(phenomenon.json()) == 1
    assert "曝" in phenomenon.json()[0]["answer"]

    scoped = client.get("/api/v1/chinese/dictation/queue?kind=context&scope=必修上", headers=auth_headers())
    assert len(scoped.json()) == 1
    empty = client.get("/api/v1/chinese/dictation/queue?kind=context&scope=必修下", headers=auth_headers())
    assert empty.json() == []

    missing = client.get("/api/v1/chinese/dictation/queue?kind=translation&cursor=9999", headers=auth_headers())
    assert missing.json() == []


def test_dictation_attempt_scores_diff_and_review_tasks(client):
    ids = seed(
        ContentItem(
            subject="chinese",
            kind="dictation",
            stem={"source": "《劝学》荀子"},
            answer={"text": "锲而不舍，金石可镂。"},
        ),
        ContentItem(
            subject="chinese",
            kind="context",
            stem={"source": "《劝学》荀子"},
            answer={"text": "故不积跬步，无以至千里；不积小流，无以成江海。"},
        ),
        ContentItem(
            subject="chinese",
            kind="word_meaning",
            stem={"phenomenon": "通假"},
            answer={"text": "同“曝”，晒"},
        ),
        ContentItem(
            subject="chinese",
            kind="translation",
            stem={"phenomenon": "古今异义"},
            answer={"text": "学习是不可以停止的。"},
        ),
    )
    headers = auth_headers()

    correct = client.post(
        "/api/v1/chinese/dictation/attempt",
        headers=headers,
        json={"itemId": ids[0], "text": "锲而不舍 金石可镂"},
    )
    assert correct.status_code == 200
    body = correct.json()
    assert body["correct"] is True
    assert body["answer"].startswith("锲而不舍")
    assert body["source"] == "《劝学》荀子"
    assert body["diff"] == []
    assert body["errorType"] is None
    assert body["nextReviewAt"] is None

    typo = client.post(
        "/api/v1/chinese/dictation/attempt",
        headers=headers,
        json={"itemId": ids[0], "text": "锲而不舍，金石可楼。"},
    ).json()
    assert typo["correct"] is False
    assert typo["errorType"] == "typo"
    assert typo["nextReviewAt"]
    assert [entry["status"] for entry in typo["diff"]][-1] == "wrong"
    assert typo["diff"][-1]["char"] == "楼"
    assert typo["diff"][-1]["expected"] == "镂"
    assert all(entry["status"] in {"ok", "wrong", "missing", "extra"} for entry in typo["diff"])

    misread = client.post(
        "/api/v1/chinese/dictation/attempt",
        headers=headers,
        json={"itemId": ids[1], "text": "故不积跬步，无以至千里；无以成江海。补写结尾"},
    ).json()
    assert misread["correct"] is False
    assert misread["errorType"] == "context_misread"
    assert any(entry["status"] == "missing" for entry in misread["diff"])
    assert any(entry["status"] == "extra" for entry in misread["diff"])

    meaning = client.post(
        "/api/v1/chinese/dictation/attempt",
        headers=headers,
        json={"itemId": ids[2], "kind": "word_meaning", "text": "晒"},
    ).json()
    assert meaning["correct"] is False
    assert meaning["errorType"] == "meaning_incomplete"

    translation = client.post(
        "/api/v1/chinese/dictation/attempt",
        headers=headers,
        json={"itemId": ids[3], "kind": "translation", "text": "学习不可以停止"},
    ).json()
    assert translation["correct"] is False
    assert translation["errorType"] == "keypoint_missed"

    attempts = fetch(Attempt)
    assert len(attempts) == 5
    assert sum(1 for attempt in attempts if attempt.correct) == 1
    tasks = fetch(ReviewTask)
    assert len(tasks) == 4
    assert {task.subject for task in tasks} == {"chinese"}
    assert {task.origin for task in tasks} == {"dictation"}
    assert {task.content_item_id for task in tasks} == {ids[0], ids[1], ids[2], ids[3]}

    missing = client.get("/api/v1/chinese/dictation/queue?kind=no_such_kind", headers=headers)
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "invalid_dictation_kind"
    not_found = client.post(
        "/api/v1/chinese/dictation/attempt",
        headers=headers,
        json={"itemId": 99999, "text": "x"},
    )
    assert not_found.status_code == 404
    assert not_found.json()["error"]["code"] == "content_not_found"


def test_materials_crud_theme_filter_and_isolation(client):
    headers = auth_headers()
    created = client.post(
        "/api/v1/chinese/materials",
        headers=headers,
        json={
            "kind": "quote",
            "title": "锲而不舍",
            "content": "锲而舍之，朽木不折；锲而不舍，金石可镂。",
            "themes": ["坚持", "成长"],
            "angles": ["青年担当"],
            "source": "《劝学》荀子",
            "note": "可用于开头",
        },
    )
    assert created.status_code == 200
    material = created.json()
    assert material["origin"] == "self"
    assert material["verification"] == "unverified"
    assert material["linkedWorkIds"] == []
    assert material["themes"] == ["坚持", "成长"]
    material_id = material["id"]

    other = client.post(
        "/api/v1/chinese/materials",
        headers=headers,
        json={"kind": "event", "title": "航天", "content": "神舟飞天", "themes": ["科技"]},
    ).json()

    by_theme = client.get("/api/v1/chinese/materials?theme=坚持", headers=headers)
    assert [item["id"] for item in by_theme.json()] == [material_id]
    by_kind = client.get("/api/v1/chinese/materials?kind=event", headers=headers)
    assert [item["id"] for item in by_kind.json()] == [other["id"]]
    assert len(client.get("/api/v1/chinese/materials", headers=headers).json()) == 2

    updated = client.patch(
        f"/api/v1/chinese/materials/{material_id}",
        headers=headers,
        json={"title": "锲而不舍（改）", "note": "改批注"},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "锲而不舍（改）"
    assert updated.json()["note"] == "改批注"
    assert updated.json()["content"].startswith("锲而舍之")

    stranger = auth_headers(uid="uid-other", username="other")
    for response in (
        client.patch(
            f"/api/v1/chinese/materials/{material_id}", headers=stranger, json={"title": "偷改"}
        ),
        client.delete(f"/api/v1/chinese/materials/{material_id}", headers=stranger),
    ):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "material_not_found"

    deleted = client.delete(f"/api/v1/chinese/materials/{material_id}", headers=headers)
    assert deleted.status_code == 204
    remaining = client.get("/api/v1/chinese/materials", headers=headers).json()
    assert [item["id"] for item in remaining] == [other["id"]]


def test_material_generate_idempotency_and_quota(client, monkeypatch):
    headers = {**auth_headers(), "Idempotency-Key": "mat-key-1"}
    payload = {"theme": "坚持", "angle": "青年"}

    first = client.post("/api/v1/chinese/materials/generate", headers=headers, json=payload)
    assert first.status_code == 202
    job_id = first.json()["jobId"]
    assert first.json()["status"] == "pending"

    replay = client.post("/api/v1/chinese/materials/generate", headers=headers, json=payload)
    assert replay.status_code == 202
    assert replay.json()["jobId"] == job_id

    conflict = client.post(
        "/api/v1/chinese/materials/generate",
        headers=headers,
        json={"theme": "科技", "angle": "青年"},
    )
    assert conflict.status_code == 422
    assert conflict.json()["error"]["code"] == "idempotency_key_conflict"

    jobs = fetch(Job)
    assert len(jobs) == 1
    assert jobs[0].kind == "composition.material_generate"
    assert jobs[0].params == {"theme": "坚持", "angle": "青年"}

    async def deny(db, user_id, role, amount=1):
        return False, 0, 0

    monkeypatch.setattr(quota, "peek", deny)
    blocked = client.post(
        "/api/v1/chinese/materials/generate",
        headers={**auth_headers(), "Idempotency-Key": "mat-key-2"},
        json={"theme": "科技"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "AI_QUOTA_EXCEEDED"


def test_material_verify_enqueues_owned_job(client):
    headers = auth_headers()
    material = client.post(
        "/api/v1/chinese/materials",
        headers=headers,
        json={"kind": "quote", "title": "出处待核", "content": "内容"},
    ).json()
    foreign = client.post(
        "/api/v1/chinese/materials",
        headers=auth_headers(uid="uid-other", username="other"),
        json={"kind": "quote", "title": "别人的", "content": "内容"},
    ).json()

    accepted = client.post(f"/api/v1/chinese/materials/{material['id']}/verify", headers=headers)
    assert accepted.status_code == 202
    assert accepted.json()["status"] == "pending"

    denied = client.post(f"/api/v1/chinese/materials/{foreign['id']}/verify", headers=headers)
    assert denied.status_code == 404
    assert denied.json()["error"]["code"] == "material_not_found"

    jobs = [job for job in fetch(Job) if job.kind == "composition.material_verify"]
    assert len(jobs) == 1
    assert jobs[0].params == {"materialId": material["id"]}


def test_composition_endpoints_contract_and_idempotency(client, monkeypatch):
    headers = {**auth_headers(), "Idempotency-Key": "comp-1"}
    framework_payload = {
        "topicId": "12",
        "thesis": "守界方能安顿自我",
        "points": ["守界", "破界"],
        "evidences": ["《劝学》", "苏轼"],
        "materialIds": [3],
    }
    framework = client.post(
        "/api/v1/chinese/composition/framework-review", headers=headers, json=framework_payload
    )
    assert framework.status_code == 202
    framework_job = framework.json()["jobId"]
    replay = client.post(
        "/api/v1/chinese/composition/framework-review", headers=headers, json=framework_payload
    )
    assert replay.json()["jobId"] == framework_job

    outline = client.post(
        "/api/v1/chinese/composition/outline",
        headers={**auth_headers(), "Idempotency-Key": "comp-2"},
        json={"topicId": "12", "mode": "guided", "materialIds": []},
    )
    assert outline.status_code == 202

    submit = client.post(
        "/api/v1/chinese/composition/submit",
        headers={**auth_headers(), "Idempotency-Key": "comp-3"},
        json={"topicId": "12", "workId": 1, "title": "边界", "text": "正文内容", "outlineId": 3},
    )
    assert submit.status_code == 202

    invalid = client.post(
        "/api/v1/chinese/composition/framework-review",
        headers=auth_headers(),
        json={"topicId": "12"},
    )
    assert invalid.status_code == 422

    jobs = fetch(Job)
    kinds = [job.kind for job in jobs]
    assert kinds == ["composition.framework_review", "composition.outline", "composition.review"]
    assert jobs[0].params["thesis"] == "守界方能安顿自我"
    assert jobs[0].params["materialIds"] == [3]
    assert jobs[1].params["mode"] == "guided"
    assert jobs[2].params["text"] == "正文内容"

    async def deny(db, user_id, role, amount=1):
        return False, 0, 0

    monkeypatch.setattr(quota, "peek", deny)
    blocked = client.post(
        "/api/v1/chinese/composition/submit",
        headers=auth_headers(),
        json={"text": "正文"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "AI_QUOTA_EXCEEDED"


def test_works_batch_versions_and_export(client):
    headers = auth_headers()
    assert client.get("/api/v1/profile", headers=headers).status_code == 200
    first, second = seed(
        WritingWork(user_id=1, subject="chinese", work_type="composition", title="门内有定守"),
        WritingWork(user_id=1, subject="chinese", work_type="composition", title="第二篇"),
    )
    seed(
        WritingVersion(work_id=first, version_no=1, text="第一版正文\n边界 & <自我>"),
        WritingVersion(work_id=first, version_no=2, text="第二版正文"),
        WritingVersion(work_id=second, version_no=1, text="另一篇正文"),
    )

    listing = client.get("/api/v1/chinese/works", headers=headers)
    assert listing.status_code == 200
    by_id = {item["id"]: item for item in listing.json()}
    assert [version["versionNo"] for version in by_id[first]["versions"]] == [1, 2]
    assert [version["versionNo"] for version in by_id[second]["versions"]] == [1]
    assert by_id[first]["versions"][0]["text"].startswith("第一版正文")

    markdown = client.get(f"/api/v1/chinese/works/{first}/export?format=md", headers=headers)
    assert markdown.status_code == 200
    assert markdown.headers["content-type"].startswith("text/markdown")
    assert "# 门内有定守" in markdown.text
    assert "第二版正文" in markdown.text

    docx = client.get(f"/api/v1/chinese/works/{first}/export?format=docx", headers=headers)
    assert docx.status_code == 200
    assert docx.content[:2] == b"PK"
    with zipfile.ZipFile(io.BytesIO(docx.content)) as archive:
        names = set(archive.namelist())
        assert {"[Content_Types].xml", "_rels/.rels", "word/document.xml"} <= names
        document = archive.read("word/document.xml").decode("utf-8")
    assert "第一版正文" in document
    assert "第二版正文" in document
    assert "&amp;" in document and "&lt;自我&gt;" in document

    pdf = client.get(f"/api/v1/chinese/works/{first}/export?format=pdf", headers=headers)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content[:8] == b"%PDF-1.3"
    assert pdf.headers["content-disposition"] == f'attachment; filename="work-{first}.pdf"'

    unsupported = client.get(f"/api/v1/chinese/works/{first}/export?format=txt", headers=headers)
    assert unsupported.status_code == 400
    assert unsupported.json()["error"]["code"] == "export_unsupported_format"

    stranger = client.get(
        f"/api/v1/chinese/works/{first}/export?format=md",
        headers=auth_headers(uid="uid-other", username="other"),
    )
    assert stranger.status_code == 404
    assert stranger.json()["error"]["code"] == "work_not_found"


def test_materials_theme_filter_fills_pages(client):
    headers = auth_headers()
    ids = []
    for index in range(5):
        theme = "补页" if index % 2 == 0 else "其他"
        row = client.post(
            "/api/v1/chinese/materials",
            headers=headers,
            json={"kind": "event", "title": f"素材{index}", "content": f"内容{index}", "themes": [theme]},
        ).json()
        ids.append(int(row["id"]))
    target = [ids[0], ids[2], ids[4]]

    page_one = client.get("/api/v1/chinese/materials?theme=补页&limit=2", headers=headers).json()
    assert [int(item["id"]) for item in page_one] == target[:2]
    page_two = client.get(
        f"/api/v1/chinese/materials?theme=补页&limit=2&cursor={target[1]}", headers=headers
    ).json()
    assert [int(item["id"]) for item in page_two] == [target[2]]
    page_three = client.get(
        f"/api/v1/chinese/materials?theme=补页&limit=2&cursor={target[2]}", headers=headers
    ).json()
    assert page_three == []
