from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import subprocess
from pathlib import Path

import httpx
import pytest

from app.services import courseware, web_fetch
from app.services.web_fetch import MAX_BYTES, WebFetchError

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n"
PUBLIC = "93.184.216.34"
PUBLIC_ALT = "93.184.216.35"


@pytest.fixture(autouse=True)
def isolated_network():
    web_fetch.reset_resolver()
    web_fetch.reset_http_transport()
    yield
    web_fetch.reset_resolver()
    web_fetch.reset_http_transport()


def _resolve(values):
    calls: list[tuple[str, int]] = []

    async def resolver(host: str, port: int) -> list[str]:
        calls.append((host, port))
        if callable(values):
            return values(host, port)
        return list(values)

    web_fetch.set_resolver(resolver)
    return calls


def _install(handler):
    calls: list[httpx.Request] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)

    web_fetch.set_http_transport(httpx.MockTransport(wrapped))
    return calls


def _run(coro):
    return asyncio.run(coro)


def _html_response(body: bytes) -> httpx.Response:
    return httpx.Response(200, content=body, headers={"content-type": "text/html; charset=utf-8"})


HTML = (
    b"<!doctype html><html><head><title> \xe9\xa2\x98\xe7\x9b\xae </title>"
    b"<style>body{color:red}</style></head><body>"
    b"<script>alert(1)</script><noscript>no js</noscript>"
    b'<noscript><a href="https://hidden.example/x">hidden</a></noscript>'
    b"<h1>Heading</h1><p>Line   one</p><p>Line two</p>"
    b'<a href="/rel" title="Rel">rel</a>'
    b'<a href="https://other.example/x">Other</a>'
    b'<a href="javascript:alert(1)">bad</a>'
    b'<img src="https://cdn.example/i.png" alt="figure">'
    b'<a href="http://127.0.0.1/a">private</a>'
    b'<a href="mailto:a@example.com">mail</a>'
    b"</body></html>"
)


def test_fetch_pins_public_ip_and_keeps_host_and_sni():
    resolve_calls = _resolve([PUBLIC])
    calls = _install(lambda request: _html_response(HTML))

    document = _run(web_fetch.fetch_document("https://example.com/a?q=1"))

    assert resolve_calls == [("example.com", 443)]
    assert len(calls) == 1
    request = calls[0]
    assert request.url.host == PUBLIC
    assert request.url.scheme == "https"
    assert request.url.raw_path == b"/a?q=1"
    assert request.headers["host"] == "example.com"
    assert request.extensions["sni_hostname"] == "example.com"
    assert request.headers["accept"] == web_fetch._ACCEPT
    assert request.headers["accept-encoding"] == "identity"
    assert request.headers["user-agent"] == web_fetch._USER_AGENT
    for banned in ("cookie", "authorization", "referer", "proxy-authorization"):
        assert banned not in request.headers

    assert document.title == "题目"
    assert document.mime == "text/html"
    assert document.extraction_status == "ready"
    assert document.requested_url == "https://example.com/a?q=1"
    assert document.url == "https://example.com/a?q=1"
    assert document.filename.endswith(".html")
    assert document.sha256 == hashlib.sha256(HTML).hexdigest()
    assert "Heading" in document.text and "Line one" in document.text
    assert "alert(1)" not in document.text
    assert "color:red" not in document.text
    assert "no js" not in document.text
    assert "hidden" not in document.text
    assert [link["url"] for link in document.links] == [
        "https://example.com/rel",
        "https://other.example/x",
        "https://cdn.example/i.png",
    ]
    assert "https://hidden.example/x" not in [link["url"] for link in document.links]
    assert document.links[0]["title"] == "Rel"
    assert document.links[2]["title"] == "figure"
    assert document.warnings == []


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "169.254.169.254",
        "0.0.0.0",
        "::1",
        "fe80::1",
        "::ffff:10.0.0.1",
        "100.64.0.1",
        "224.0.0.1",
    ],
)
def test_any_non_public_answer_blocks_the_request(address):
    _resolve([PUBLIC, address])
    calls = _install(lambda request: _html_response(HTML))

    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a"))

    assert excinfo.value.code == "WEB_FETCH_BLOCKED"
    assert excinfo.value.status_code == 422
    assert calls == []


def test_private_only_dns_blocks_and_zone_id_is_rejected():
    _resolve(["10.0.0.5"])
    _install(lambda request: _html_response(HTML))
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a"))
    assert excinfo.value.code == "WEB_FETCH_BLOCKED"

    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("http://[fe80::1%25eth0]/a"))
    assert excinfo.value.code == "WEB_FETCH_BAD_URL"


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/a",
        "http://127.0.0.1/a",
        "https://user:pass@example.com/a",
        "https://example.com:8443/a",
        "ftp://example.com/a",
        "file:///etc/passwd",
        "https://example.com/a\nnext",
        "https:///nohost",
    ],
)
def test_syntax_validation_rejects_unsafe_targets(url):
    _resolve([PUBLIC])
    calls = _install(lambda request: _html_response(HTML))
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document(url))
    assert excinfo.value.code == "WEB_FETCH_BAD_URL"
    assert calls == []


def test_dns_failure_is_sanitized():
    _resolve([])
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a"))
    assert excinfo.value.code == "WEB_FETCH_DNS_FAILED"
    assert "example.com" not in excinfo.value.message


def test_dns_rebinding_second_hop_is_blocked():
    resolve_calls: list[tuple[str, int]] = []

    async def resolver(host: str, port: int) -> list[str]:
        resolve_calls.append((host, port))
        return [PUBLIC] if len(resolve_calls) == 1 else ["10.0.0.5"]

    web_fetch.set_resolver(resolver)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/a":
            return httpx.Response(
                302, headers={"location": "https://example.com/next"}
            )
        return _html_response(HTML)

    calls = _install(handler)

    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a"))

    assert excinfo.value.code == "WEB_FETCH_BLOCKED"
    assert len(calls) == 1
    assert len(resolve_calls) == 2


def test_relative_redirect_is_revalidated_and_repinned():
    _resolve([PUBLIC])
    calls = _install(
        lambda request: httpx.Response(302, headers={"location": "/next?x=1"})
        if request.url.path == "/a"
        else _html_response(HTML)
    )

    document = _run(web_fetch.fetch_document("https://example.com/a"))

    assert len(calls) == 2
    assert calls[1].url.host == PUBLIC
    assert str(calls[1].url).endswith("/next?x=1")
    assert calls[1].headers["host"] == "example.com"
    assert calls[1].extensions["sni_hostname"] == "example.com"
    assert document.url == "https://example.com/next?x=1"
    assert document.requested_url == "https://example.com/a"


def test_cross_domain_redirect_repins_new_host():
    resolve_calls = _resolve(lambda host, port: [PUBLIC] if host == "example.com" else [PUBLIC_ALT])
    calls = _install(
        lambda request: httpx.Response(301, headers={"location": "https://other.example/x"})
        if request.headers.get("host") == "example.com"
        else _html_response(HTML)
    )

    document = _run(web_fetch.fetch_document("https://example.com/a"))

    assert resolve_calls == [("example.com", 443), ("other.example", 443)]
    assert len(calls) == 2
    assert calls[1].url.host == PUBLIC_ALT
    assert calls[1].headers["host"] == "other.example"
    assert calls[1].extensions["sni_hostname"] == "other.example"
    assert document.url == "https://other.example/x"


def test_redirects_do_not_forward_cookies_or_headers():
    _resolve([PUBLIC])
    calls = _install(
        lambda request: httpx.Response(
            302,
            headers={"location": "/next", "set-cookie": "sid=secret; Path=/"},
        )
        if request.url.path == "/a"
        else _html_response(HTML)
    )

    _run(web_fetch.fetch_document("https://example.com/a"))

    assert len(calls) == 2
    assert "cookie" not in calls[1].headers
    assert "referer" not in calls[1].headers


def test_redirect_chain_is_bounded_to_three():
    _resolve([PUBLIC])
    counter = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        counter["n"] += 1
        return httpx.Response(302, headers={"location": f"/hop{counter['n']}"})

    calls = _install(handler)
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/start"))
    assert excinfo.value.code == "WEB_FETCH_TOO_MANY_REDIRECTS"
    assert len(calls) == 4


def test_https_to_http_redirect_is_rejected():
    _resolve([PUBLIC])
    calls = _install(
        lambda request: httpx.Response(302, headers={"location": "http://example.com/x"})
    )
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a"))
    assert excinfo.value.code == "WEB_FETCH_REDIRECT"
    assert len(calls) == 1


def test_redirect_to_private_target_is_blocked_before_connect():
    resolver_calls = {"n": 0}

    async def resolver(host: str, port: int) -> list[str]:
        resolver_calls["n"] += 1
        return ["10.9.9.9"] if host == "internal.example" else [PUBLIC]

    web_fetch.set_resolver(resolver)
    calls = _install(
        lambda request: httpx.Response(
            302, headers={"location": "https://internal.example/private"}
        )
    )

    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a"))
    assert excinfo.value.code == "WEB_FETCH_BLOCKED"
    assert len(calls) == 1


def test_content_length_early_reject():
    _resolve([PUBLIC])
    _install(
        lambda request: httpx.Response(
            200,
            content=b"tiny",
            headers={"content-type": "text/plain", "content-length": str(MAX_BYTES + 1)},
        )
    )
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a"))
    assert excinfo.value.code == "WEB_FETCH_TOO_LARGE"
    assert excinfo.value.status_code == 413


def test_identity_encoding_is_accepted():
    _resolve([PUBLIC])
    _install(
        lambda request: httpx.Response(
            200,
            content=b"plain body",
            headers={"content-type": "text/plain", "content-encoding": "identity"},
        )
    )
    document = _run(web_fetch.fetch_document("https://example.com/a"))
    assert document.text == "plain body"


class _SlowStream(httpx.AsyncByteStream):
    async def __aiter__(self):
        for _ in range(200):
            await asyncio.sleep(0.05)
            yield b"a"


def test_overall_budget_bounds_slow_stream(monkeypatch):
    monkeypatch.setattr(web_fetch, "FETCH_BUDGET_S", 0.3)
    _resolve([PUBLIC])
    _install(
        lambda request: httpx.Response(
            200, stream=_SlowStream(), headers={"content-type": "text/plain"}
        )
    )
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a"))
    assert excinfo.value.code == "WEB_FETCH_TIMEOUT"
    assert excinfo.value.status_code == 504


def test_streamed_body_over_limit_is_rejected():
    _resolve([PUBLIC])
    _install(
        lambda request: httpx.Response(
            200, content=b"a" * (MAX_BYTES + 1), headers={"content-type": "text/plain"}
        )
    )
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a"))
    assert excinfo.value.code == "WEB_FETCH_TOO_LARGE"


def test_compressed_response_is_rejected_before_decoding():
    _resolve([PUBLIC])
    bomb = gzip.compress(b"\x00" * (MAX_BYTES + 4096))
    _install(
        lambda request: httpx.Response(
            200,
            content=bomb,
            headers={"content-type": "text/plain", "content-encoding": "gzip"},
        )
    )
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a"))
    assert excinfo.value.code == "WEB_FETCH_ENCODING"
    assert excinfo.value.status_code == 422


def test_caller_max_bytes_caps_download():
    _resolve([PUBLIC])
    _install(
        lambda request: httpx.Response(
            200, content=b"b" * 20, headers={"content-type": "text/plain"}
        )
    )
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a", max_bytes=10))
    assert excinfo.value.code == "WEB_FETCH_TOO_LARGE"


def test_timeout_is_reported_without_leaking_details():
    _resolve([PUBLIC])

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("upstream stall", request=request)

    _install(handler)
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a"))
    assert excinfo.value.code == "WEB_FETCH_TIMEOUT"
    assert excinfo.value.status_code == 504


def test_non_200_empty_and_unsupported_are_sanitized():
    _resolve([PUBLIC])
    _install(lambda request: httpx.Response(404))
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a"))
    assert excinfo.value.code == "WEB_FETCH_HTTP_ERROR"

    _install(lambda request: httpx.Response(200, content=b"", headers={"content-type": "text/html"}))
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a"))
    assert excinfo.value.code == "WEB_FETCH_EMPTY"

    _install(
        lambda request: httpx.Response(
            200, content=b"\x00\x01\x02\x03" * 64, headers={"content-type": "application/octet-stream"}
        )
    )
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a"))
    assert excinfo.value.code == "WEB_FETCH_UNSUPPORTED_TYPE"


def test_svg_is_never_accepted_as_image():
    _resolve([PUBLIC])
    _install(
        lambda request: httpx.Response(
            200, content=b"<svg xmlns='http://www.w3.org/2000/svg'></svg>",
            headers={"content-type": "image/svg+xml"},
        )
    )
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a.svg"))
    assert excinfo.value.code == "WEB_FETCH_UNSUPPORTED_TYPE"


def test_mime_mismatch_for_pdf_is_rejected():
    _resolve([PUBLIC])
    _install(
        lambda request: httpx.Response(
            200, content=b"not a pdf", headers={"content-type": "application/pdf"}
        )
    )
    with pytest.raises(WebFetchError) as excinfo:
        _run(web_fetch.fetch_document("https://example.com/a.pdf"))
    assert excinfo.value.code == "WEB_FETCH_MIME_MISMATCH"


def test_image_magic_wins_and_marks_needs_ocr():
    _resolve([PUBLIC])
    _install(
        lambda request: httpx.Response(
            200, content=PNG, headers={"content-type": "text/html"}
        )
    )
    document = _run(web_fetch.fetch_document("https://example.com/figure"))
    assert document.mime == "image/png"
    assert document.extraction_status == "needs_ocr"
    assert document.warnings == ["image_ocr_required"]
    assert document.text == ""
    assert document.content == PNG
    assert document.filename.endswith(".png")


def test_rate_limit_blocks_before_any_request():
    _resolve([PUBLIC])
    calls = _install(lambda request: _html_response(HTML))

    async def deny(user_id: int) -> bool:
        return False

    original = web_fetch.check_search_rate
    web_fetch.check_search_rate = deny
    try:
        with pytest.raises(WebFetchError) as excinfo:
            _run(web_fetch.fetch_document("https://example.com/a", user_id=7))
    finally:
        web_fetch.check_search_rate = original
    assert excinfo.value.code == "WEB_FETCH_RATE_LIMITED"
    assert calls == []


def test_json_keeps_latex_and_newlines():
    raw = json.dumps(
        {"question": "求 $\\frac{1}{2}$ 的值", "steps": ["a\nb"]}, ensure_ascii=False
    ).encode()
    document = web_fetch.extract_document(raw, "application/json", filename="q.json")
    assert document.mime == "application/json"
    assert "frac{1}{2}" in document.text
    parsed = json.loads(document.text)
    assert parsed["question"] == "求 $\\frac{1}{2}$ 的值"
    assert parsed["steps"] == ["a\nb"]
    assert document.extraction_status == "ready"


def test_markdown_and_latex_preserve_structure():
    markdown = web_fetch.extract_document(
        b"# Title\n\nline1\nline2\n$$x^2$$", "text/markdown"
    )
    assert markdown.text.startswith("# Title")
    assert "\n\nline1\nline2" in markdown.text
    assert "$$x^2$$" in markdown.text

    latex = web_fetch.extract_document(b"\\section{Q}\n$a+b$", "application/x-tex")
    assert latex.mime == "text/x-latex"
    assert latex.text == "\\section{Q}\n$a+b$"


def _pdf_ready_run(text: str, pages: str = "Pages: 2\n"):
    calls: list[list[str]] = []

    def fake_run(command, deadline, root):
        calls.append(list(command))
        name = Path(command[0]).name
        if name == "pdfinfo":
            return subprocess.CompletedProcess(command, 0, pages.encode(), b"")
        Path(command[-1]).write_text(text, encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, b"", b"")

    return fake_run, calls


def test_pdf_extraction_uses_sandbox_tooling(monkeypatch):
    monkeypatch.setattr(courseware, "_required_tool", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(courseware, "sandbox_available", lambda: True)
    fake_run, calls = _pdf_ready_run("Q1 1+1?\nQ2 $x^2$\n")
    monkeypatch.setattr(courseware, "_run", fake_run)

    document = web_fetch.extract_document(PDF, "application/pdf", filename="paper.pdf")
    assert document.mime == "application/pdf"
    assert document.extraction_status == "ready"
    assert "Q1 1+1?" in document.text
    assert document.truncated is False
    assert document.warnings == []
    assert Path(calls[0][0]).name == "pdfinfo"
    assert any(argument == "-enc" for argument in calls[1])


def test_pdf_page_cap_and_text_cap_are_bounded(monkeypatch):
    monkeypatch.setattr(courseware, "_required_tool", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(courseware, "sandbox_available", lambda: True)
    fake_run, calls = _pdf_ready_run("x" * 90_000, pages="Pages: 100\n")
    monkeypatch.setattr(courseware, "_run", fake_run)

    document = web_fetch.extract_document(PDF, "application/pdf", filename="paper.pdf")
    assert document.extraction_status == "ready"
    assert len(document.text) == 80_000
    assert document.text.endswith("[truncated]")
    assert document.truncated is True
    assert "pdf_page_limit" in document.warnings
    assert "pdf_text_truncated" in document.warnings
    assert calls[1][calls[1].index("-l") + 1] == "40"


def test_pdf_output_file_cap_is_detected(monkeypatch):
    monkeypatch.setattr(courseware, "_required_tool", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(courseware, "sandbox_available", lambda: True)
    fake_run, _ = _pdf_ready_run("y" * (web_fetch.MAX_PDF_OUTPUT_BYTES + 1))
    monkeypatch.setattr(courseware, "_run", fake_run)

    document = web_fetch.extract_document(PDF, "application/pdf", filename="paper.pdf")
    assert document.extraction_status == "ready"
    assert document.truncated is True
    assert "pdf_output_limit" in document.warnings


def test_pdf_without_text_layer_needs_ocr(monkeypatch):
    monkeypatch.setattr(courseware, "_required_tool", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(courseware, "sandbox_available", lambda: True)
    fake_run, _ = _pdf_ready_run("  \n")
    monkeypatch.setattr(courseware, "_run", fake_run)

    document = web_fetch.extract_document(PDF, "application/pdf", filename="scan.pdf")
    assert document.extraction_status == "needs_ocr"
    assert document.warnings == ["pdf_no_text_layer"]
    assert document.text == ""
    assert document.content == PDF


def test_pdf_missing_converter_is_explicit(monkeypatch):
    def missing(name):
        raise courseware.CoursewareError("courseware_converter_unavailable", "missing", 503)

    monkeypatch.setattr(courseware, "_required_tool", missing)

    document = web_fetch.extract_document(PDF, "application/pdf", filename="paper.pdf")
    assert document.extraction_status == "unavailable"
    assert document.warnings == ["pdf_converter_unavailable"]
    assert document.text == ""
    assert document.content == PDF


def test_pdf_missing_sandbox_is_explicit(monkeypatch):
    monkeypatch.setattr(courseware, "_required_tool", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(courseware, "sandbox_available", lambda: False)

    document = web_fetch.extract_document(PDF, "application/pdf", filename="paper.pdf")
    assert document.extraction_status == "unavailable"
    assert document.warnings == ["pdf_sandbox_unavailable"]


def test_pdf_timeout_maps_to_unavailable(monkeypatch):
    monkeypatch.setattr(courseware, "_required_tool", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(courseware, "sandbox_available", lambda: True)

    def timeout_run(command, deadline, root):
        raise courseware.CoursewareError("courseware_timeout", "timed out", 504)

    monkeypatch.setattr(courseware, "_run", timeout_run)
    document = web_fetch.extract_document(PDF, "application/pdf", filename="paper.pdf")
    assert document.extraction_status == "unavailable"
    assert document.warnings == ["pdf_timeout"]


def test_links_are_capped_and_filtered():
    anchors = "".join(
        f'<a href="https://example.com/{index}">l{index}</a>' for index in range(40)
    )
    body = f"<html><body>{anchors}<a href='javascript:void(0)'>x</a></body></html>".encode()
    document = web_fetch.extract_document(body, "text/html", url="https://example.com/list")
    assert len(document.links) == 30
    assert all(link["url"].startswith("https://example.com/") for link in document.links)


def test_html_text_cap_is_80k_with_marker():
    body = ("<html><body><p>" + ("z" * 90_000) + "</p></body></html>").encode()
    document = web_fetch.extract_document(body, "text/html", url="https://example.com/long")
    assert len(document.text) == 80_000
    assert document.text.endswith("[truncated]")
    assert document.truncated is True
    assert document.warnings == ["text_truncated"]


def test_html_without_text_reports_unavailable():
    document = web_fetch.extract_document(
        b"<html><body><script>var a=1</script></body></html>",
        "text/html",
        url="https://example.com/a",
    )
    assert document.extraction_status == "unavailable"
    assert "no_text_content" in document.warnings
    assert document.text == ""


def test_empty_upload_is_rejected():
    with pytest.raises(WebFetchError) as excinfo:
        web_fetch.extract_document(b"", "text/plain")
    assert excinfo.value.code == "WEB_FETCH_EMPTY"


def test_concurrency_gate_is_four():
    assert web_fetch.FETCH_CONCURRENCY == 4
    assert web_fetch.MAX_REDIRECTS == 3
    assert web_fetch.FETCH_BUDGET_S <= 12.0


def test_concurrent_fetches_peak_at_four():
    class Transport(httpx.AsyncBaseTransport):
        def __init__(self):
            self.active = 0
            self.peak = 0

        async def handle_async_request(self, request):
            self.active += 1
            self.peak = max(self.peak, self.active)
            await asyncio.sleep(0.05)
            self.active -= 1
            return httpx.Response(
                200, content=HTML, headers={"content-type": "text/html"}
            )

    transport = Transport()
    web_fetch.set_http_transport(transport)
    _resolve([PUBLIC])

    async def run():
        await asyncio.gather(
            *(web_fetch.fetch_document(f"https://example.com/{index}") for index in range(8))
        )

    _run(run())
    assert transport.peak == 4
