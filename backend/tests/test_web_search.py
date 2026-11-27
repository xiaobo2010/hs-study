from __future__ import annotations

import asyncio
import inspect
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.services import web_search
from tests.conftest import auth_headers

API = "/api/v1/web-search"
STUDENT = auth_headers()
OTHER = auth_headers(uid="uid-other", username="other")


@pytest.fixture(autouse=True)
def idle_worker(monkeypatch: pytest.MonkeyPatch):
    async def _nothing(db):
        return None

    monkeypatch.setattr("app.workers.claim_next", _nothing)


@pytest.fixture(autouse=True)
def web_search_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "tavily_api_key", "test-key")
    monkeypatch.setattr(settings, "tavily_api_key_file", "")
    monkeypatch.setattr(settings, "web_search_timeout_s", 10.0)
    monkeypatch.setattr(settings, "web_search_extract_timeout_s", 8.0)
    monkeypatch.setattr(settings, "web_search_upstream_concurrency", 4)
    monkeypatch.setattr(settings, "web_search_rate_per_minute", 12)
    web_search.reset_http_transport()
    yield
    web_search.reset_http_transport()


def _install(handler):
    calls = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)

    web_search.set_http_transport(httpx.MockTransport(wrapped))
    return calls


def _search_body() -> dict:
    return {
        "request_id": "prov-search-1",
        "results": [
            {
                "title": "Result A",
                "url": "https://example.com/a",
                "content": "short snippet",
                "score": 0.91,
            },
            {
                "title": "Duplicate A",
                "url": "https://example.com/a#fragment",
                "content": "must be deduplicated",
                "score": 0.9,
            },
            {
                "title": "Unsafe",
                "url": "http://127.0.0.1/private",
                "content": "must be filtered",
                "score": 0.9,
            },
            "not-a-result",
            {
                "title": "Result B",
                "url": "https://example.com/b",
                "content": "x" * 13_000,
                "score": "not-a-number",
            },
        ],
    }


def _search_ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json=_search_body())


def test_status_requires_auth(client: TestClient):
    assert client.get(f"{API}/status").status_code == 401


def test_status_available_and_unavailable(client: TestClient, monkeypatch):
    response = client.get(f"{API}/status", headers=STUDENT)
    assert response.status_code == 200, response.text
    assert response.json() == {"available": True, "provider": "tavily"}

    monkeypatch.setattr(settings, "tavily_api_key", "")
    monkeypatch.setattr(settings, "tavily_api_key_file", "")
    response = client.get(f"{API}/status", headers=STUDENT)
    assert response.json() == {"available": False, "provider": "tavily"}
    assert web_search.search_available() is False


def test_search_and_extract_require_auth(client: TestClient):
    assert client.post(API, json={"query": "x"}).status_code == 401
    assert (
        client.post(f"{API}/extract", json={"url": "https://example.com/a"}).status_code
        == 401
    )


def test_search_filters_unsafe_and_malformed_results(client: TestClient):
    calls = _install(_search_ok)
    response = client.post(
        API, headers=STUDENT, json={"query": "作文素材", "maxResults": 2}
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["provider"] == "tavily"
    assert payload["query"] == "作文素材"
    assert payload["timeRange"] is None
    assert payload["truncated"] is True
    assert payload["requestId"] == "prov-search-1"
    assert len(payload["results"]) == 2
    first, second = payload["results"]
    assert first == {
        "title": "Result A",
        "url": "https://example.com/a",
        "content": "short snippet",
        "publishedDate": None,
        "score": 0.91,
        "truncated": False,
    }
    assert second["title"] == "Result B"
    assert second["score"] is None
    assert second["truncated"] is True
    assert len(second["content"]) == web_search.MAX_RESULT_CONTENT_CHARS

    request = calls[0]
    assert request.url == httpx.URL("https://api.tavily.com/search")
    assert request.headers["Authorization"] == "Bearer test-key"
    body = json.loads(request.content)
    assert body == {
        "query": "作文素材",
        "max_results": 2,
        "search_depth": "basic",
        "include_answer": False,
        "include_raw_content": False,
        "auto_parameters": False,
    }
    assert "test-key" not in response.text


def test_search_forwards_time_range_and_uses_content_field(client: TestClient):
    calls = _install(
        lambda request: httpx.Response(
            200,
            json={
                "results": [
                    {
                        "title": "News",
                        "url": "https://example.com/news",
                        "content": "actual snippet",
                        "raw_content": "ignored raw",
                        "published_date": "2026-11-01",
                        "score": 0.5,
                    }
                ]
            },
        )
    )
    response = client.post(
        API,
        headers=STUDENT,
        json={"query": "news", "maxResults": 5, "timeRange": "week"},
    )
    assert response.status_code == 200, response.text
    result = response.json()["results"][0]
    assert result["content"] == "actual snippet"
    assert result["publishedDate"] == "2026-11-01"
    body = json.loads(calls[0].content)
    assert body["time_range"] == "week"
    assert body["max_results"] == 5


def test_search_missing_key_returns_503_without_upstream_call(
    client: TestClient, monkeypatch
):
    monkeypatch.setattr(settings, "tavily_api_key", "")
    monkeypatch.setattr(settings, "tavily_api_key_file", "")
    calls = _install(_search_ok)
    response = client.post(API, headers=STUDENT, json={"query": "x"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "WEB_SEARCH_UNAVAILABLE"
    assert calls == []


def test_key_can_be_read_from_file(client: TestClient, monkeypatch, tmp_path):
    key_path = tmp_path / "tavily-api-key"
    key_path.write_text("file-key\n", encoding="utf-8")
    monkeypatch.setattr(settings, "tavily_api_key", "")
    monkeypatch.setattr(settings, "tavily_api_key_file", str(key_path))
    calls = _install(_search_ok)
    response = client.post(API, headers=STUDENT, json={"query": "x"})
    assert response.status_code == 200, response.text
    assert calls[0].headers["Authorization"] == "Bearer file-key"
    assert "file-key" not in response.text


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/a",
        "https://127.0.0.1/a",
        "https://[::1]/a",
        "https://10.0.0.1/a",
        "https://169.254.1.1/a",
        "https://user:pass@example.com/a",
        "ftp://example.com/a",
        "javascript:alert(1)",
        "https://intranet/a",
        "https://example.com\\@127.0.0.1/a",
        "https://foo_bar.com/a",
        "https://-bad.example.com/a",
        "https://a..com/a",
        "https://999.999.999.999/a",
        "https://example.com:8080/a",
    ],
)
def test_extract_rejects_unsafe_urls(client: TestClient, url: str):
    calls = _install(lambda request: httpx.Response(200, json={"results": []}))
    response = client.post(f"{API}/extract", headers=STUDENT, json={"url": url})
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "WEB_SEARCH_BAD_URL"
    assert calls == []


def test_validate_public_url_accepts_idn_and_standard_ports():
    assert (
        web_search.validate_public_url("https://例子.测试/素材")
        == "https://例子.测试/素材"
    )
    assert web_search.validate_public_url("http://example.com:80/a") == "http://example.com:80/a"
    assert (
        web_search.validate_public_url("https://Example.COM:443/a")
        == "https://Example.COM:443/a"
    )


def test_extract_returns_text_without_inferred_title(client: TestClient):
    calls = _install(
        lambda request: httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": "https://example.com/a",
                        "raw_content": "<title>Page</title>" + "y" * 20_050,
                    }
                ],
                "failed_results": [],
                "request_id": "prov-extract-1",
            },
        )
    )
    response = client.post(
        f"{API}/extract", headers=STUDENT, json={"url": "https://example.com/a"}
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["provider"] == "tavily"
    assert payload["title"] == ""
    assert payload["url"] == "https://example.com/a"
    assert payload["truncated"] is True
    assert len(payload["content"]) == web_search.MAX_EXTRACT_CONTENT_CHARS
    assert payload["requestId"] == "prov-extract-1"
    body = json.loads(calls[0].content)
    assert body == {
        "urls": ["https://example.com/a"],
        "extract_depth": "basic",
        "format": "text",
    }


def test_extract_without_matching_result_returns_502(client: TestClient):
    _install(
        lambda request: httpx.Response(
            200,
            json={
                "results": [
                    {"url": "https://other.example/x", "raw_content": "wrong page"}
                ],
                "failed_results": [{"url": "https://example.com/a", "error": "nope"}],
            },
        )
    )
    response = client.post(
        f"{API}/extract", headers=STUDENT, json={"url": "https://example.com/a"}
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "WEB_SEARCH_EXTRACT_FAILED"


def test_extract_malformed_upstream_url_is_controlled(client: TestClient):
    _install(
        lambda request: httpx.Response(
            200,
            json={
                "results": [
                    {"url": "http://127.0.0.1/private", "raw_content": "body"}
                ]
            },
        )
    )
    response = client.post(
        f"{API}/extract", headers=STUDENT, json={"url": "https://example.com/a"}
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "WEB_SEARCH_EXTRACT_FAILED"


def test_extract_empty_results_returns_502(client: TestClient):
    _install(
        lambda request: httpx.Response(
            200, json={"results": [], "failed_results": [{"url": "https://example.com/a"}]}
        )
    )
    response = client.post(
        f"{API}/extract", headers=STUDENT, json={"url": "https://example.com/a"}
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "WEB_SEARCH_EXTRACT_FAILED"


def test_malformed_upstream_results_returns_controlled_error(client: TestClient):
    _install(
        lambda request: httpx.Response(
            200, json={"results": "oops", "detail": "leaky upstream body"}
        )
    )
    response = client.post(API, headers=STUDENT, json={"query": "x"})
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "WEB_SEARCH_BAD_RESPONSE"
    assert "leaky upstream body" not in response.text


@pytest.mark.parametrize(
    ("status_code", "expected_status", "expected_code"),
    [
        (500, 502, "WEB_SEARCH_UPSTREAM_ERROR"),
        (401, 502, "WEB_SEARCH_UPSTREAM_REJECTED"),
        (429, 429, "WEB_SEARCH_UPSTREAM_RATE_LIMITED"),
        (432, 503, "WEB_SEARCH_QUOTA_EXCEEDED"),
        (434, 503, "WEB_SEARCH_UNAVAILABLE"),
    ],
)
def test_upstream_status_errors_are_sanitized(
    client: TestClient, status_code: int, expected_status: int, expected_code: str
):
    _install(
        lambda request: httpx.Response(
            status_code, json={"detail": "test-key leaky upstream body"}
        )
    )
    response = client.post(API, headers=STUDENT, json={"query": "x"})
    assert response.status_code == expected_status
    assert response.json()["error"]["code"] == expected_code
    assert "test-key" not in response.text
    assert "leaky upstream body" not in response.text
    assert len(response.json()["error"]["message"]) <= 20


def test_timeout_returns_504_without_leaking_detail(client: TestClient):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow upstream test-key", request=request)

    _install(handler)
    response = client.post(API, headers=STUDENT, json={"query": "x"})
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "WEB_SEARCH_UPSTREAM_TIMEOUT"
    assert "test-key" not in response.text


def test_oversized_upstream_response_is_rejected(client: TestClient, monkeypatch):
    monkeypatch.setattr(web_search, "MAX_UPSTREAM_BYTES", 5)
    _install(lambda request: httpx.Response(200, json={"results": ["x"] * 20}))
    response = client.post(API, headers=STUDENT, json={"query": "x"})
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "WEB_SEARCH_BAD_RESPONSE"


@pytest.mark.parametrize(
    "payload",
    [
        {"query": "x" * 501},
        {"query": "x", "maxResults": 0},
        {"query": "x", "maxResults": 6},
        {"query": "x", "timeRange": "decade"},
        {"query": "x", "topic": "news"},
    ],
)
def test_search_request_bounds(client: TestClient, payload: dict):
    _install(_search_ok)
    response = client.post(API, headers=STUDENT, json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_rate_limit_is_per_user(client: TestClient, monkeypatch):
    monkeypatch.setattr(settings, "web_search_rate_per_minute", 2)
    _install(_search_ok)
    assert client.post(API, headers=STUDENT, json={"query": "a"}).status_code == 200
    assert client.post(API, headers=STUDENT, json={"query": "b"}).status_code == 200
    blocked = client.post(API, headers=STUDENT, json={"query": "c"})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "WEB_SEARCH_RATE_LIMITED"
    assert client.post(API, headers=OTHER, json={"query": "d"}).status_code == 200


def test_rate_limit_is_shared_by_search_and_extract(client: TestClient, monkeypatch):
    monkeypatch.setattr(settings, "web_search_rate_per_minute", 1)
    _install(
        lambda request: httpx.Response(
            200,
            json={
                "results": [
                    {"url": "https://example.com/a", "raw_content": "body"}
                ]
            },
        )
    )
    assert client.post(API, headers=STUDENT, json={"query": "a"}).status_code == 200
    blocked = client.post(
        f"{API}/extract", headers=STUDENT, json={"url": "https://example.com/a"}
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "WEB_SEARCH_RATE_LIMITED"


def test_service_helpers_and_signatures():
    assert web_search.search_available() is True
    assert inspect.iscoroutinefunction(web_search.check_search_rate)

    search_signature = inspect.signature(web_search.search_web)
    assert list(search_signature.parameters) == [
        "query",
        "max_results",
        "time_range",
        "user_id",
    ]
    assert search_signature.parameters["max_results"].default == 5
    assert search_signature.parameters["time_range"].default is None
    assert search_signature.parameters["user_id"].kind is inspect.Parameter.KEYWORD_ONLY

    extract_signature = inspect.signature(web_search.extract_web)
    assert list(extract_signature.parameters) == ["url", "user_id"]
    assert extract_signature.parameters["user_id"].kind is inspect.Parameter.KEYWORD_ONLY


def test_service_can_be_called_directly_by_tool_lane():
    _install(_search_ok)
    result = asyncio.run(web_search.search_web("direct", max_results=1))
    assert result["provider"] == "tavily"
    assert result["query"] == "direct"
    assert result["results"][0]["url"] == "https://example.com/a"
    assert result["request_id"] == "prov-search-1"
