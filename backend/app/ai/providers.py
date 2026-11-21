from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, AsyncGenerator

import httpx
from sqlalchemy import func, select

from app.ai.config import ai_settings
from app.ai.provider_crypto import ProviderKeyError, decrypt_key
from app.db.engine import SessionLocal
from app.models.ai import AiProvider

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


@dataclass(frozen=True)
class ProviderCandidate:
    id: int | None
    base_url: str
    api_key: str


def _client(candidate: ProviderCandidate) -> httpx.AsyncClient:
    settings = ai_settings()
    return httpx.AsyncClient(
        base_url=candidate.base_url.rstrip("/"),
        headers={"Authorization": f"Bearer {candidate.api_key}"},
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


async def _candidates() -> list[ProviderCandidate]:
    async with SessionLocal() as db:
        total = await db.scalar(select(func.count()).select_from(AiProvider))
        if not total:
            settings = ai_settings()
            if not settings.upstream_api_key:
                return []
            return [
                ProviderCandidate(
                    id=None,
                    base_url=settings.upstream_base_url,
                    api_key=settings.upstream_api_key,
                )
            ]
        rows = list(
            (
                await db.scalars(
                    select(AiProvider)
                    .where(AiProvider.enabled.is_(True))
                    .order_by(AiProvider.priority, AiProvider.id)
                )
            ).all()
        )
        result = []
        for row in rows:
            try:
                result.append(
                    ProviderCandidate(
                        id=row.id,
                        base_url=row.base_url,
                        api_key=decrypt_key(row.key_encrypted),
                    )
                )
            except ProviderKeyError:
                continue
        return result


async def validate_provider_configuration() -> None:
    async with SessionLocal() as db:
        rows = list((await db.scalars(select(AiProvider))).all())
    for row in rows:
        try:
            decrypt_key(row.key_encrypted)
        except ProviderKeyError as exc:
            raise RuntimeError("AI provider registry requires a valid AI_MASTER_KEY") from exc


async def upstream_configured() -> bool:
    return bool(await _candidates())


async def provider_counts() -> tuple[int, int]:
    async with SessionLocal() as db:
        total = int(await db.scalar(select(func.count()).select_from(AiProvider)) or 0)
        enabled = int(
            await db.scalar(
                select(func.count()).select_from(AiProvider).where(AiProvider.enabled.is_(True))
            )
            or 0
        )
        if total == 0 and ai_settings().upstream_api_key:
            enabled = 1
        return total, enabled


async def _record(
    provider_id: int | None,
    *,
    used_at: datetime,
    ok: bool,
    error_code: str | None = None,
) -> None:
    if provider_id is None:
        return
    async with SessionLocal() as db:
        row = await db.get(AiProvider, provider_id)
        if row is None:
            return
        row.last_used_at = used_at
        if ok:
            row.last_ok_at = used_at
        else:
            row.last_error_code = error_code
            row.last_error_at = used_at
        await db.commit()


async def chat_completion(payload: dict[str, Any]) -> dict[str, Any]:
    candidates = await _candidates()
    if not candidates:
        raise UpstreamError("AI_NO_PROVIDER", 503)
    last_error: UpstreamError | None = None
    for candidate in candidates:
        used_at = datetime.now(timezone.utc)
        try:
            async with _client(candidate) as client:
                response = await client.post("/chat/completions", json=payload)
            if response.status_code != 200:
                raise _translate_http(response.status_code)
            body = response.json()
            if not isinstance(body, dict):
                raise UpstreamError("AI_UPSTREAM_ERROR", 502)
        except Exception as exc:
            error = exc if isinstance(exc, UpstreamError) else _translate_exception(exc)
            await _record(candidate.id, used_at=used_at, ok=False, error_code=error.code)
            if error.code not in RETRYABLE_CODES:
                raise error
            last_error = error
            continue
        await _record(candidate.id, used_at=used_at, ok=True)
        return body
    raise last_error or UpstreamError("AI_NO_PROVIDER", 503)


async def chat_completion_stream(
    payload: dict[str, Any], meta: dict[str, Any]
) -> AsyncGenerator[bytes, None]:
    candidates = await _candidates()
    if not candidates:
        raise UpstreamError("AI_NO_PROVIDER", 503)
    body = dict(payload)
    body["stream"] = True
    options = dict(body.get("stream_options") or {})
    options["include_usage"] = True
    body["stream_options"] = options

    last_error: UpstreamError | None = None
    selected: ProviderCandidate | None = None
    client: httpx.AsyncClient | None = None
    stream_context = None
    response: httpx.Response | None = None
    used_at = datetime.now(timezone.utc)
    for candidate in candidates:
        used_at = datetime.now(timezone.utc)
        client = _client(candidate)
        stream_context = client.stream("POST", "/chat/completions", json=body)
        try:
            response = await stream_context.__aenter__()
            if response.status_code != 200:
                meta["error_body"] = (await response.aread())[:2048]
                raise _translate_http(response.status_code)
        except Exception as exc:
            error = exc if isinstance(exc, UpstreamError) else _translate_exception(exc)
            await _record(candidate.id, used_at=used_at, ok=False, error_code=error.code)
            if response is not None:
                await stream_context.__aexit__(None, None, None)
            await client.aclose()
            client = None
            response = None
            if error.code not in RETRYABLE_CODES:
                raise error
            last_error = error
            continue
        selected = candidate
        break

    if selected is None or client is None or response is None:
        raise last_error or UpstreamError("AI_NO_PROVIDER", 503)

    meta["status_code"] = response.status_code
    meta["content_type"] = response.headers.get("content-type", "")
    await _record(selected.id, used_at=used_at, ok=True)

    async def _generate() -> AsyncGenerator[bytes, None]:
        try:
            async for chunk in response.aiter_bytes():
                yield chunk
        except Exception as exc:
            error = _translate_exception(exc)
            await _record(selected.id, used_at=datetime.now(timezone.utc), ok=False, error_code=error.code)
            raise error from None
        finally:
            await stream_context.__aexit__(None, None, None)
            await client.aclose()

    async for piece in _generate():
        yield piece


async def test_provider(provider: AiProvider) -> dict[str, Any]:
    started = time.monotonic()
    used_at = datetime.now(timezone.utc)
    try:
        candidate = ProviderCandidate(
            id=provider.id,
            base_url=provider.base_url,
            api_key=decrypt_key(provider.key_encrypted),
        )
        async with _client(candidate) as client:
            response = await client.get("/models")
        if response.status_code != 200:
            raise _translate_http(response.status_code)
        error = None
    except Exception as exc:
        error = exc if isinstance(exc, UpstreamError) else _translate_exception(exc)
    latency_ms = max(0, int((time.monotonic() - started) * 1000))
    await _record(
        provider.id,
        used_at=used_at,
        ok=error is None,
        error_code=error.code if error else None,
    )
    return {
        "ok": error is None,
        "latencyMs": latency_ms,
        "errorCode": error.code if error else None,
    }
