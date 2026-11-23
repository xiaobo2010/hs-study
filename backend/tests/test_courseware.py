from __future__ import annotations

import asyncio
import io
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.ai import providers, quota, registry
from app.core.config import settings
from app.db.engine import SessionLocal
from app.models.ai import AiUsageLog
from app.models.library import Courseware, LibraryResource
from app.models.user import User
from app.services import courseware as courseware_service
from app.services.courseware import CoursewareError
from tests import _resource_app  # noqa: F401
from tests.conftest import auth_headers

API = "/api/v1/courseware"
LIBRARY_API = "/api/v1/me/library"
STUDENT = auth_headers()
OTHER = auth_headers(uid="uid-courseware-other", username="courseware-other")

FODP = """<?xml version="1.0" encoding="UTF-8"?>
<office:document xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"
 office:version="1.2" office:mimetype="application/vnd.oasis.opendocument.presentation">
 <office:body><office:presentation>
  <draw:page draw:name="Slide1">
   <draw:frame svg:width="24cm" svg:height="3cm" svg:x="2cm" svg:y="3cm">
    <draw:text-box><text:p>Photosynthesis Overview</text:p></draw:text-box>
   </draw:frame>
   <draw:frame svg:width="24cm" svg:height="8cm" svg:x="2cm" svg:y="7cm">
    <draw:text-box><text:p>Plants use sunlight, water and carbon dioxide to make glucose and oxygen.</text:p></draw:text-box>
   </draw:frame>
  </draw:page>
  <draw:page draw:name="Slide2">
   <draw:frame svg:width="24cm" svg:height="3cm" svg:x="2cm" svg:y="3cm">
    <draw:text-box><text:p>Chlorophyll</text:p></draw:text-box>
   </draw:frame>
   <draw:frame svg:width="24cm" svg:height="8cm" svg:x="2cm" svg:y="7cm">
    <draw:text-box><text:p>Chlorophyll absorbs light energy in the chloroplast.</text:p></draw:text-box>
   </draw:frame>
  </draw:page>
 </office:presentation></office:body>
</office:document>
"""


@pytest.fixture(scope="module")
def pptx_bytes(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    if shutil.which("soffice") is None:
        pytest.skip("libreoffice is required for the real pptx fixture")
    if not courseware_service.sandbox_available():
        pytest.skip("bubblewrap sandbox is unavailable")
    root = tmp_path_factory.mktemp("courseware-fixture")
    source = root / "slides.fodp"
    source.write_text(FODP, encoding="utf-8")
    profile = root / "profile"
    profile.mkdir()
    result = subprocess.run(
        [
            "soffice",
            "--headless",
            "--norestore",
            f"-env:UserInstallation={profile.as_uri()}",
            "--convert-to",
            "pptx",
            "--outdir",
            str(root),
            str(source),
        ],
        capture_output=True,
        timeout=90,
        check=False,
    )
    if result.returncode != 0:
        pytest.fail(result.stderr.decode("utf-8", "replace"))
    target = root / "slides.pptx"
    assert target.is_file()
    return target.read_bytes()


@pytest.fixture(scope="module")
def ppt_bytes(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    if shutil.which("soffice") is None:
        pytest.skip("libreoffice is required for the real ppt fixture")
    if not courseware_service.sandbox_available():
        pytest.skip("bubblewrap sandbox is unavailable")
    root = tmp_path_factory.mktemp("courseware-legacy-fixture")
    source = root / "legacy.fodp"
    source.write_text(FODP, encoding="utf-8")
    profile = root / "profile"
    profile.mkdir()
    result = subprocess.run(
        [
            "soffice",
            "--headless",
            "--norestore",
            f"-env:UserInstallation={profile.as_uri()}",
            "--convert-to",
            "ppt",
            "--outdir",
            str(root),
            str(source),
        ],
        capture_output=True,
        timeout=90,
        check=False,
    )
    if result.returncode != 0:
        pytest.fail(result.stderr.decode("utf-8", "replace"))
    target = root / "legacy.ppt"
    assert target.is_file()
    return target.read_bytes()


def _system_python_pptx() -> str | None:
    for candidate in ("/usr/bin/python3", "python3"):
        try:
            result = subprocess.run(
                [candidate, "-c", "import pptx"],
                capture_output=True,
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            return candidate
    return None


@pytest.fixture(scope="module")
def printer_pptx_bytes(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    python = _system_python_pptx()
    if python is None:
        pytest.skip("system python-pptx is unavailable")
    if not courseware_service.sandbox_available():
        pytest.skip("bubblewrap sandbox is unavailable")
    root = tmp_path_factory.mktemp("printer-settings-fixture")
    target = root / "printer-settings.pptx"
    script = (
        "import sys\n"
        "from pptx import Presentation\n"
        "prs = Presentation()\n"
        "slide = prs.slides.add_slide(prs.slide_layouts[1])\n"
        "slide.shapes.title.text = 'Printer Settings Fixture'\n"
        "slide.placeholders[1].text = 'A legal PPTX with printer settings.'\n"
        "prs.save(sys.argv[1])\n"
    )
    result = subprocess.run(
        [python, "-c", script, str(target)],
        capture_output=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        pytest.fail(result.stderr.decode("utf-8", "replace"))
    assert target.is_file()
    return target.read_bytes()


def _run(coro):
    return asyncio.run(coro)


def _upload(client, content: bytes, name: str, mime: str, title: str | None = None, headers=STUDENT):
    data = {"title": title} if title else None
    return client.post(API, headers=headers, files={"file": (name, content, mime)}, data=data)


def _count_library(user_id: int) -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return int(
                await db.scalar(
                    select(func.count())
                    .select_from(LibraryResource)
                    .where(LibraryResource.user_id == user_id)
                )
                or 0
            )

    return _run(run())


def _user_id(uid: str = "uid-student") -> int:
    async def run() -> int:
        async with SessionLocal() as db:
            return (
                await db.execute(select(User.id).where(User.authentik_uid == uid))
            ).scalar_one()

    return _run(run())


def _stored_courseware(token: str):
    async def run():
        async with SessionLocal() as db:
            resource = await db.scalar(
                select(LibraryResource).where(
                    LibraryResource.id == int(token.split(":")[1]),
                    LibraryResource.kind == "courseware",
                )
            )
            if resource is None:
                return None
            return (
                await db.execute(
                    select(Courseware.original_bytes, Courseware.pages).where(
                        Courseware.resource_id == resource.id
                    )
                )
            ).one()

    return _run(run())


def _zip(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _minimal_pptx(extra: dict[str, bytes] | None = None, rels: bytes | None = None) -> bytes:
    entries = {
        "[Content_Types].xml": b"<Types/>",
        "ppt/presentation.xml": b"<Presentation/>",
        "ppt/_rels/presentation.xml.rels": rels
        or b'<Relationships><Relationship Id="rId1" Type="slide" Target="slides/slide1.xml"/></Relationships>',
    }
    entries.update(extra or {})
    return _zip(entries)


def test_html_courseware_is_sanitized_and_readable(client):
    html = (
        "<html><head><title>危险标题</title><style>body{background:url(https://evil/style)}</style>"
        "<script>alert(1)</script></head><body>"
        "<h1>安全正文</h1><form><input name='x'><p>表单内容</p></form>"
        "<img src='https://evil/x.png'><a href='https://evil/a'>链接</a>"
        "<p>光合作用需要阳光。</p></body></html>"
    ).encode("utf-8")
    response = _upload(client, html, "lesson.html", "text/html", "安全课件")
    assert response.status_code == 201, response.text
    meta = response.json()["courseware"]
    assert meta["status"] == "ready"
    assert meta["pageCount"] == 1
    assert meta["sourceType"] == "html"

    page = client.get(f"{API}/{meta['id']}/pages/1", headers=STUDENT)
    assert page.status_code == 200
    body = page.json()
    assert "安全正文" in body["text"]
    assert "光合作用需要阳光" in body["text"]
    assert "表单内容" not in body["text"]
    assert "<script" not in body["html"]
    assert "<form" not in body["html"]
    assert "https://evil" not in body["html"]
    assert "javascript:" not in body["html"]
    assert "<h1>安全正文</h1>" in body["html"]
    assert "<a>链接</a>" in body["html"]

    stored = _stored_courseware(meta["id"])
    assert stored is not None
    assert stored[0] == html
    assert stored[1][0]["text"]


def test_pptx_conversion_produces_pages_with_data_images_and_text(client, pptx_bytes: bytes):
    response = _upload(
        client,
        pptx_bytes,
        "photosynthesis.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "光合作用课件",
    )
    assert response.status_code == 201, response.text
    meta = response.json()["courseware"]
    assert meta["status"] == "ready"
    assert meta["pageCount"] == 2
    assert meta["sourceType"] == "pptx"
    assert meta["convertedBytes"] > 0
    assert meta["sizeBytes"] > len(pptx_bytes)

    first = client.get(f"{API}/{meta['id']}/pages/1", headers=STUDENT).json()
    assert "Photosynthesis" in first["text"]
    assert "sunlight" in first["text"]
    assert "data:image/jpeg;base64," in first["html"]

    second = client.get(f"{API}/{meta['id']}/pages/2", headers=STUDENT).json()
    assert "Chlorophyll" in second["text"]

    missing = client.get(f"{API}/{meta['id']}/pages/3", headers=STUDENT)
    assert missing.status_code == 404

    listed = client.get(LIBRARY_API, headers=STUDENT).json()
    item = next(item for item in listed["items"] if item["id"] == meta["id"])
    assert item["kind"] == "courseware"
    assert item["deletable"] is True
    assert listed["storage"]["library"]["bytes"] == meta["sizeBytes"]

    detail = client.get(f"{LIBRARY_API}/{meta['id']}", headers=STUDENT).json()
    assert detail["courseware"]["pageCount"] == 2
    assert len(detail["pages"]) == 2

    stored = _stored_courseware(meta["id"])
    assert stored is not None
    assert stored[0] == pptx_bytes


def test_courseware_is_isolated_between_users(client):
    html = b"<html><body><p>private courseware</p></body></html>"
    meta = _upload(client, html, "private.html", "text/html").json()["courseware"]
    assert client.get(f"{API}/{meta['id']}", headers=OTHER).status_code == 404
    assert client.get(f"{API}/{meta['id']}/pages/1", headers=OTHER).status_code == 404
    assert client.post(
        f"{API}/{meta['id']}/ask", headers=OTHER, json={"question": "这是什么", "page": 1}
    ).status_code == 404
    assert client.get(LIBRARY_API, headers=OTHER).json()["items"] == []


def test_pptx_macro_and_external_relations_are_rejected(client):
    macro = _minimal_pptx({"ppt/vbaProject.bin": b"macro"})
    response = _upload(
        client,
        macro,
        "macro.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "courseware_unsafe_archive"

    external = _minimal_pptx(
        rels=b'<Relationships><Relationship Id="rId1" Target="https://evil/x" TargetMode="External"/></Relationships>'
    )
    response = _upload(
        client,
        external,
        "external.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "courseware_external_resource"


def test_pptx_zip_bomb_is_rejected(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(courseware_service, "MAX_ZIP_UNCOMPRESSED_BYTES", 8)
    payload = _minimal_pptx()
    response = _upload(
        client,
        payload,
        "bomb.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "courseware_archive_too_large"


def test_conversion_failure_and_timeout_leave_no_rows(client, monkeypatch: pytest.MonkeyPatch):
    def fail(*args, **kwargs):
        raise CoursewareError("courseware_conversion_failed", "boom")

    monkeypatch.setattr(courseware_service, "convert_courseware", fail)
    response = _upload(client, b"<html>bad</html>", "bad.html", "text/html")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "courseware_conversion_failed"
    assert _count_library(_user_id()) == 0

    def slow(*args, **kwargs):
        import time

        time.sleep(0.2)
        return {"source_type": "html", "pages": [], "page_count": 0, "converted_bytes": 0}

    monkeypatch.setattr(courseware_service, "convert_courseware", slow)
    monkeypatch.setattr(courseware_service, "CONVERSION_TIMEOUT_S", -4.99)
    response = _upload(client, b"<html>slow</html>", "slow.html", "text/html")
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "courseware_timeout"


def test_courseware_upload_blocked_by_storage_quota(client, monkeypatch: pytest.MonkeyPatch):
    assert client.get(LIBRARY_API, headers=STUDENT).status_code == 200
    monkeypatch.setattr(settings, "storage_mb_free", 0)
    response = _upload(client, b"<html>x</html>", "x.html", "text/html")
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "storage_quota_exceeded"


def _ask_body(client, token: str, **overrides):
    body = {"question": "这一页讲了什么？", "page": 1}
    body.update(overrides)
    return client.post(f"{API}/{token}/ask", headers=STUDENT, json=body)


def test_ask_uses_current_page_and_filters_invalid_quotes(client, monkeypatch: pytest.MonkeyPatch):
    html = "<html><body><h1>光合作用</h1><p>光合作用需要阳光。叶绿体吸收光能。</p></body></html>".encode()
    meta = _upload(client, html, "ask.html", "text/html", "问答课件").json()["courseware"]
    calls: list[dict] = []

    answer = {
        "answer": "这一页说明光合作用需要阳光。",
        "references": [
            {"page": 1, "quote": "光合作用需要阳光"},
            {"page": 1, "quote": "不存在的引用"},
            {"page": 2, "quote": "叶绿体吸收光能"},
        ],
        "blackboard": {
            "title": "光合作用",
            "steps": [{"heading": "条件", "body": "需要阳光。"}],
            "pointers": [{"page": 1, "quote": "叶绿体吸收光能"}],
        },
    }

    async def fake_completion(payload):
        calls.append(payload)
        content = payload["messages"][1]["content"]
        assert "光合作用需要阳光" in content
        assert "这一页讲了什么" in content
        assert "选中的原文" in content
        return {
            "choices": [{"message": {"content": json.dumps(answer, ensure_ascii=False)}}],
            "usage": {"prompt_tokens": 800, "completion_tokens": 700, "total_tokens": 1500},
        }

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    response = _ask_body(client, meta["id"], selected_text="光合作用需要阳光")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer"] == "这一页说明光合作用需要阳光。"
    assert [item["quote"] for item in body["references"]] == ["光合作用需要阳光"]
    assert [item["quote"] for item in body["blackboard"]["pointers"]] == ["叶绿体吸收光能"]
    assert len(calls) == 1

    async def logs():
        async with SessionLocal() as db:
            rows = (await db.scalars(select(AiUsageLog))).all()
            return rows

    rows = _run(logs())
    assert len(rows) == 1 and rows[0].status == "success"
    snap = client.get("/api/v1/ai/quota", headers=STUDENT).json()
    assert snap["fuel"]["used"] >= 1


def test_ask_rejects_selected_text_not_from_page(client):
    html = "<html><body><p>真实页面文字</p></body></html>".encode()
    meta = _upload(client, html, "select.html", "text/html").json()["courseware"]
    response = _ask_body(client, meta["id"], selected_text="伪造的选文")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "courseware_selected_text_invalid"


def test_ask_idempotent_replay_survives_quota_exhaustion(client, monkeypatch: pytest.MonkeyPatch):
    html = "<html><body><p>可重放页面</p></body></html>".encode()
    meta = _upload(client, html, "idem.html", "text/html").json()["courseware"]
    calls = 0

    async def fake_completion(payload):
        nonlocal calls
        calls += 1
        answer = {
            "answer": "重放回答",
            "references": [],
            "blackboard": {"title": "标题", "steps": [], "pointers": []},
        }
        return {"choices": [{"message": {"content": json.dumps(answer, ensure_ascii=False)}}]}

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    headers = dict(STUDENT)
    headers["Idempotency-Key"] = "ask-idem-1"
    body = {"question": "重放吗", "page": 1}
    first = client.post(f"{API}/{meta['id']}/ask", headers=headers, json=body)
    assert first.status_code == 200, first.text
    assert calls == 1

    async def deny(*args, **kwargs):
        return False, 0, 0

    monkeypatch.setattr(quota, "peek", deny)
    second = client.post(f"{API}/{meta['id']}/ask", headers=headers, json=body)
    assert second.status_code == 200
    assert second.json() == first.json()
    assert calls == 1


def test_ask_respects_model_plan_gate(client, monkeypatch: pytest.MonkeyPatch):
    html = "<html><body><p>门槛页面</p></body></html>".encode()
    meta = _upload(client, html, "gate.html", "text/html").json()["courseware"]

    async def premium_only(db, name):
        return "premium"

    monkeypatch.setattr(registry, "model_min_plan", premium_only)
    response = _ask_body(client, meta["id"])
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "plan_required"


def test_ask_bad_json_returns_502(client, monkeypatch: pytest.MonkeyPatch):
    html = "<html><body><p>坏答案页面</p></body></html>".encode()
    meta = _upload(client, html, "bad-answer.html", "text/html").json()["courseware"]

    async def fake_completion(payload):
        return {"choices": [{"message": {"content": "不是 JSON"}}]}

    monkeypatch.setattr(providers, "chat_completion", fake_completion)
    response = _ask_body(client, meta["id"])
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "courseware_answer_invalid"


def test_html_head_void_elements_do_not_swallow_body(client):
    html = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<link rel='stylesheet' href='https://evil/x.css'><title>课程标题</title>"
        "<style>body{background:url(https://evil/bg)}</style></head><body>"
        "<h1>正文标题</h1><p>正文内容不能消失。</p>"
        "<img src='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2lS8AAAAASUVORK5CYII='>"
        "<script>alert(1)</script><a href='https://evil/a'>外链文字</a></body></html>"
    ).encode("utf-8")
    response = _upload(client, html, "full.html", "text/html", "完整页面")
    assert response.status_code == 201, response.text
    meta = response.json()["courseware"]
    page = client.get(f"{API}/{meta['id']}/pages/1", headers=STUDENT).json()
    assert "正文标题" in page["text"]
    assert "正文内容不能消失" in page["text"]
    assert "课程标题" not in page["text"]
    assert "data:image/png;base64," in page["html"]
    assert "<h1>正文标题</h1>" in page["html"]
    assert "https://evil" not in page["html"]
    assert "<meta" not in page["html"]
    assert "<link" not in page["html"]
    assert "<title" not in page["html"]
    assert "<style" not in page["html"]


def test_legacy_ppt_real_conversion(client, ppt_bytes: bytes):
    response = _upload(client, ppt_bytes, "legacy.ppt", "application/vnd.ms-powerpoint", "旧版 PPT")
    assert response.status_code == 201, response.text
    meta = response.json()["courseware"]
    assert meta["status"] == "ready"
    assert meta["sourceType"] == "ppt"
    assert meta["pageCount"] == 2
    page = client.get(f"{API}/{meta['id']}/pages/1", headers=STUDENT).json()
    assert "Photosynthesis" in page["text"]
    assert "data:image/jpeg;base64," in page["html"]


def test_legacy_ppt_unsafe_markers_rejected(client):
    macro = b"\xd0\xcf\x11\xe0" + b"....VBA...." + b"payload"
    response = _upload(client, macro, "macro.ppt", "application/vnd.ms-powerpoint")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "courseware_unsafe_archive"

    external = b"\xd0\xcf\x11\xe0" + b"....http://evil/x...."
    response = _upload(client, external, "link.ppt", "application/vnd.ms-powerpoint")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "courseware_external_resource"


def test_pptx_relationships_single_quotes_and_entities_rejected(client):
    single = _minimal_pptx(
        rels=b"<Relationships><Relationship Id='rId1' Target='https://evil/x' TargetMode='External'/></Relationships>"
    )
    response = _upload(
        client,
        single,
        "single.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "courseware_external_resource"

    entity_mode = _minimal_pptx(
        rels=b'<Relationships><Relationship Id="rId1" Target="ppt/slides/slide1.xml" TargetMode="Extern&#x61;l"/></Relationships>'
    )
    response = _upload(
        client,
        entity_mode,
        "entity-mode.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "courseware_external_resource"

    entity_target = _minimal_pptx(
        rels=b'<Relationships><Relationship Id="rId1" Target="&#x68;ttps://evil/x"/></Relationships>'
    )
    response = _upload(
        client,
        entity_target,
        "entity-target.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "courseware_external_resource"


def test_pptx_relationships_namespace_and_dtd_rejected(client):
    namespaced = _minimal_pptx(
        rels=(
            b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            b'<Relationship Id="rId1" Target="https://evil/x" TargetMode="External"/>'
            b"</Relationships>"
        )
    )
    response = _upload(
        client,
        namespaced,
        "namespaced.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "courseware_external_resource"

    dtd = _minimal_pptx(
        rels=(
            b'<!DOCTYPE Relationships [<!ENTITY mode "External">]>'
            b'<Relationships><Relationship Id="rId1" Target="ppt/slides/slide1.xml" TargetMode="&mode;"/></Relationships>'
        )
    )
    response = _upload(
        client,
        dtd,
        "dtd.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "courseware_unsafe_archive"


def test_conversion_fails_closed_without_sandbox(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(courseware_service, "sandbox_available", lambda: False)
    response = _upload(
        client,
        _minimal_pptx(),
        "blocked.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "courseware_sandbox_unavailable"
    assert _count_library(_user_id()) == 0

    html = b"<html><body><p>HTML still works</p></body></html>"
    response = _upload(client, html, "still.html", "text/html")
    assert response.status_code == 201, response.text


def test_pptx_printer_settings_allowlist_is_strict():
    courseware_service.validate_pptx(
        _minimal_pptx({"ppt/printerSettings/printerSettings1.bin": b"opaque-printer-settings"})
    )
    allowed = [
        "ppt/printerSettings/printerSettings2.bin",
        "ppt/printerSettings/printerSettings10.bin",
    ]
    for name in allowed:
        courseware_service.validate_pptx(_minimal_pptx({name: b"opaque"}))

    rejected = [
        "ppt/printerSettings/printerSettings.bin",
        "ppt/printerSettings/printerSettingsX.bin",
        "ppt/printerSettings/printerSettings1.bin/extra.bin",
        "ppt/media/printerSettings1.bin",
        "ppt/embeddings/printerSettings1.bin",
        "ppt/printerSettings/vbaProject.bin",
        "ppt/printerSettings/printerSettings1.exe",
    ]
    for name in rejected:
        with pytest.raises(CoursewareError) as exc:
            courseware_service.validate_pptx(_minimal_pptx({name: b"payload"}))
        assert exc.value.code == "courseware_unsafe_archive"


def test_printer_settings_pptx_real_sandbox_conversion(client, printer_pptx_bytes: bytes):
    assert b"ppt/printerSettings/printerSettings1.bin" in printer_pptx_bytes
    response = _upload(
        client,
        printer_pptx_bytes,
        "printer-settings.pptx",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "打印设置课件",
    )
    assert response.status_code == 201, response.text
    meta = response.json()["courseware"]
    assert meta["status"] == "ready"
    assert meta["pageCount"] == 1
    page = client.get(f"{API}/{meta['id']}/pages/1", headers=STUDENT).json()
    assert "Printer Settings Fixture" in page["text"]
    assert "data:image/jpeg;base64," in page["html"]

    stored = _stored_courseware(meta["id"])
    assert stored is not None
    assert stored[0] == printer_pptx_bytes
