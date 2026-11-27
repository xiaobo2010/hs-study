from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models import ContentItem, LibraryResource, User
from app.schemas.math_bank import GaokaoQuestionRecord
from tests.conftest import auth_headers

PATH = "/api/v1/math/intake"
YEAR = 2030
PAPER = "fixture"
REVISION = "20301127000000"
STUDENT = auth_headers()
OWNER = auth_headers(
    uid="uid-owner",
    username="owner",
    groups="admins",
    email="owner@example.com",
    name="Owner",
)
OTHER = auth_headers(
    uid="uid-other",
    username="other",
    groups="study-users",
    email="other@example.com",
    name="Other",
)
SHA = "a" * 64
UPLOAD_SHA = "d" * 64
WEB_URL = "https://example.com/math/question.pdf"
ROOT = Path(__file__).resolve().parents[2]
SECOND_OWNER = auth_headers(
    uid="uid-owner-2",
    username="owner2",
    groups="admins",
    email="owner2@example.com",
    name="Owner Two",
)


def _run(coro):
    return asyncio.run(coro)


def _error_code(response) -> str:
    return response.json()["error"]["code"]


def _source(number: int, *, revision: str = REVISION, **overrides) -> dict:
    payload = {
        "year": YEAR,
        "paper": PAPER,
        "number": number,
        "section": "single",
        "revision": revision,
        "repo_commit": "0" * 40,
        "license": "CC BY-SA 4.0",
    }
    payload.update(overrides)
    return payload


def _single(
    number: int = 1,
    *,
    key: str | None = None,
    revision: str = REVISION,
    text: str | None = None,
    warnings: list[str] | None = None,
    **source_overrides,
) -> dict:
    return {
        "source_key": f"gaokao-math:{YEAR}:{PAPER}:{key or f'q{number:02d}'}",
        "difficulty": 2,
        "stem": {
            "question_format": "single_choice",
            "title": f"合成单选 {number}",
            "text": text or f"已知 a=1，则 a+1=（\\quad）第 {number} 题",
            "options": [
                {"key": "A", "text": "\\(1\\)"},
                {"key": "B", "text": "\\(2\\)"},
                {"key": "C", "text": "\\(3\\)"},
                {"key": "D", "text": "\\(4\\)"},
            ],
            "blank_count": 0,
            "figures": [],
            "source": _source(number, revision=revision, **source_overrides),
            "scoring": {"max_score": 5, "rule_known": True, "strategy": "all_or_nothing"},
            "difficulty_status": "provided",
            "needs_review": True,
            "warnings": warnings or [],
        },
        "answer": {"kind": "single", "value": "B"},
        "explanation": {"text": "\\(a+1=2\\)"},
        "verification_status": "pending",
    }


def _ai_record(number: int = 1, **kwargs) -> dict:
    record = _single(number, **kwargs)
    record["stem"]["warnings"] = ["ai_candidate_pending"]
    return record


def _web_record(number: int = 5) -> dict:
    return _single(
        number,
        repo_commit=None,
        license="permission-granted",
        url=WEB_URL,
        file_sha256=SHA,
        permission_evidence="页面明确标注可转载并给出授权记录",
    )


def _unknown_record(number: int = 2) -> dict:
    record = _single(number)
    record["difficulty"] = None
    record["stem"]["scoring"] = {"max_score": None, "rule_known": False, "strategy": "all_or_nothing"}
    record["stem"]["difficulty_status"] = "unmapped"
    record["answer"] = None
    record["explanation"] = None
    return record


def _estimated_record(number: int = 3) -> dict:
    record = _single(number)
    record["stem"]["difficulty_status"] = "estimated"
    record["stem"]["difficulty_source"] = "按知识点和步骤数粗估"
    return record


def _draft_body(title: str, records: list[dict], *, origin: str = "manual", capture_ids=None) -> dict:
    return {
        "title": title,
        "revision": REVISION,
        "records": records,
        "capture_ids": capture_ids or [],
        "notes": "定向测试草稿",
        "origin": origin,
    }


def _create(client, headers, records, *, title="测试草稿", origin="manual", capture_ids=None):
    return client.post(
        f"{PATH}/drafts",
        json=_draft_body(title, records, origin=origin, capture_ids=capture_ids),
        headers=headers,
    )


def _preview(client, headers, draft_id):
    return client.post(f"{PATH}/drafts/{draft_id}/preview", headers=headers)


def _apply(client, headers, draft_id, version, token, revision=REVISION):
    return client.post(
        f"{PATH}/drafts/{draft_id}/apply",
        json={
            "expected_version": version,
            "preview_token": token,
            "confirm_revision": revision,
        },
        headers=headers,
    )


def _submit(client, headers, draft_id, version=1):
    return client.post(
        f"{PATH}/drafts/{draft_id}/submit",
        json={"expected_version": version},
        headers=headers,
    )


def _withdraw(client, headers, draft_id, version=1):
    return client.post(
        f"{PATH}/drafts/{draft_id}/withdraw",
        json={"expected_version": version},
        headers=headers,
    )


def _queue(client, headers):
    return client.get(f"{PATH}/submissions", headers=headers)


def _claim(client, headers, draft_id):
    return client.post(f"{PATH}/submissions/{draft_id}/claim", json={}, headers=headers)


def _upload_record(number: int = 6) -> dict:
    return _single(
        number,
        repo_commit=None,
        origin="upload",
        license="permission-granted",
        file="question.png",
        file_sha256=UPLOAD_SHA,
        permission_evidence="上传者确认拥有转载授权并保留聊天记录",
    )


def _user_id(uid: str) -> int:
    async def read():
        async with SessionLocal() as db:
            return (
                await db.execute(select(User).where(User.authentik_uid == uid))
            ).scalar_one().id

    return _run(read())


def _ensure_user(client, headers):
    response = client.get(f"{PATH}/drafts", headers=headers)
    assert response.status_code == 200


def _seed_capture(user_id: int, *, url: str = WEB_URL, sha: str = SHA) -> int:
    async def run():
        async with SessionLocal() as db:
            row = LibraryResource(
                user_id=user_id,
                kind="web_capture",
                title="抓取快照",
                status="ready",
                size_bytes=64,
                source_type="web_fetch",
                payload={
                    "version": 1,
                    "requested_url": url,
                    "final_url": url,
                    "sha256": sha,
                    "text": "capture text",
                    "content_b64": "",
                },
            )
            db.add(row)
            await db.commit()
            await db.refresh(row)
            return row.id

    return _run(run())


def _seed_upload_capture(
    user_id: int, *, filename: str = "question.png", sha: str = UPLOAD_SHA
) -> int:
    async def run():
        async with SessionLocal() as db:
            row = LibraryResource(
                user_id=user_id,
                kind="web_capture",
                title="上传文件",
                status="ready",
                size_bytes=64,
                source_type="upload",
                payload={
                    "version": 1,
                    "source_type": "upload",
                    "filename": filename,
                    "title": filename,
                    "sha256": sha,
                    "text": "upload capture text",
                    "content_b64": "",
                },
            )
            db.add(row)
            await db.commit()
            await db.refresh(row)
            return row.id

    return _run(run())


def _owned_resources(user_id: int, kind: str) -> list[LibraryResource]:
    async def read():
        async with SessionLocal() as db:
            return (
                await db.execute(
                    select(LibraryResource).where(
                        LibraryResource.user_id == user_id,
                        LibraryResource.kind == kind,
                    )
                )
            ).scalars().all()

    return _run(read())


def _seed_content(record: dict, *, created_by: int | None = None) -> int:
    validated = GaokaoQuestionRecord.model_validate(record)

    async def run():
        async with SessionLocal() as db:
            item = ContentItem(
                source_key=validated.source_key,
                subject=validated.subject,
                kind=validated.kind,
                source_type=validated.source_type,
                stem=validated.stem.model_dump(mode="json"),
                answer=(
                    validated.answer.model_dump(mode="json")
                    if validated.answer is not None
                    else None
                ),
                explanation=(
                    validated.explanation.model_dump(mode="json")
                    if validated.explanation is not None
                    else None
                ),
                difficulty=validated.difficulty if validated.difficulty is not None else 1,
                knowledge_point_ids=list(validated.knowledge_point_ids),
                verification_status=validated.verification_status,
                created_by=created_by,
            )
            db.add(item)
            await db.commit()
            await db.refresh(item)
            return item.id

    return _run(run())


def _seed_private_collision(user_id: int, source_key: str) -> int:
    async def run():
        async with SessionLocal() as db:
            item = ContentItem(
                source_key=source_key,
                subject="math",
                kind="exercise",
                source_type="bank",
                stem={"question_format": "daily_short_answer", "title": "私有题", "text": "1+1"},
                answer={"text": "2"},
                explanation={"text": "2"},
                verification_status="verified",
                created_by=user_id,
            )
            db.add(item)
            await db.commit()
            await db.refresh(item)
            return item.id

    return _run(run())


def _count_content(source_key: str) -> int:
    async def read():
        async with SessionLocal() as db:
            rows = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == source_key)
                )
            ).scalars().all()
            return len(rows)

    return _run(read())


def _content_row(source_key: str) -> ContentItem:
    async def read():
        async with SessionLocal() as db:
            return (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == source_key)
                )
            ).scalar_one()

    return _run(read())


def test_drafts_are_private_even_to_owner(client):
    response = _create(client, STUDENT, [_ai_record()], origin="ai_candidate")
    assert response.status_code == 201
    draft_id = response.json()["id"]

    assert client.get(f"{PATH}/drafts/{draft_id}", headers=STUDENT).status_code == 200
    assert client.get(f"{PATH}/drafts/{draft_id}", headers=OTHER).status_code == 404
    assert client.get(f"{PATH}/drafts/{draft_id}", headers=OWNER).status_code == 404
    assert client.get(f"{PATH}/drafts", headers=OTHER).json() == {"items": []}


def test_preview_is_readonly_and_student_cannot_apply(client):
    record = _ai_record()
    response = _create(client, STUDENT, [record], origin="ai_candidate")
    draft_id = response.json()["id"]

    preview = _preview(client, STUDENT, draft_id)
    assert preview.status_code == 200
    body = preview.json()
    assert body["valid"] is True
    assert body["dry_run"] is True
    assert body["summary"]["create"] == 1
    assert body["preview_token"]
    assert _count_content(record["source_key"]) == 0

    denied = _apply(client, STUDENT, draft_id, body["version"], body["preview_token"])
    assert denied.status_code == 403
    assert _error_code(denied) == "owner_required"
    assert _count_content(record["source_key"]) == 0


def test_invalid_batch_is_all_or_nothing(client):
    valid = _single(1, key="q01")
    bad = _single(2, key="q02")
    bad["answer"] = {"kind": "multiple", "values": ["A", "B"]}
    response = _create(client, OWNER, [valid, bad])
    draft_id = response.json()["id"]

    preview = _preview(client, OWNER, draft_id)
    body = preview.json()
    assert preview.status_code == 200
    assert body["valid"] is False
    assert body["preview_token"] is None
    assert body["summary"]["create"] == 1
    assert body["summary"]["invalid"] == 1
    assert any(issue["code"] == "answer_kind_does_not_match_question_format" for issue in body["issues"])
    assert _count_content(valid["source_key"]) == 0

    blocked = _apply(client, OWNER, draft_id, body["version"], "forged-token")
    assert blocked.status_code == 409
    assert _count_content(valid["source_key"]) == 0


def test_forged_verified_record_is_rejected(client):
    record = _single(1, key="q01")
    record["verification_status"] = "verified"
    record["verification_approved"] = True
    record["stem"]["needs_review"] = False
    record["stem"]["warnings"] = []
    response = _create(client, OWNER, [record])
    draft_id = response.json()["id"]

    body = _preview(client, OWNER, draft_id).json()
    assert body["valid"] is False
    codes = {issue["code"] for issue in body["issues"]}
    assert "verification_status_not_allowed" in codes
    assert "verification_approved_not_allowed" in codes
    assert "needs_review_required" in codes
    assert _count_content(record["source_key"]) == 0


def test_web_source_requires_owned_capture_and_permission_evidence(client):
    _ensure_user(client, STUDENT)
    student_id = _user_id("uid-student")
    capture_id = _seed_capture(student_id)
    record = _web_record()

    response = _create(
        client,
        STUDENT,
        [record],
        capture_ids=[capture_id],
    )
    assert response.status_code == 201
    draft_id = response.json()["id"]
    body = _preview(client, STUDENT, draft_id).json()
    assert body["valid"] is True
    assert body["summary"]["create"] == 1

    mismatched = copy.deepcopy(record)
    mismatched["stem"]["source"]["file_sha256"] = "b" * 64
    response = _create(client, STUDENT, [mismatched], capture_ids=[capture_id])
    body = _preview(client, STUDENT, response.json()["id"]).json()
    assert body["valid"] is False
    assert any(issue["code"] == "web_source_capture_mismatch" for issue in body["issues"])

    foreign = _create(client, STUDENT, [record], capture_ids=[999999])
    assert foreign.status_code == 404
    assert _error_code(foreign) == "intake_capture_not_found"


def test_capture_ids_are_bounded(client):
    too_many = _create(client, STUDENT, [_single()], capture_ids=list(range(1, 22)))
    assert too_many.status_code == 422
    too_large = _create(client, STUDENT, [_single()], capture_ids=[2_147_483_648])
    assert too_large.status_code == 422


def test_web_source_schema_requires_evidence_and_public_url():
    web = _web_record()
    validated = GaokaoQuestionRecord.model_validate(web)
    assert validated.stem.source.repo_commit is None
    assert validated.stem.source.permission_evidence

    missing = copy.deepcopy(web)
    missing["stem"]["source"].pop("permission_evidence")
    with pytest.raises(ValidationError):
        GaokaoQuestionRecord.model_validate(missing)

    private_url = copy.deepcopy(web)
    private_url["stem"]["source"]["url"] = "http://127.0.0.1/question.pdf"
    with pytest.raises(ValidationError):
        GaokaoQuestionRecord.model_validate(private_url)

    unknown_license = copy.deepcopy(web)
    unknown_license["stem"]["source"]["license"] = "unknown"
    with pytest.raises(ValidationError):
        GaokaoQuestionRecord.model_validate(unknown_license)


def test_old_git_record_roundtrip_keeps_repo_commit_only():
    path = ROOT / "data" / "seeds" / "math" / "gaokao" / "questions_20261123.jsonl"
    first = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    record = GaokaoQuestionRecord.model_validate(first)
    dumped = record.model_dump(mode="json")
    source = dumped["stem"]["source"]
    assert source["repo_commit"] == first["stem"]["source"]["repo_commit"]
    assert "permission_evidence" not in source
    assert "origin" not in source
    assert source["content_hash"] == first["stem"]["source"]["content_hash"]


def test_mismatched_answer_format_and_duplicate_source_key(client):
    bad = _single(1, key="q01")
    bad["answer"] = {"kind": "single", "value": "E"}
    response = _create(client, OWNER, [bad])
    body = _preview(client, OWNER, response.json()["id"]).json()
    assert body["valid"] is False
    assert body["summary"]["invalid"] == 1

    duplicate = _single(2, key="q02")
    response = _create(client, OWNER, [duplicate, copy.deepcopy(duplicate)])
    body = _preview(client, OWNER, response.json()["id"]).json()
    assert body["valid"] is False
    assert body["summary"]["total"] == 2
    assert body["summary"]["invalid"] == 1
    assert body["summary"]["create"] == 1
    assert any(issue["code"] == "duplicate_source_key" for issue in body["issues"])


def test_unknown_and_estimated_markers_are_reported(client):
    response = _create(client, OWNER, [_unknown_record(), _estimated_record()])
    draft_id = response.json()["id"]
    body = _preview(client, OWNER, draft_id).json()
    assert body["valid"] is True
    assert body["summary"]["unknown_answer"] == 1
    assert body["summary"]["unknown_score"] == 1
    assert body["summary"]["estimated_difficulty"] == 1
    assert body["summary"]["needs_review"] == 2


def test_apply_once_replays_receipt_and_keeps_version(client):
    record = _ai_record()
    response = _create(client, OWNER, [record], origin="ai_candidate")
    assert response.status_code == 201
    draft_id = response.json()["id"]
    body = _preview(client, OWNER, draft_id).json()
    assert body["valid"] is True
    create_diff = body["plan"][0]["diff"]
    assert {row["field"] for row in create_diff} >= {"source_key", "stem", "answer"}
    assert all(row["before"] is None for row in create_diff)

    receipt = _apply(client, OWNER, draft_id, body["version"], body["preview_token"])
    assert receipt.status_code == 200
    first = receipt.json()
    assert first["created"] == 1
    assert first["updated"] == 0
    assert first["skipped"] == 0
    assert first["source_keys"] == [record["source_key"]]
    assert _count_content(record["source_key"]) == 1

    row = _content_row(record["source_key"])
    assert row.verification_status == "pending"
    assert row.created_by is None
    assert row.stem["needs_review"] is True
    assert "ai_candidate_pending" in row.stem["warnings"]

    replay = _apply(client, OWNER, draft_id, body["version"], body["preview_token"])
    assert replay.status_code == 200
    assert replay.json() == first
    assert _count_content(record["source_key"]) == 1

    detail = client.get(f"{PATH}/drafts/{draft_id}", headers=OWNER).json()
    assert detail["status"] == "applied"
    assert detail["version"] == body["version"]
    assert detail["receipt"]["created"] == 1

    edited = client.patch(
        f"{PATH}/drafts/{draft_id}",
        json={"expected_version": body["version"], "title": "不能改"},
        headers=OWNER,
    )
    assert edited.status_code == 409
    assert _error_code(edited) == "intake_draft_applied"


def test_preview_version_rejects_stale_patch(client):
    response = _create(client, OWNER, [_single()])
    draft_id = response.json()["id"]
    stale = client.patch(
        f"{PATH}/drafts/{draft_id}",
        json={"expected_version": 99, "title": "过期"},
        headers=OWNER,
    )
    assert stale.status_code == 409
    assert _error_code(stale) == "intake_version_conflict"

    saved = client.patch(
        f"{PATH}/drafts/{draft_id}",
        json={"expected_version": 1, "title": "新标题"},
        headers=OWNER,
    )
    assert saved.status_code == 200
    assert saved.json()["version"] == 2
    assert saved.json()["preview"] is None


def test_target_change_after_preview_requires_repreview(client):
    record = _single(1, key="q01")
    response = _create(client, OWNER, [record])
    draft_id = response.json()["id"]
    body = _preview(client, OWNER, draft_id).json()
    assert body["valid"] is True

    _seed_content(record)
    stale = _apply(client, OWNER, draft_id, body["version"], body["preview_token"])
    assert stale.status_code == 409
    assert _error_code(stale) == "intake_preview_stale"

    fresh = _preview(client, OWNER, draft_id).json()
    assert fresh["valid"] is True
    assert fresh["summary"]["skip"] == 1
    applied = _apply(client, OWNER, draft_id, fresh["version"], fresh["preview_token"])
    assert applied.status_code == 200
    assert applied.json()["skipped"] == 1
    assert _count_content(record["source_key"]) == 1


def test_batch_rejection_writes_none(client):
    first = _single(1, key="q01")
    second = _single(2, key="q02")
    response = _create(client, OWNER, [first, second])
    draft_id = response.json()["id"]
    body = _preview(client, OWNER, draft_id).json()
    assert body["valid"] is True

    _seed_content(second)
    stale = _apply(client, OWNER, draft_id, body["version"], body["preview_token"])
    assert stale.status_code == 409
    assert _count_content(second["source_key"]) == 1
    assert _count_content(first["source_key"]) == 0


def test_private_collision_is_blocked(client):
    _ensure_user(client, STUDENT)
    student_id = _user_id("uid-student")
    record = _single(1, key="q01")
    _seed_private_collision(student_id, record["source_key"])

    response = _create(client, OWNER, [record])
    body = _preview(client, OWNER, response.json()["id"]).json()
    assert body["valid"] is False
    assert body["summary"]["conflict"] == 1
    assert any(issue["code"] == "target_is_private" for issue in body["issues"])


def test_source_provenance_drift_is_blocked(client):
    original = _single(1, key="q01")
    _seed_content(original)
    changed = _single(1, key="q01", text="完全不同的题面")

    response = _create(client, OWNER, [changed])
    body = _preview(client, OWNER, response.json()["id"]).json()
    assert body["valid"] is False
    assert body["summary"]["conflict"] == 1
    assert any(issue["code"] == "target_drift" for issue in body["issues"])


def test_same_revision_web_source_identity_drift_is_blocked(client):
    _ensure_user(client, OWNER)
    owner_id = _user_id("uid-owner")
    original = _web_record()
    _seed_capture(owner_id)
    _seed_content(original)

    changed = copy.deepcopy(original)
    changed_url = "https://example.com/math/other.pdf"
    changed_sha = "c" * 64
    changed["stem"]["source"]["url"] = changed_url
    changed["stem"]["source"]["file_sha256"] = changed_sha
    changed_capture = _seed_capture(owner_id, url=changed_url, sha=changed_sha)

    response = _create(client, OWNER, [changed], capture_ids=[changed_capture])
    body = _preview(client, OWNER, response.json()["id"]).json()
    assert body["valid"] is False
    assert body["summary"]["conflict"] == 1
    assert any(issue["code"] == "target_drift" for issue in body["issues"])


def test_ready_figure_is_blocked_for_new_records(client):
    record = _single(1, key="q01")
    record["stem"]["figures"] = [
        {"path": "/math/figures/2030/fixture/q01.svg", "status": "ready", "sha256": SHA}
    ]
    response = _create(client, OWNER, [record])
    body = _preview(client, OWNER, response.json()["id"]).json()
    assert body["valid"] is False
    assert any(issue["code"] == "figure_ready_not_allowed" for issue in body["issues"])


def test_storage_quota_is_checked_before_store(client, monkeypatch):
    from app.services import math_intake as intake_service

    monkeypatch.setattr(
        intake_service.storage_quota, "storage_limit_bytes", lambda plan: 10
    )
    response = _create(client, STUDENT, [_single()])
    assert response.status_code == 413
    assert _error_code(response) == "intake_storage_quota_exceeded"
    assert client.get(f"{PATH}/drafts", headers=STUDENT).json() == {"items": []}


def test_submit_queue_claim_owner_apply_explicit_workflow(client):
    _ensure_user(client, STUDENT)
    student_id = _user_id("uid-student")
    capture_id = _seed_capture(student_id)
    record = _web_record()
    created = _create(client, STUDENT, [record], capture_ids=[capture_id]).json()
    draft_id = created["id"]
    assert created["submitted_at"] is None
    assert created["review_draft_id"] is None

    assert _queue(client, OWNER).json() == {"items": []}
    assert client.get(f"{PATH}/drafts/{draft_id}", headers=OWNER).status_code == 404

    submitted = _submit(client, STUDENT, draft_id, created["version"])
    assert submitted.status_code == 200
    submitted_body = submitted.json()
    assert submitted_body["submitted_at"]
    assert submitted_body["review_draft_id"] is None

    queue = _queue(client, OWNER).json()["items"]
    assert len(queue) == 1
    item = queue[0]
    assert set(item) == {
        "id",
        "title",
        "record_count",
        "revision",
        "submitted_at",
        "review_draft_id",
        "submitter_label",
    }
    assert item["id"] == draft_id
    assert item["record_count"] == 1
    assert item["review_draft_id"] is None
    assert item["submitter_label"] == f"student-{student_id}"
    assert "@" not in item["submitter_label"]

    claimed = _claim(client, OWNER, draft_id)
    assert claimed.status_code == 200
    clone = claimed.json()
    clone_id = clone["id"]
    assert clone_id != draft_id
    assert clone["status"] == "draft"
    assert clone["submitted_at"] is None
    assert clone["review_draft_id"] is None
    assert clone["capture_ids"] != [capture_id]
    assert clone["records"][0]["source_key"] == record["source_key"]
    assert _count_content(record["source_key"]) == 0

    owner_id = _user_id("uid-owner")
    owner_captures = _owned_resources(owner_id, "web_capture")
    assert len(owner_captures) == 1
    assert owner_captures[0].id == clone["capture_ids"][0]
    assert owner_captures[0].source_type == "web_fetch"
    assert owner_captures[0].payload["sha256"] == SHA
    assert owner_captures[0].payload["final_url"] == WEB_URL

    source = client.get(f"{PATH}/drafts/{draft_id}", headers=STUDENT).json()
    assert source["submitted_at"] == submitted_body["submitted_at"]
    assert source["review_draft_id"] == clone_id
    assert source["capture_ids"] == [capture_id]
    assert client.get(f"{PATH}/drafts/{draft_id}", headers=OWNER).status_code == 404

    replay = _claim(client, OWNER, draft_id)
    assert replay.status_code == 200
    assert replay.json()["id"] == clone_id
    assert len(_owned_resources(owner_id, "web_capture")) == 1
    assert len(_owned_resources(owner_id, "math_bank_draft")) == 1

    other = _claim(client, SECOND_OWNER, draft_id)
    assert other.status_code == 409
    assert _error_code(other) == "intake_submission_claimed"

    report = _preview(client, OWNER, clone_id).json()
    assert report["valid"] is True
    applied = _apply(client, OWNER, clone_id, report["version"], report["preview_token"])
    assert applied.status_code == 200
    assert applied.json()["created"] == 1
    assert _count_content(record["source_key"]) == 1


def test_queue_and_claim_are_owner_only_and_submit_is_scoped(client):
    created = _create(client, STUDENT, [_web_record()]).json()
    draft_id = created["id"]
    assert _submit(client, STUDENT, draft_id, created["version"]).status_code == 200

    assert _queue(client, STUDENT).status_code == 403
    assert _error_code(_queue(client, STUDENT)) == "owner_required"
    assert _claim(client, STUDENT, draft_id).status_code == 403
    foreign = _submit(client, OTHER, draft_id, created["version"])
    assert foreign.status_code == 404
    assert _error_code(foreign) == "intake_draft_not_found"


def test_owner_cannot_claim_unsubmitted_draft(client):
    created = _create(client, STUDENT, [_web_record()]).json()
    response = _claim(client, OWNER, created["id"])
    assert response.status_code == 404
    assert _error_code(response) == "intake_submission_not_found"


def test_submitted_draft_is_frozen_until_withdraw(client):
    created = _create(client, STUDENT, [_web_record()]).json()
    draft_id = created["id"]
    assert _submit(client, STUDENT, draft_id, created["version"]).status_code == 200

    frozen = client.patch(
        f"{PATH}/drafts/{draft_id}",
        json={"expected_version": created["version"], "title": "冻结后不能改"},
        headers=STUDENT,
    )
    assert frozen.status_code == 409
    assert _error_code(frozen) == "intake_draft_submitted"

    withdrawn = _withdraw(client, STUDENT, draft_id, created["version"])
    assert withdrawn.status_code == 200
    assert withdrawn.json()["submitted_at"] is None
    assert withdrawn.json()["review_draft_id"] is None

    edited = client.patch(
        f"{PATH}/drafts/{draft_id}",
        json={"expected_version": created["version"], "title": "撤回后可改"},
        headers=STUDENT,
    )
    assert edited.status_code == 200
    assert edited.json()["version"] == created["version"] + 1

    resubmitted = _submit(client, STUDENT, draft_id, edited.json()["version"])
    assert resubmitted.status_code == 200
    claimed = _claim(client, OWNER, draft_id)
    assert claimed.status_code == 200

    blocked = _withdraw(client, STUDENT, draft_id, edited.json()["version"])
    assert blocked.status_code == 409
    assert _error_code(blocked) == "intake_draft_claimed"
    source = client.get(f"{PATH}/drafts/{draft_id}", headers=STUDENT).json()
    assert source["submitted_at"] is not None
    assert source["review_draft_id"] == claimed.json()["id"]


def test_claim_storage_failure_is_atomic(client, monkeypatch):
    _ensure_user(client, STUDENT)
    student_id = _user_id("uid-student")
    capture_id = _seed_capture(student_id)
    created = _create(client, STUDENT, [_web_record()], capture_ids=[capture_id]).json()
    draft_id = created["id"]
    assert _submit(client, STUDENT, draft_id, created["version"]).status_code == 200

    from app.services import math_intake as intake_service

    original_limit = intake_service.storage_quota.storage_limit_bytes
    monkeypatch.setattr(
        intake_service.storage_quota,
        "storage_limit_bytes",
        lambda plan: 1 if plan == "owner" else original_limit(plan),
    )
    failed = _claim(client, OWNER, draft_id)
    assert failed.status_code == 413
    assert _error_code(failed) == "intake_storage_quota_exceeded"

    owner_id = _user_id("uid-owner")
    assert _owned_resources(owner_id, "web_capture") == []
    assert _owned_resources(owner_id, "math_bank_draft") == []
    source = client.get(f"{PATH}/drafts/{draft_id}", headers=STUDENT).json()
    assert source["submitted_at"] is not None
    assert source["review_draft_id"] is None


def test_submit_requires_nonempty_records_but_allows_invalid_schema(client):
    empty = _create(client, STUDENT, []).json()
    rejected = _submit(client, STUDENT, empty["id"], empty["version"])
    assert rejected.status_code == 422
    assert _error_code(rejected) == "intake_submission_empty"

    invalid = _single()
    invalid["answer"] = {"kind": "multiple", "values": ["A", "B"]}
    created = _create(client, STUDENT, [invalid]).json()
    submitted = _submit(client, STUDENT, created["id"], created["version"])
    assert submitted.status_code == 200
    queue = _queue(client, OWNER).json()["items"]
    assert any(item["id"] == created["id"] for item in queue)
    claimed = _claim(client, OWNER, created["id"])
    assert claimed.status_code == 200
    assert _preview(client, OWNER, claimed.json()["id"]).json()["valid"] is False


def test_upload_origin_accepts_owned_upload_capture(client):
    _ensure_user(client, STUDENT)
    student_id = _user_id("uid-student")
    capture_id = _seed_upload_capture(student_id)
    record = _upload_record()
    created = _create(client, STUDENT, [record], capture_ids=[capture_id])
    assert created.status_code == 201
    draft_id = created.json()["id"]
    report = _preview(client, STUDENT, draft_id).json()
    assert report["valid"] is True

    assert _submit(client, STUDENT, draft_id, created.json()["version"]).status_code == 200
    claimed = _claim(client, OWNER, draft_id)
    assert claimed.status_code == 200
    clone = claimed.json()
    owner_id = _user_id("uid-owner")
    owner_captures = _owned_resources(owner_id, "web_capture")
    assert len(owner_captures) == 1
    assert owner_captures[0].source_type == "upload"
    assert owner_captures[0].payload["source_type"] == "upload"
    assert owner_captures[0].payload["filename"] == "question.png"
    assert owner_captures[0].payload["sha256"] == UPLOAD_SHA
    assert _preview(client, OWNER, clone["id"]).json()["valid"] is True


def test_upload_origin_rejects_web_capture_and_missing_rights(client):
    _ensure_user(client, STUDENT)
    student_id = _user_id("uid-student")
    web_capture_id = _seed_capture(student_id)
    created = _create(client, STUDENT, [_upload_record()], capture_ids=[web_capture_id])
    assert created.status_code == 201
    body = _preview(client, STUDENT, created.json()["id"]).json()
    assert body["valid"] is False
    assert any(issue["code"] == "upload_source_capture_mismatch" for issue in body["issues"])

    missing_evidence = copy.deepcopy(_upload_record())
    missing_evidence["stem"]["source"].pop("permission_evidence")
    with pytest.raises(ValidationError):
        GaokaoQuestionRecord.model_validate(missing_evidence)

    missing_file = copy.deepcopy(_upload_record())
    missing_file["stem"]["source"].pop("file")
    with pytest.raises(ValidationError):
        GaokaoQuestionRecord.model_validate(missing_file)

    conflicting_repo = copy.deepcopy(_single())
    conflicting_repo["stem"]["source"]["origin"] = "upload"
    with pytest.raises(ValidationError, match="repo_source_origin_conflict"):
        GaokaoQuestionRecord.model_validate(conflicting_repo)


def test_contract_endpoint_exposes_contract_and_rules(client):
    response = client.get(f"{PATH}/contract", headers=STUDENT)
    assert response.status_code == 200
    body = response.json()
    assert body["schema"]["properties"]["source_key"]
    assert isinstance(body["rules"], list) and body["rules"]
