import asyncio
import hashlib
import json

import httpx
from sqlalchemy import select

from app.ai import providers
from app.db.engine import SessionLocal
from app.models import ContentItem, LibraryResource, User
from app.models.ai import AiUsageLog
from app.services import web_fetch
from tests.conftest import auth_headers

PATH = "/api/v1/math/intake"
OWNER = auth_headers(uid="intake-owner", username="intake-owner", groups="admins")
OTHER = auth_headers(uid="intake-other", username="intake-other")


def _install_source(monkeypatch, body):
    async def resolve(host, port):
        return ["93.184.216.34"]

    calls = []

    def serve(request):
        calls.append(request)
        return httpx.Response(200, headers={"Content-Type": "text/html; charset=utf-8"}, content=body)

    monkeypatch.setattr(web_fetch, "_resolver", resolve)
    monkeypatch.setattr(web_fetch, "_transport", httpx.MockTransport(serve))
    return calls


def test_capture_api_private_download_paging_and_library_cleanup(client, monkeypatch):
    body = ("<html><title>合成来源</title><p>" + "原文" * 15000 + "</p></html>").encode()
    calls = _install_source(monkeypatch, body)
    response = client.post(f"{PATH}/fetch", headers=OWNER, json={"url": "https://example.com/paper"})
    assert response.status_code == 200, response.text
    capture = response.json()
    assert capture["text_length"] == 30000
    assert capture["next_offset"] == 20000
    assert len(calls) == 1 and calls[0].headers["Host"] == "example.com"
    assert calls[0].url.host == "93.184.216.34"
    assert client.get(f"{PATH}/captures/{capture['id']}", headers=OTHER).status_code == 404
    assert client.get(f"{PATH}/captures/{capture['id']}/download", headers=OTHER).status_code == 404
    page = client.get(f"{PATH}/captures/{capture['id']}?offset=20000&limit=10000", headers=OWNER).json()
    assert len(page["text"]) == 10000 and page["next_offset"] is None
    download = client.get(capture["download_url"], headers=OWNER)
    assert download.content == body
    assert download.headers["Content-Disposition"].startswith("attachment;")
    assert download.headers["X-Content-Type-Options"] == "nosniff"
    assert "sandbox" in download.headers["Content-Security-Policy"]
    assert client.get(f"{PATH}/captures", headers=OTHER).json() == {"items": []}
    library = client.get("/api/v1/me/library?kind=web_capture", headers=OWNER)
    assert library.status_code == 200
    entry = library.json()["items"][0]
    assert entry["href"] == f"/math/bank/intake?captureId={capture['id']}"
    detail = client.get(f"/api/v1/me/library/web_capture:{capture['id']}", headers=OWNER).json()
    assert detail["payload"] is None and "content_b64" not in json.dumps(detail)
    draft = client.post(f"{PATH}/drafts", headers=OWNER, json={
        "title": "空白合成草稿", "revision": "20301128120000", "records": [],
        "capture_ids": [capture["id"]], "origin": "manual",
    })
    assert draft.status_code == 201, draft.text
    assert client.delete(f"/api/v1/me/library/web_capture:{capture['id']}", headers=OWNER).status_code == 409
    assert client.delete(f"/api/v1/me/library/math_bank_draft:{draft.json()['id']}", headers=OWNER).status_code == 204
    assert client.delete(f"/api/v1/me/library/web_capture:{capture['id']}", headers=OWNER).status_code == 204
    assert client.get(f"{PATH}/captures/{capture['id']}", headers=OWNER).status_code == 404


def test_extract_via_billed_gateway_then_explicit_apply_and_answer_hiding(client, monkeypatch):
    body = b"<html><title>Self authored fixture</title><p>1. a=1, a+1=? A 1 B 2 C 3 D 4. Answer B.</p></html>"
    _install_source(monkeypatch, body)
    capture = client.post(f"{PATH}/fetch", headers=OWNER, json={"url": "https://example.com/fixture"}).json()
    model_calls = []

    async def completion(payload, invocation=None):
        model_calls.append(payload)
        record = {
            "stem": {
                "question_format": "single_choice", "title": "合成题", "text": "a=1，a+1=？",
                "source": {"number": 1}, "options": [
                    {"key": key, "text": text} for key, text in zip("ABCD", ["1", "2", "3", "4"])
                ],
            },
            "answer": {"kind": "single", "value": "B"},
            "explanation": {"text": "a+1=2。"},
        }
        return {"choices": [{"message": {"content": json.dumps({
            "questions": [{"capture_id": capture["id"], "record": record}], "notes": "原文转写",
        }, ensure_ascii=False)}}], "usage": {"prompt_tokens": 100, "completion_tokens": 50}}

    monkeypatch.setattr(providers, "chat_completion", completion)
    extract_body = {
        "capture_ids": [capture["id"]], "title": "合成候选", "revision": "20301128120001",
        "year": 2030, "paper": "fixture-intake", "query": "转写这道合成题",
        "license": "permission-granted", "permission_evidence": "本测试自行创作，允许使用",
    }
    extracted = client.post(f"{PATH}/extract", headers=OWNER, json=extract_body)
    assert extracted.status_code == 200, extracted.text
    draft = extracted.json()
    replay = client.post(f"{PATH}/extract", headers=OWNER, json=extract_body)
    assert replay.status_code == 200 and replay.json() == draft
    assert draft["status"] == "draft" and len(draft["records"]) == 1
    record = draft["records"][0]
    assert record["stem"]["source"]["file_sha256"] == hashlib.sha256(body).hexdigest()
    assert record["stem"]["needs_review"] is True and record["verification_status"] == "pending"
    assert len(model_calls) == 1 and "stream" not in model_calls[0]

    async def row_counts():
        async with SessionLocal() as db:
            logs = list((await db.scalars(select(AiUsageLog))).all())
            assert len(logs) == 1 and logs[0].status == "success"
            return list((await db.scalars(select(ContentItem))).all())

    assert asyncio.run(row_counts()) == []
    preview = client.post(f"{PATH}/drafts/{draft['id']}/preview", headers=OWNER).json()
    assert preview["valid"] is True, preview
    assert preview["summary"]["create"] == 1
    receipt = client.post(f"{PATH}/drafts/{draft['id']}/apply", headers=OWNER, json={
        "expected_version": preview["version"], "preview_token": preview["preview_token"],
        "confirm_revision": preview["revision"],
    })
    assert receipt.status_code == 200, receipt.text
    assert receipt.json()["created"] == 1
    key = record["source_key"]
    question = client.get(f"/api/v1/math/bank/questions/{key}", headers=OTHER).json()
    assert "answer" not in question and "explanation" not in question
    assert "DxAThing" not in question["attribution"]
    assert "https://example.com/fixture" in question["attribution"]


def test_extract_unknown_capture_and_failed_download_are_sanitized(client, monkeypatch):
    client.get(f"{PATH}/drafts", headers=OWNER)
    response = client.post(f"{PATH}/extract", headers=OWNER, json={
        "capture_ids": [999], "title": "缺来源", "revision": "20301128120002",
        "year": 2030, "paper": "fixture", "query": "整理",
    })
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "WEB_CAPTURE_NOT_FOUND"
    blocked = client.post(f"{PATH}/fetch", headers=OWNER, json={"url": "http://127.0.0.1/"})
    assert blocked.status_code == 422
    assert "127.0.0.1" not in blocked.text


def test_uploaded_text_is_downloadable_and_foreign_account_cannot_ocr(client):
    response = client.post(f"{PATH}/uploads", headers=OWNER, files={
        "file": ("fixture.txt", b"1. a=1, a+1=?", "text/plain"),
    })
    assert response.status_code == 200, response.text
    capture = response.json()
    assert capture["url"] is None and capture["extraction_status"] == "ready"
    assert client.post(f"{PATH}/captures/{capture['id']}/ocr", headers=OTHER).status_code == 404
    assert client.post(f"{PATH}/captures/{capture['id']}/ocr", headers=OWNER).status_code == 200


def test_upload_size_error_uses_shared_error_envelope(client, monkeypatch):
    from app.core import storage_quota
    monkeypatch.setattr(storage_quota, "max_upload_bytes", lambda plan: 4)
    response = client.post(f"{PATH}/uploads", headers=OWNER, files={
        "file": ("too-large.txt", b"12345", "text/plain"),
    })
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "WEB_CAPTURE_TOO_LARGE"
    assert client.get(f"{PATH}/captures", headers=OWNER).json()["items"] == []


def test_capture_ocr_reuses_existing_engine_and_cached_text(client, monkeypatch):
    from app.routers import math_intake_support

    png = bytes.fromhex("89504e470d0a1a0a") + b"synthetic-image"
    uploaded = client.post(f"{PATH}/uploads", headers=OWNER, files={
        "file": ("fixture.png", png, "image/png"),
    })
    assert uploaded.status_code == 200, uploaded.text
    capture = uploaded.json()
    assert capture["extraction_status"] == "needs_ocr"
    calls = []

    async def recognize(db, principal, content, mime, request_id):
        calls.append((principal.user_id, content, mime))
        return {"text": "合成识别题干", "engine": "fixture", "units": 2}

    monkeypatch.setattr(math_intake_support, "recognize", recognize)
    first = client.post(f"{PATH}/captures/{capture['id']}/ocr", headers=OWNER)
    assert first.status_code == 200, first.text
    assert first.json()["text"] == "合成识别题干"
    assert first.json()["extraction_status"] == "ready"
    assert client.post(f"{PATH}/captures/{capture['id']}/ocr", headers=OWNER).status_code == 200
    assert len(calls) == 1


def test_failed_ocr_returns_real_error_code_and_keeps_source(client, monkeypatch):
    from app.ai.ocr import OcrError
    from app.routers import math_intake_support

    uploaded = client.post(f"{PATH}/uploads", headers=OWNER, files={
        "file": ("fixture.png", bytes.fromhex("89504e470d0a1a0a") + b"synthetic-image", "image/png"),
    })
    assert uploaded.status_code == 200
    capture = uploaded.json()

    async def reject(*args):
        raise OcrError("AI_QUOTA_EXCEEDED", "synthetic upstream message", 429)

    monkeypatch.setattr(math_intake_support, "recognize", reject)
    failed = client.post(f"{PATH}/captures/{capture['id']}/ocr", headers=OWNER)
    assert failed.status_code == 429
    assert failed.json()["error"]["code"] == "AI_QUOTA_EXCEEDED"
    assert "synthetic upstream message" not in failed.text
    remaining = client.get(f"{PATH}/captures/{capture['id']}", headers=OWNER).json()
    assert remaining["extraction_status"] == "needs_ocr" and remaining["text"] == ""


def test_upload_fixture_can_be_reviewed_without_inventing_url(client, monkeypatch):
    uploaded = client.post(f"{PATH}/uploads", headers=OWNER, files={
        "file": ("original-fixture.txt", b"Self-authored: 1+1=2.", "text/plain"),
    })
    assert uploaded.status_code == 200
    capture = uploaded.json()

    async def completion(payload, invocation=None):
        return {"choices": [{"message": {"content": json.dumps({
            "questions": [{"capture_id": capture["id"], "record": {
                "stem": {"question_format": "fill_blank", "title": "自编合成题", "text": "1+1=____",
                         "blank_count": 1, "source": {"number": 2}},
                "answer": {"kind": "fill", "blanks": [["2"]]}, "explanation": {"text": "加法。"},
            }}], "notes": "从上传文件提取",
        }, ensure_ascii=False)}}], "usage": {"prompt_tokens": 50, "completion_tokens": 30}}

    monkeypatch.setattr(providers, "chat_completion", completion)
    response = client.post(f"{PATH}/extract", headers=OWNER, json={
        "capture_ids": [capture["id"]], "title": "自编上传候选", "revision": "20301128120003",
        "year": 2030, "paper": "fixture-upload", "license": "permission-granted",
        "permission_evidence": "本人创作并授权用于题库",
    })
    assert response.status_code == 200, response.text
    draft = response.json()
    source = draft["records"][0]["stem"]["source"]
    assert source["origin"] == "upload" and not source.get("url")
    assert source["file"] == "original-fixture.txt"
    preview = client.post(f"{PATH}/drafts/{draft['id']}/preview", headers=OWNER)
    assert preview.status_code == 200 and preview.json()["valid"] is True, preview.text
    submitted = client.post(f"{PATH}/drafts/{draft['id']}/submit", headers=OWNER,
                            json={"expected_version": draft["version"]})
    assert submitted.status_code == 200
    assert client.delete(f"/api/v1/me/library/math_bank_draft:{draft['id']}", headers=OWNER).status_code == 409
    assert client.delete(f"/api/v1/me/library/web_capture:{capture['id']}", headers=OWNER).status_code == 409
