from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from app.core import storage_quota
from app.db.engine import SessionLocal
from app.models.library import LibraryResource
from app.models.user import User
from app.services import web_captures, web_fetch
from app.services.web_fetch import FetchedDocument, WebFetchError

SERIALIZED_KEYS = {
    "id",
    "title",
    "url",
    "requested_url",
    "mime",
    "sha256",
    "size_bytes",
    "fetched_at",
    "text",
    "truncated",
    "extraction_status",
    "warnings",
    "links",
    "download_url",
    "text_length",
    "offset",
    "next_offset",
}


def _run(coro):
    return asyncio.run(coro)


def _seed_user(username: str = "alice", plan: str = "free") -> User:
    async def run():
        async with SessionLocal() as db:
            row = User(authentik_uid=f"uid-{username}", username=username, plan=plan)
            db.add(row)
            await db.commit()
            await db.refresh(row)
            return row

    return _run(run())


def _document(
    *,
    content: bytes = b"<html><head><title>Q</title></head><body><p>Q1</p></body></html>",
    text: str | None = None,
    mime: str = "text/html",
    url: str | None = "https://example.com/q",
    requested: str | None = None,
    filename: str = "q.html",
) -> FetchedDocument:
    body_text = text if text is not None else "Q1"
    return FetchedDocument(
        requested_url=requested if requested is not None else url,
        url=url,
        title="题库页面",
        mime=mime,
        content=content,
        text=body_text,
        links=[{"url": "https://example.com/more", "title": "more"}],
        sha256=hashlib.sha256(content).hexdigest(),
        fetched_at=datetime.now(timezone.utc).isoformat(),
        truncated=False,
        extraction_status="ready",
        warnings=[],
        filename=filename,
    )


def _captures(user_id: int) -> list[LibraryResource]:
    async def run():
        async with SessionLocal() as db:
            return list(
                (
                    await db.scalars(
                        select(LibraryResource)
                        .where(
                            LibraryResource.user_id == user_id,
                            LibraryResource.kind == "web_capture",
                        )
                        .order_by(LibraryResource.id)
                    )
                ).all()
            )

    return _run(run())


def _count(user_id: int) -> int:
    async def run():
        async with SessionLocal() as db:
            return int(
                await db.scalar(
                    select(func.count())
                    .select_from(LibraryResource)
                    .where(
                        LibraryResource.user_id == user_id,
                        LibraryResource.kind == "web_capture",
                    )
                )
                or 0
            )

    return _run(run())


def _payload_bytes(payload: dict) -> int:
    return len(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    )


def test_capture_url_persists_private_resource_and_wire_shape(monkeypatch):
    user = _seed_user()
    content = b"<html><body>" + ("Q1" * 20).encode() + b"</body></html>"
    document = _document(content=content, text="Q1" * 12_500)

    async def fake_fetch(url, *, user_id=None, max_bytes=None):
        assert url == "https://example.com/q"
        assert user_id == user.id
        assert max_bytes is not None
        return document

    monkeypatch.setattr(web_captures.web_fetch, "fetch_document", fake_fetch)

    async def run():
        async with SessionLocal() as db:
            return await web_captures.capture_url(db, user, "https://example.com/q")

    result = _run(run())
    assert set(result) == SERIALIZED_KEYS
    assert result["title"] == "题库页面"
    assert result["url"] == "https://example.com/q"
    assert result["requested_url"] == "https://example.com/q"
    assert result["mime"] == "text/html"
    assert result["sha256"] == hashlib.sha256(content).hexdigest()
    assert result["text_length"] == 25_000
    assert len(result["text"]) == 20_000
    assert result["next_offset"] == 20_000
    assert result["download_url"] == f"/api/v1/math/intake/captures/{result['id']}/download"
    assert result["links"] == [{"url": "https://example.com/more", "title": "more"}]
    assert "content_b64" not in result
    assert "base64" not in json.dumps(result)

    rows = _captures(user.id)
    assert len(rows) == 1
    row = rows[0]
    assert row.status == "ready"
    assert row.source_type == "web_fetch"
    assert row.size_bytes == _payload_bytes(row.payload)
    assert row.size_bytes > len(content)
    assert base64.b64decode(row.payload["content_b64"]) == content
    assert row.payload["text"] == "Q1" * 12_500
    assert row.payload["filename"] == "q.html"

    async def paginate():
        async with SessionLocal() as db:
            first = await web_captures.read_capture(db, user, result["id"], offset=0, limit=100)
            second = await web_captures.read_capture(
                db, user, result["id"], offset=20_000, limit=20_000
            )
            tail = await web_captures.read_capture(db, user, result["id"], offset=24_900, limit=100)
            raw = await web_captures.capture_bytes(db, user, result["id"])
            source = await web_captures.capture_source(db, user, result["id"])
            return first, second, tail, raw, source

    first, second, tail, raw, source = _run(paginate())
    assert first["offset"] == 0 and first["next_offset"] == 100
    assert first["text"] == "Q1" * 50
    assert second["offset"] == 20_000 and len(second["text"]) == 5_000
    assert second["next_offset"] is None
    assert tail["offset"] == 24_900 and tail["next_offset"] is None
    assert len(tail["text"]) == 100
    assert raw == (content, "text/html", "q.html")
    assert source["content_b64"] == base64.b64encode(content).decode("ascii")
    assert source["text"] == "Q1" * 12_500
    assert source["url"] == "https://example.com/q"
    assert source["final_url"] == source["url"]
    assert "web_capture" not in json.dumps(result)


def test_capture_upload_parses_html_and_keeps_honest_nulls(monkeypatch):
    user = _seed_user("uploader")
    content = (
        b"<!doctype html><html><head><title>  \xe6\x95\xb0\xe5\xad\xa6 </title>"
        b"<style>x{}</style></head><body><script>alert(1)</script>"
        b"<p>1. 2+2=?</p><p>2. 3+3=?</p></body></html>"
    )

    async def run():
        async with SessionLocal() as db:
            return await web_captures.capture_upload(db, user, content, "text/html", "math.html")

    result = _run(run())
    assert set(result) == SERIALIZED_KEYS
    assert result["url"] is None
    assert result["requested_url"] is None
    assert result["mime"] == "text/html"
    assert result["extraction_status"] == "ready"
    assert "1. 2+2=?" in result["text"]
    assert "alert(1)" not in result["text"]
    assert result["title"] == "数学"

    rows = _captures(user.id)
    assert len(rows) == 1
    assert rows[0].source_type == "upload"
    assert rows[0].payload["final_url"] is None
    assert rows[0].payload["requested_url"] is None


def test_capture_upload_rejects_empty_unsupported_and_mismatched(monkeypatch):
    user = _seed_user("badupload")

    async def attempt(content, mime, filename):
        async with SessionLocal() as db:
            return await web_captures.capture_upload(db, user, content, mime, filename)

    with pytest.raises(WebFetchError) as excinfo:
        _run(attempt(b"", "text/plain", "a.txt"))
    assert excinfo.value.code == "WEB_CAPTURE_EMPTY"

    with pytest.raises(WebFetchError) as excinfo:
        _run(attempt(b"<svg/>", "image/svg+xml", "a.svg"))
    assert excinfo.value.code == "WEB_FETCH_UNSUPPORTED_TYPE"

    with pytest.raises(WebFetchError) as excinfo:
        _run(attempt(b"not a pdf", "application/pdf", "a.pdf"))
    assert excinfo.value.code == "WEB_FETCH_MIME_MISMATCH"

    assert _count(user.id) == 0


@pytest.mark.parametrize(
    ("content", "mime", "filename", "expected"),
    [
        (b"\\section{Q}\n$x^2$", "text/x-tex", "q.tex", "text/x-latex"),
        (b"<html><body><p>x</p></body></html>", "application/octet-stream", "q.html", "text/html"),
        (b"# t\n\nbody", "application/octet-stream", "q.md", "text/markdown"),
        (b'{"q": "$x$"}', "", "q.json", "application/json"),
        (b"plain text\nline", "text/plain", "q.txt", "text/plain"),
    ],
)
def test_capture_upload_accepts_known_aliases_and_octet_sniff(
    monkeypatch, content, mime, filename, expected
):
    user = _seed_user(f"alias-{expected.replace('/', '-')}")

    async def run():
        async with SessionLocal() as db:
            return await web_captures.capture_upload(db, user, content, mime, filename)

    result = _run(run())
    assert result["mime"] == expected
    assert result["sha256"] == hashlib.sha256(content).hexdigest()


def test_capture_upload_rejects_declared_svg_even_when_text(monkeypatch):
    user = _seed_user("svgdeclared")

    async def run():
        async with SessionLocal() as db:
            return await web_captures.capture_upload(
                db, user, b"<svg></svg>", "image/svg+xml", "a.svg"
            )

    with pytest.raises(WebFetchError) as excinfo:
        _run(run())
    assert excinfo.value.code == "WEB_FETCH_UNSUPPORTED_TYPE"
    assert _count(user.id) == 0


def test_capture_upload_rate_limit_blocks_before_parse(monkeypatch):
    user = _seed_user("uploadratelimit")

    async def deny(user_id):
        return False

    parsed: list[int] = []

    async def fake_parse(content, mime, filename=None):
        parsed.append(1)
        raise AssertionError("parse must not run when rate limited")

    monkeypatch.setattr(web_captures.web_fetch, "check_search_rate", deny)
    monkeypatch.setattr(web_captures.web_fetch, "parse_upload", fake_parse)

    async def run():
        async with SessionLocal() as db:
            return await web_captures.capture_upload(db, user, b"text", "text/plain", "a.txt")

    with pytest.raises(WebFetchError) as excinfo:
        _run(run())
    assert excinfo.value.code == "WEB_FETCH_RATE_LIMITED"
    assert excinfo.value.status_code == 429
    assert parsed == []
    assert _count(user.id) == 0


def test_capture_upload_enforces_plan_upload_cap(monkeypatch):
    user = _seed_user("cap")
    monkeypatch.setattr(web_captures.storage_quota, "max_upload_bytes", lambda plan: 4)

    async def run():
        async with SessionLocal() as db:
            return await web_captures.capture_upload(db, user, b"hello", "text/plain", "a.txt")

    with pytest.raises(WebFetchError) as excinfo:
        _run(run())
    assert excinfo.value.code == "WEB_CAPTURE_TOO_LARGE"
    assert excinfo.value.status_code == 413
    assert _count(user.id) == 0


def test_capture_quota_counts_encoded_payload_bytes(monkeypatch):
    user = _seed_user("quota")
    monkeypatch.setattr(web_captures.storage_quota, "storage_limit_bytes", lambda plan: 64)
    locks: list[tuple[object, int]] = []

    async def fake_lock(db, model, lock_id):
        locks.append((model, lock_id))

    monkeypatch.setattr(web_captures, "lock_resource_write", fake_lock)

    async def run():
        async with SessionLocal() as db:
            return await web_captures.capture_upload(db, user, b"abcd", "text/plain", "a.txt")

    with pytest.raises(WebFetchError) as excinfo:
        _run(run())
    assert excinfo.value.code == "WEB_CAPTURE_QUOTA"
    assert excinfo.value.status_code == 413
    assert locks == [(User, user.id)]
    assert _count(user.id) == 0


def test_capture_dedupes_by_url_and_keeps_new_urls_separate(monkeypatch):
    user = _seed_user("dedupe")
    content = b"<html><body><p>same</p></body></html>"

    async def upload():
        async with SessionLocal() as db:
            return await web_captures.capture_upload(db, user, content, "text/html", "same.html")

    first = _run(upload())
    assert first["url"] is None

    async def fake_fetch(url, *, user_id=None, max_bytes=None):
        return _document(
            content=content,
            text="same",
            url=url,
            requested=url,
            filename="same.html",
        )

    monkeypatch.setattr(web_captures.web_fetch, "fetch_document", fake_fetch)

    async def fetch(url):
        async with SessionLocal() as db:
            return await web_captures.capture_url(db, user, url)

    page_a = _run(fetch("https://example.com/a"))
    assert page_a["url"] == "https://example.com/a"
    assert _count(user.id) == 2

    repeat_a = _run(fetch("https://example.com/a"))
    assert repeat_a["id"] == page_a["id"]
    assert _count(user.id) == 2

    page_b = _run(fetch("https://example.com/b"))
    assert page_b["id"] != page_a["id"]
    assert page_b["requested_url"] == "https://example.com/b"
    assert page_b["url"] == "https://example.com/b"
    assert _count(user.id) == 3
    assert all(row.payload["sha256"] == page_b["sha256"] for row in _captures(user.id))


def test_capture_upload_dedupes_identical_bytes_without_urls(monkeypatch):
    user = _seed_user("uploaddedupe")
    content = b"plain notes\nline two"

    async def upload():
        async with SessionLocal() as db:
            return await web_captures.capture_upload(db, user, content, "text/plain", "notes.txt")

    first = _run(upload())
    second = _run(upload())
    assert first["id"] == second["id"]
    assert second["url"] is None
    assert second["requested_url"] is None
    assert _count(user.id) == 1


def test_capture_isolation_and_404s(monkeypatch):
    owner = _seed_user("owner")
    stranger = _seed_user("stranger")

    async def fake_fetch(url, *, user_id=None, max_bytes=None):
        return _document(text="private")

    monkeypatch.setattr(web_captures.web_fetch, "fetch_document", fake_fetch)

    async def create():
        async with SessionLocal() as db:
            return await web_captures.capture_url(db, owner, "https://example.com/q")

    created = _run(create())
    capture_id = created["id"]

    async def read(db):
        return await web_captures.read_capture(db, stranger, capture_id)

    async def raw(db):
        return await web_captures.capture_bytes(db, stranger, capture_id)

    async def source(db):
        return await web_captures.capture_source(db, stranger, capture_id)

    for operation in (read, raw, source):
        async def run(op=operation):
            async with SessionLocal() as db:
                return await op(db)

        with pytest.raises(WebFetchError) as excinfo:
            _run(run())
        assert excinfo.value.code == "WEB_CAPTURE_NOT_FOUND"
        assert excinfo.value.status_code == 404


def test_capture_owner_missing_id_is_404(monkeypatch):
    user = _seed_user("missing")

    async def run():
        async with SessionLocal() as db:
            return await web_captures.read_capture(db, user, 999_999)

    with pytest.raises(WebFetchError) as excinfo:
        _run(run())
    assert excinfo.value.code == "WEB_CAPTURE_NOT_FOUND"


def test_capture_bytes_detects_tampered_payload(monkeypatch):
    user = _seed_user("tamper")

    async def fake_fetch(url, *, user_id=None, max_bytes=None):
        return _document()

    monkeypatch.setattr(web_captures.web_fetch, "fetch_document", fake_fetch)

    async def create():
        async with SessionLocal() as db:
            return await web_captures.capture_url(db, user, "https://example.com/q")

    created = _run(create())

    async def tamper():
        async with SessionLocal() as db:
            row = await db.get(LibraryResource, created["id"])
            payload = dict(row.payload)
            payload["sha256"] = "0" * 64
            row.payload = payload
            await db.commit()

    _run(tamper())

    async def read():
        async with SessionLocal() as db:
            return await web_captures.capture_bytes(db, user, created["id"])

    with pytest.raises(WebFetchError) as excinfo:
        _run(read())
    assert excinfo.value.code == "WEB_CAPTURE_CORRUPT"


def test_capture_url_rate_limit_propagates(monkeypatch):
    user = _seed_user("ratelimited")

    async def deny(user_id):
        return False

    monkeypatch.setattr(web_captures.web_fetch, "check_search_rate", deny)

    async def run():
        async with SessionLocal() as db:
            return await web_captures.capture_url(db, user, "https://example.com/q")

    with pytest.raises(WebFetchError) as excinfo:
        _run(run())
    assert excinfo.value.code == "WEB_FETCH_RATE_LIMITED"
    assert _count(user.id) == 0
