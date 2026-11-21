from __future__ import annotations

import asyncio
import math
import random
from typing import Any

import httpx

from app.ai.memory_config import MemorySettings, memory_settings
from app.core.config import settings

RETRYABLE_CODES = {"MEM_UPSTREAM_TIMEOUT", "MEM_UPSTREAM_UNAVAILABLE", "MEM_UPSTREAM_RATE_LIMITED"}

_ERROR_MESSAGES = {
    "MEM_UPSTREAM_TIMEOUT": "memory upstream timeout",
    "MEM_UPSTREAM_UNAVAILABLE": "memory upstream unavailable",
    "MEM_UPSTREAM_RATE_LIMITED": "memory upstream rate limited",
    "MEM_UPSTREAM_REJECTED": "memory upstream rejected the request",
    "MEM_UPSTREAM_INVALID_RESPONSE": "memory upstream returned an invalid response",
    "MEM_UPSTREAM_ERROR": "memory upstream error",
    "MEM_NO_PROVIDER": "no memory upstream configured",
}


class MemoryProviderError(Exception):
    def __init__(self, code: str, status_code: int = 502):
        super().__init__(code)
        self.code = code
        self.message = _ERROR_MESSAGES.get(code, _ERROR_MESSAGES["MEM_UPSTREAM_ERROR"])
        self.status_code = status_code


def _translate_http(status_code: int) -> MemoryProviderError:
    if status_code == 429:
        return MemoryProviderError("MEM_UPSTREAM_RATE_LIMITED", 429)
    if status_code in (400, 401, 403):
        return MemoryProviderError("MEM_UPSTREAM_REJECTED", 502)
    if status_code >= 500:
        return MemoryProviderError("MEM_UPSTREAM_UNAVAILABLE", 502)
    return MemoryProviderError("MEM_UPSTREAM_ERROR", 502)


def _translate_exception(exc: Exception) -> MemoryProviderError:
    if isinstance(exc, httpx.TimeoutException):
        return MemoryProviderError("MEM_UPSTREAM_TIMEOUT", 504)
    if isinstance(exc, httpx.HTTPError):
        return MemoryProviderError("MEM_UPSTREAM_UNAVAILABLE", 502)
    return MemoryProviderError("MEM_UPSTREAM_ERROR", 502)


def _invalid_response(detail: str) -> MemoryProviderError:
    error = MemoryProviderError("MEM_UPSTREAM_INVALID_RESPONSE", 502)
    error.message = f"{_ERROR_MESSAGES['MEM_UPSTREAM_INVALID_RESPONSE']}: {detail}"
    return error


_upstream_semaphore: asyncio.Semaphore | None = None
_upstream_semaphore_size: int = 0


def _upstream_gate() -> asyncio.Semaphore:
    """跨请求共享的上游并发上限：超限排队等待，只影响时延不影响正确性。"""
    global _upstream_semaphore, _upstream_semaphore_size
    size = max(1, settings.memory_upstream_concurrency)
    if _upstream_semaphore is None or _upstream_semaphore_size != size:
        _upstream_semaphore = asyncio.Semaphore(size)
        _upstream_semaphore_size = size
    return _upstream_semaphore


class MemoryProviderClient:
    def __init__(
        self,
        settings: MemorySettings | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._settings = settings or memory_settings()
        self._transport = transport

    def _new_client(self) -> httpx.AsyncClient:
        settings = self._settings
        headers = {}
        if settings.api_key.get_secret_value():
            headers["Authorization"] = f"Bearer {settings.api_key.get_secret_value()}"
        return httpx.AsyncClient(
            base_url=settings.base_url.rstrip("/"),
            headers=headers,
            timeout=httpx.Timeout(settings.request_timeout_s, connect=10.0),
            transport=self._transport,
        )

    async def _sleep_backoff(self, attempt: int, retry_after: str | None) -> None:
        base = self._settings.retry_backoff_base_s
        if retry_after:
            try:
                return await asyncio.sleep(max(float(retry_after), 0.0))
            except ValueError:
                pass
        await asyncio.sleep(base * (2**attempt) + random.uniform(0, base * 0.5))

    async def _request_with_retry(self, path: str, payload: dict[str, Any]) -> httpx.Response:
        settings = self._settings
        if not settings.api_key.get_secret_value():
            raise MemoryProviderError("MEM_NO_PROVIDER", 503)
        attempts = settings.max_retries + 1
        last_error: MemoryProviderError | None = None
        for attempt in range(attempts):
            try:
                async with _upstream_gate():
                    async with self._new_client() as client:
                        response = await client.post(path, json=payload)
            except Exception as exc:
                last_error = _translate_exception(exc)
                retry_after = None
            else:
                if response.status_code == 200:
                    return response
                last_error = _translate_http(response.status_code)
                retry_after = response.headers.get("retry-after")
            if last_error.code not in RETRYABLE_CODES or attempt == attempts - 1:
                raise last_error
            await self._sleep_backoff(attempt, retry_after)
        raise last_error or MemoryProviderError("MEM_UPSTREAM_ERROR", 502)

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        settings = self._settings
        if not texts:
            return []
        batch_size = max(1, settings.batch_size)
        batches = [texts[i : i + batch_size] for i in range(0, len(texts), batch_size)]
        semaphore = asyncio.Semaphore(max(1, settings.max_concurrency))

        async def embed_batch(batch: list[str]) -> list[list[float]]:
            async with semaphore:
                response = await self._request_with_retry(
                    "/v1/embeddings",
                    {
                        "model": settings.embeddings_model,
                        "input": batch,
                        "encoding_format": "float",
                    },
                )
                return _parse_embeddings(response.json(), len(batch), settings.embedding_dim)

        results = await asyncio.gather(*(embed_batch(batch) for batch in batches))
        return [vector for batch_vectors in results for vector in batch_vectors]

    async def rerank(
        self, query: str, documents: list[str], top_n: int = 5
    ) -> list[tuple[int, float]]:
        settings = self._settings
        if not documents:
            return []
        if top_n < 1:
            raise ValueError("top_n must be >= 1")
        response = await self._request_with_retry(
            "/v1/rerank",
            {
                "model": settings.rerank_model,
                "query": query,
                "documents": documents,
                "return_documents": False,
                "top_n": top_n,
            },
        )
        return _parse_rerank(response.json(), len(documents))


def _parse_embeddings(body: Any, count: int, dim: int) -> list[list[float]]:
    if not isinstance(body, dict):
        raise _invalid_response("body is not an object")
    data = body.get("data")
    if not isinstance(data, list) or len(data) != count:
        raise _invalid_response(f"expected {count} embeddings, got {len(data) if isinstance(data, list) else 'non-list'}")
    slots: list[list[float] | None] = [None] * count
    seen: set[int] = set()
    for item in data:
        if not isinstance(item, dict):
            raise _invalid_response("embedding entry is not an object")
        index = item.get("index")
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < count:
            raise _invalid_response("embedding index out of range")
        if index in seen:
            raise _invalid_response("duplicate embedding index")
        embedding = item.get("embedding")
        if not isinstance(embedding, list) or len(embedding) != dim:
            raise _invalid_response(f"embedding dimension mismatch, expected {dim}")
        vector: list[float] = []
        for value in embedding:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise _invalid_response("embedding value is not a number")
            number = float(value)
            if not math.isfinite(number):
                raise _invalid_response("embedding value is not finite")
            vector.append(number)
        slots[index] = vector
        seen.add(index)
    return [slot for slot in slots if slot is not None]


def _parse_rerank(body: Any, document_count: int) -> list[tuple[int, float]]:
    if not isinstance(body, dict):
        raise _invalid_response("body is not an object")
    results = body.get("results")
    if not isinstance(results, list):
        raise _invalid_response("results is not a list")
    ranked: list[tuple[int, float]] = []
    for item in results:
        if not isinstance(item, dict):
            raise _invalid_response("rerank entry is not an object")
        index = item.get("index")
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < document_count:
            raise _invalid_response("rerank index out of range")
        score = item.get("relevance_score")
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            raise _invalid_response("relevance_score is not a number")
        number = float(score)
        if not math.isfinite(number):
            raise _invalid_response("relevance_score is not finite")
        ranked.append((index, number))
    return ranked
