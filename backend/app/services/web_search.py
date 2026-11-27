from __future__ import annotations

import asyncio
import ipaddress
import json
import math
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.ai import billing
from app.core.config import settings

PROVIDER = "tavily"
BASE_URL = "https://api.tavily.com"
SEARCH_PATH = "/search"
EXTRACT_PATH = "/extract"

MAX_QUERY_CHARS = 500
MAX_RESULTS = 5
MAX_RESULT_CONTENT_CHARS = 12_000
MAX_EXTRACT_CONTENT_CHARS = 20_000
MAX_URL_CHARS = 2_048
MAX_TITLE_CHARS = 300
MAX_PUBLISHED_DATE_CHARS = 64
MAX_UPSTREAM_BYTES = 2_000_000
TIME_RANGES = frozenset({"day", "week", "month", "year"})
_CONNECT_TIMEOUT_S = 5.0
_KEY_FILE_READ_BYTES = 4_096
_HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")

_ERROR_MESSAGES = {
    "WEB_SEARCH_UNAVAILABLE": "unavailable",
    "WEB_SEARCH_BAD_QUERY": "invalid query",
    "WEB_SEARCH_BAD_LIMIT": "invalid limit",
    "WEB_SEARCH_BAD_TIME_RANGE": "invalid range",
    "WEB_SEARCH_BAD_URL": "invalid url",
    "WEB_SEARCH_UPSTREAM_TIMEOUT": "provider timeout",
    "WEB_SEARCH_UPSTREAM_ERROR": "provider error",
    "WEB_SEARCH_UPSTREAM_REJECTED": "provider rejected",
    "WEB_SEARCH_UPSTREAM_RATE_LIMITED": "provider rate limit",
    "WEB_SEARCH_QUOTA_EXCEEDED": "quota exceeded",
    "WEB_SEARCH_BAD_RESPONSE": "invalid response",
    "WEB_SEARCH_EXTRACT_FAILED": "extract failed",
    "WEB_SEARCH_RATE_LIMITED": "rate limited",
}


class WebSearchError(Exception):
    def __init__(self, code: str, status_code: int, message: str | None = None):
        message = message or _ERROR_MESSAGES.get(code, _ERROR_MESSAGES["WEB_SEARCH_UPSTREAM_ERROR"])
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.message = message[:20]


def _resolve_api_key() -> str:
    key = (settings.tavily_api_key or "").strip()
    if key:
        return key
    path_value = (settings.tavily_api_key_file or "").strip()
    if not path_value:
        return ""
    try:
        with Path(path_value).expanduser().open("r", encoding="utf-8") as handle:
            return handle.read(_KEY_FILE_READ_BYTES).strip()
    except (OSError, UnicodeError):
        return ""


def search_available() -> bool:
    return bool(_resolve_api_key())


async def check_search_rate(user_id: int) -> bool:
    return await billing.rate_limited(
        f"web_search:{user_id}", settings.web_search_rate_per_minute
    )


_http_transport: httpx.AsyncBaseTransport | None = None
_upstream_semaphore: asyncio.Semaphore | None = None
_upstream_semaphore_size: int = 0


def set_http_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    global _http_transport
    _http_transport = transport


def reset_http_transport() -> None:
    set_http_transport(None)


def _upstream_gate() -> asyncio.Semaphore:
    global _upstream_semaphore, _upstream_semaphore_size
    size = max(1, settings.web_search_upstream_concurrency)
    if _upstream_semaphore is None or _upstream_semaphore_size != size:
        _upstream_semaphore = asyncio.Semaphore(size)
        _upstream_semaphore_size = size
    return _upstream_semaphore


def _translate_status(status_code: int) -> WebSearchError:
    if status_code == 432:
        return WebSearchError("WEB_SEARCH_QUOTA_EXCEEDED", 503)
    if status_code == 434:
        return WebSearchError("WEB_SEARCH_UNAVAILABLE", 503)
    if status_code == 429:
        return WebSearchError("WEB_SEARCH_UPSTREAM_RATE_LIMITED", 429)
    if 300 <= status_code < 400 or status_code in (400, 401, 403, 404, 422):
        return WebSearchError("WEB_SEARCH_UPSTREAM_REJECTED", 502)
    return WebSearchError("WEB_SEARCH_UPSTREAM_ERROR", 502)


def _invalid_response() -> WebSearchError:
    return WebSearchError("WEB_SEARCH_BAD_RESPONSE", 502)


def _validate_query(query: str) -> str:
    value = (query or "").strip()
    if not value or len(value) > MAX_QUERY_CHARS:
        raise WebSearchError("WEB_SEARCH_BAD_QUERY", 422)
    return value


def _validate_max_results(max_results: int) -> int:
    if (
        isinstance(max_results, bool)
        or not isinstance(max_results, int)
        or not 1 <= max_results <= MAX_RESULTS
    ):
        raise WebSearchError("WEB_SEARCH_BAD_LIMIT", 422)
    return max_results


def _validate_time_range(time_range: str | None) -> str | None:
    if time_range is None:
        return None
    if time_range not in TIME_RANGES:
        raise WebSearchError("WEB_SEARCH_BAD_TIME_RANGE", 422)
    return time_range


def _require_provider() -> str:
    key = _resolve_api_key()
    if not key:
        raise WebSearchError("WEB_SEARCH_UNAVAILABLE", 503)
    return key


def _valid_host(host: str) -> str:
    if not host or ":" in host:
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422)
    try:
        ascii_host = host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422) from None
    if len(ascii_host) > 253:
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422)
    if "." not in ascii_host:
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422)
    labels = ascii_host.split(".")
    if any(
        not label or len(label) > 63 or not _HOST_LABEL.fullmatch(label)
        for label in labels
    ):
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422)
    if all(label.isdigit() for label in labels):
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422)
    try:
        ipaddress.ip_address(ascii_host)
    except ValueError:
        return ascii_host
    raise WebSearchError("WEB_SEARCH_BAD_URL", 422)


def validate_public_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw or len(raw) > MAX_URL_CHARS or "\\" in raw:
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422)
    if any(char.isspace() or ord(char) < 0x20 for char in raw):
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422)

    try:
        parts = urlsplit(raw)
    except ValueError:
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422) from None
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422)
    if not parts.netloc or parts.username is not None or parts.password is not None:
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422)

    host = (parts.hostname or "").rstrip(".").lower()
    if host == "localhost" or host.endswith(".localhost"):
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422)
    if host.endswith((".local", ".internal", ".lan", ".home", ".corp")):
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422)
    _valid_host(host)

    try:
        port = parts.port
    except ValueError:
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422) from None
    if port is not None and (scheme, port) not in {("http", 80), ("https", 443)}:
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422)
    return raw


def _clean_text(value: str) -> str:
    return value.replace("\x00", "")


def _clip(value: str, limit: int) -> tuple[str, bool]:
    cleaned = _clean_text(value)
    if len(cleaned) <= limit:
        return cleaned, False
    return cleaned[:limit], True


def _optional_text(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = _clean_text(value).strip()
    if not cleaned:
        return None
    return cleaned[:limit]


def _optional_score(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


async def _post_bounded(
    path: str, payload: dict[str, Any], api_key: str, budget: float
) -> dict[str, Any]:
    budget = max(0.1, float(budget))
    deadline = time.monotonic() + budget
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    try:
        async with asyncio.timeout(budget):
            async with _upstream_gate():
                remaining = max(0.1, deadline - time.monotonic())
                timeout = httpx.Timeout(remaining, connect=min(_CONNECT_TIMEOUT_S, remaining))
                async with httpx.AsyncClient(
                    base_url=BASE_URL,
                    headers=headers,
                    timeout=timeout,
                    follow_redirects=False,
                    transport=_http_transport,
                ) as client:
                    async with client.stream("POST", path, json=payload) as response:
                        if response.status_code != 200:
                            raise _translate_status(response.status_code)
                        chunks: list[bytes] = []
                        total = 0
                        async for chunk in response.aiter_bytes():
                            total += len(chunk)
                            if total > MAX_UPSTREAM_BYTES:
                                raise _invalid_response()
                            chunks.append(chunk)
                        body = b"".join(chunks)
    except WebSearchError:
        raise
    except (TimeoutError, httpx.TimeoutException):
        raise WebSearchError("WEB_SEARCH_UPSTREAM_TIMEOUT", 504) from None
    except httpx.HTTPError:
        raise WebSearchError("WEB_SEARCH_UPSTREAM_ERROR", 502) from None

    try:
        decoded = json.loads(body.decode("utf-8"))
    except (UnicodeError, ValueError):
        raise _invalid_response() from None
    if not isinstance(decoded, dict):
        raise _invalid_response()
    return decoded


def _resource_key(url: str) -> tuple[str, str, int | None, str, str] | None:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").rstrip(".").lower()
    if scheme not in {"http", "https"} or not host:
        return None
    return (
        scheme,
        host,
        port,
        parts.path.rstrip("/") or "/",
        parts.query,
    )


def _parse_search_results(body: dict[str, Any], max_results: int) -> tuple[list[dict], bool]:
    raw_results = body.get("results")
    if not isinstance(raw_results, list):
        raise _invalid_response()

    results: list[dict[str, Any]] = []
    seen: set[tuple[str, str, int | None, str, str]] = set()
    truncated_any = False
    for entry in raw_results:
        if len(results) >= max_results:
            break
        if not isinstance(entry, dict):
            continue
        url_value = entry.get("url")
        try:
            url = validate_public_url(url_value if isinstance(url_value, str) else "")
        except WebSearchError:
            continue

        title = _optional_text(entry.get("title"), MAX_TITLE_CHARS)
        if not title:
            continue
        identity = _resource_key(url)
        if identity is None or identity in seen:
            continue
        seen.add(identity)
        content_source = entry.get("content")
        if not isinstance(content_source, str):
            content_source = ""
        content, truncated = _clip(content_source, MAX_RESULT_CONTENT_CHARS)
        truncated_any = truncated_any or truncated
        results.append(
            {
                "title": title,
                "url": url,
                "content": content,
                "published_date": _optional_text(
                    entry.get("published_date"), MAX_PUBLISHED_DATE_CHARS
                ),
                "score": _optional_score(entry.get("score")),
                "truncated": truncated,
            }
        )
    return results, truncated_any


async def search_web(
    query: str,
    max_results: int = 5,
    time_range: str | None = None,
    *,
    user_id: int | None = None,
) -> dict:
    query = _validate_query(query)
    max_results = _validate_max_results(max_results)
    time_range = _validate_time_range(time_range)
    api_key = _require_provider()
    if user_id is not None and not await check_search_rate(user_id):
        raise WebSearchError("WEB_SEARCH_RATE_LIMITED", 429)

    payload: dict[str, Any] = {
        "query": query,
        "max_results": max_results,
        "search_depth": "basic",
        "include_answer": False,
        "include_raw_content": False,
        "auto_parameters": False,
    }
    if time_range is not None:
        payload["time_range"] = time_range

    body = await _post_bounded(SEARCH_PATH, payload, api_key, settings.web_search_timeout_s)
    results, truncated = _parse_search_results(body, max_results)
    return {
        "provider": PROVIDER,
        "query": query,
        "searched_at": datetime.now(timezone.utc).isoformat(),
        "time_range": time_range,
        "truncated": truncated,
        "request_id": _optional_text(body.get("request_id"), 128),
        "results": results,
    }


async def extract_web(url: str, *, user_id: int | None = None) -> dict:
    url = validate_public_url(url)
    api_key = _require_provider()
    if user_id is not None and not await check_search_rate(user_id):
        raise WebSearchError("WEB_SEARCH_RATE_LIMITED", 429)

    budget = min(settings.web_search_extract_timeout_s, settings.web_search_timeout_s)
    body = await _post_bounded(
        EXTRACT_PATH,
        {"urls": [url], "extract_depth": "basic", "format": "text"},
        api_key,
        budget,
    )
    raw_results = body.get("results")
    if not isinstance(raw_results, list) or not raw_results:
        raise WebSearchError("WEB_SEARCH_EXTRACT_FAILED", 502)

    target = _resource_key(url)
    if target is None:
        raise WebSearchError("WEB_SEARCH_BAD_URL", 422)
    entry: dict[str, Any] | None = None
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        candidate = item.get("url")
        if not isinstance(candidate, str):
            continue
        try:
            candidate_url = validate_public_url(candidate)
        except WebSearchError:
            continue
        if _resource_key(candidate_url) == target:
            entry = item
            break
    if entry is None:
        raise WebSearchError("WEB_SEARCH_EXTRACT_FAILED", 502)

    raw_content = entry.get("raw_content")
    if not isinstance(raw_content, str) or not raw_content:
        raise WebSearchError("WEB_SEARCH_EXTRACT_FAILED", 502)
    content, truncated = _clip(raw_content, MAX_EXTRACT_CONTENT_CHARS)
    return {
        "provider": PROVIDER,
        "title": "",
        "url": url,
        "content": content,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "truncated": truncated,
        "request_id": _optional_text(body.get("request_id"), 128),
    }
