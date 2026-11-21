from __future__ import annotations

from typing import Any, AsyncGenerator

import httpx

from app.ai.config import ai_settings

RETRYABLE_CODES = {"AI_UPSTREAM_TIMEOUT", "AI_UPSTREAM_UNAVAILABLE", "AI_UPSTREAM_RATE_LIMITED"}

_ERROR_MESSAGES = {
    "AI_UPSTREAM_TIMEOUT": "upstream timeout",
    "AI_UPSTREAM_UNAVAILABLE": "upstream unavailable",
    "AI_UPSTREAM_RATE_LIMITED": "upstream rate limited",
    "AI_UPSTREAM_REJECTED": "upstream rejected the request",
    "AI_UPSTREAM_ERROR": "upstream error",
    "AI_NO_PROVIDER": "no upstream configured",
}


class UpstreamError(Exception):
    def __init__(self, code: str, status_code: int = 502):
        super().__init__(code)
        self.code = code
        self.message = _ERROR_MESSAGES.get(code, _ERROR_MESSAGES["AI_UPSTREAM_ERROR"])
        self.status_code = status_code


def _client() -> httpx.AsyncClient:
    settings = ai_settings()
    return httpx.AsyncClient(
        base_url=settings.upstream_base_url.rstrip("/"),
        headers={"Authorization": f"Bearer {settings.upstream_api_key}"},
        timeout=httpx.Timeout(settings.request_timeout_s, connect=10.0),
    )


def _translate_http(status_code: int) -> UpstreamError:
    if status_code == 429:
        return UpstreamError("AI_UPSTREAM_RATE_LIMITED", 429)
    if status_code in (401, 403):
        return UpstreamError("AI_UPSTREAM_REJECTED", 502)
    if status_code >= 500:
        return UpstreamError("AI_UPSTREAM_UNAVAILABLE", 502)
    return UpstreamError("AI_UPSTREAM_ERROR", 502)


def _translate_exception(exc: Exception) -> UpstreamError:
    if isinstance(exc, httpx.TimeoutException):
        return UpstreamError("AI_UPSTREAM_TIMEOUT", 504)
    if isinstance(exc, httpx.HTTPError):
        return UpstreamError("AI_UPSTREAM_UNAVAILABLE", 502)
    return UpstreamError("AI_UPSTREAM_ERROR", 502)


async def chat_completion(payload: dict[str, Any]) -> dict[str, Any]:
    if not ai_settings().upstream_api_key:
        raise UpstreamError("AI_NO_PROVIDER", 503)
    try:
        async with _client() as client:
            response = await client.post("/chat/completions", json=payload)
    except Exception as exc:
        raise _translate_exception(exc) from None
    if response.status_code != 200:
        raise _translate_http(response.status_code)
    body = response.json()
    if not isinstance(body, dict):
        raise UpstreamError("AI_UPSTREAM_ERROR", 502)
    return body


async def chat_completion_stream(
    payload: dict[str, Any], meta: dict[str, Any]
) -> AsyncGenerator[bytes, None]:
    if not ai_settings().upstream_api_key:
        raise UpstreamError("AI_NO_PROVIDER", 503)
    body = dict(payload)
    body["stream"] = True
    options = dict(body.get("stream_options") or {})
    options["include_usage"] = True
    body["stream_options"] = options

    client = _client()
    stream_context = client.stream("POST", "/chat/completions", json=body)
    try:
        response = await stream_context.__aenter__()
    except Exception as exc:
        await client.aclose()
        raise _translate_exception(exc) from None

    meta["status_code"] = response.status_code
    meta["content_type"] = response.headers.get("content-type", "")
    if response.status_code != 200:
        try:
            meta["error_body"] = (await response.aread())[:2048]
        finally:
            await stream_context.__aexit__(None, None, None)
            await client.aclose()
        raise _translate_http(response.status_code)

    async def _generate() -> AsyncGenerator[bytes, None]:
        try:
            async for chunk in response.aiter_bytes():
                yield chunk
        except Exception as exc:
            raise _translate_exception(exc) from None
        finally:
            await stream_context.__aexit__(None, None, None)
            await client.aclose()

    async for piece in _generate():
        yield piece
