import asyncio
import json
import math

import httpx
import pytest

from app.ai.memory_config import MemorySettings
from app.ai.memory_providers import (
    RETRYABLE_CODES,
    MemoryProviderClient,
    MemoryProviderError,
)

DIM = 1024


def run(coro):
    return asyncio.run(coro)


def _settings(**overrides) -> MemorySettings:
    values = {
        "api_key": "test-key",
        "retry_backoff_base_s": 0.0,
        "request_timeout_s": 1.0,
    }
    values.update(overrides)
    return MemorySettings(_env_file=None, **values)


def _client(handler, **overrides) -> MemoryProviderClient:
    return MemoryProviderClient(
        settings=_settings(**overrides), transport=httpx.MockTransport(handler)
    )


def _vec(value: float, dim: int = DIM) -> list[float]:
    return [value] * dim


def _embeddings(indices: list[int], dim: int = DIM, value: float = 1.0) -> dict:
    return {"data": [{"index": i, "embedding": _vec(value, dim)} for i in indices]}


def _handler(recorder: dict, handler):
    def wrapped(request: httpx.Request) -> httpx.Response:
        recorder["count"] = recorder.get("count", 0) + 1
        recorder["requests"].append(request)
        return handler(request)

    return wrapped


def test_embed_texts_success_index_aligned_and_body():
    recorder: dict = {"requests": []}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path == "/v1/embeddings"
        assert body["encoding_format"] == "float"
        assert body["model"] == "BAAI/bge-m3"
        n = len(body["input"])
        assert body["input"] == ["第一句", "第二句"]
        return httpx.Response(200, json=_embeddings(list(reversed(range(n))), value=7.0))

    client = _client(_handler(recorder, handler))
    vectors = run(client.embed_texts(["第一句", "第二句"]))
    assert recorder["count"] == 1
    assert len(vectors) == 2
    assert all(vec == _vec(7.0) for vec in vectors)
    assert recorder["requests"][0].headers["authorization"] == "Bearer test-key"


def test_embed_texts_count_mismatch_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_embeddings([0]))

    client = _client(handler)
    with pytest.raises(MemoryProviderError) as exc:
        run(client.embed_texts(["a", "b"]))
    assert exc.value.code == "MEM_UPSTREAM_INVALID_RESPONSE"


def test_embed_texts_dimension_mismatch_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_embeddings([0, 1], dim=DIM - 1))

    client = _client(handler)
    with pytest.raises(MemoryProviderError) as exc:
        run(client.embed_texts(["a", "b"]))
    assert exc.value.code == "MEM_UPSTREAM_INVALID_RESPONSE"


def test_embed_texts_nan_and_infinity_raise():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=json.dumps(
                {
                    "data": [
                        {"index": 0, "embedding": [float("nan")] * DIM},
                        {"index": 1, "embedding": _vec(float("inf"))},
                    ]
                }
            ),
            headers={"content-type": "application/json"},
        )

    client = _client(handler)
    with pytest.raises(MemoryProviderError) as exc:
        run(client.embed_texts(["a", "b"]))
    assert exc.value.code == "MEM_UPSTREAM_INVALID_RESPONSE"
    assert not math.isfinite(exc.value.status_code) or exc.value.status_code == 502


def test_embed_texts_duplicate_index_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_embeddings([0, 0]))

    client = _client(handler)
    with pytest.raises(MemoryProviderError) as exc:
        run(client.embed_texts(["a", "b"]))
    assert exc.value.code == "MEM_UPSTREAM_INVALID_RESPONSE"


def test_embed_texts_out_of_range_index_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_embeddings([0, 5]))

    client = _client(handler)
    with pytest.raises(MemoryProviderError) as exc:
        run(client.embed_texts(["a", "b"]))
    assert exc.value.code == "MEM_UPSTREAM_INVALID_RESPONSE"


def test_embed_texts_batches_by_setting():
    recorder: dict = {"requests": []}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        n = len(body["input"])
        payload = {"data": [{"index": i, "embedding": _vec(float(i))} for i in range(n)]}
        return httpx.Response(200, json=payload)

    client = _client(_handler(recorder, handler), batch_size=2)
    vectors = run(client.embed_texts(["a", "b", "c"]))
    assert recorder["count"] == 2
    assert len(vectors) == 3
    assert vectors[0] == _vec(0.0)
    assert vectors[1] == _vec(1.0)
    assert vectors[2] == _vec(0.0)


def test_embed_texts_rate_limited_then_success():
    recorder: dict = {"requests": []}

    def handler(request: httpx.Request) -> httpx.Response:
        if recorder["count"] == 1:
            return httpx.Response(429, headers={"retry-after": "0"})
        return httpx.Response(200, json=_embeddings([0]))

    client = _client(_handler(recorder, handler))
    vectors = run(client.embed_texts(["a"]))
    assert recorder["count"] == 2
    assert vectors == [_vec(1.0)]


def test_embed_texts_5xx_then_success():
    recorder: dict = {"requests": []}

    def handler(request: httpx.Request) -> httpx.Response:
        if recorder["count"] == 1:
            return httpx.Response(500)
        return httpx.Response(200, json=_embeddings([0]))

    client = _client(_handler(recorder, handler))
    vectors = run(client.embed_texts(["a"]))
    assert recorder["count"] == 2
    assert vectors == [_vec(1.0)]


def test_embed_texts_401_not_retried():
    recorder: dict = {"requests": []}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    client = _client(_handler(recorder, handler))
    with pytest.raises(MemoryProviderError) as exc:
        run(client.embed_texts(["a"]))
    assert recorder["count"] == 1
    assert exc.value.code == "MEM_UPSTREAM_REJECTED"


def test_embed_texts_400_not_retried():
    recorder: dict = {"requests": []}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400)

    client = _client(_handler(recorder, handler))
    with pytest.raises(MemoryProviderError) as exc:
        run(client.embed_texts(["a"]))
    assert recorder["count"] == 1
    assert exc.value.code == "MEM_UPSTREAM_REJECTED"


def test_embed_texts_timeout_then_success():
    recorder: dict = {"requests": []}

    def handler(request: httpx.Request) -> httpx.Response:
        if recorder["count"] == 1:
            raise httpx.ReadTimeout("timed out")
        return httpx.Response(200, json=_embeddings([0]))

    client = _client(_handler(recorder, handler))
    vectors = run(client.embed_texts(["a"]))
    assert recorder["count"] == 2
    assert vectors == [_vec(1.0)]


def test_embed_texts_timeout_exhausted():
    recorder: dict = {"requests": []}

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    client = _client(_handler(recorder, handler))
    with pytest.raises(MemoryProviderError) as exc:
        run(client.embed_texts(["a"]))
    assert recorder["count"] == 4
    assert exc.value.code == "MEM_UPSTREAM_TIMEOUT"
    assert "MEM_UPSTREAM_TIMEOUT" in RETRYABLE_CODES


def test_embed_texts_no_api_key():
    client = MemoryProviderClient(settings=_settings(api_key=""))
    with pytest.raises(MemoryProviderError) as exc:
        run(client.embed_texts(["a"]))
    assert exc.value.code == "MEM_NO_PROVIDER"


def test_rerank_maps_local_indices():
    recorder: dict = {"requests": []}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path == "/v1/rerank"
        assert body["return_documents"] is False
        assert body["model"] == "BAAI/bge-reranker-v2-m3"
        assert body["query"] == "等差数列"
        assert body["documents"] == ["doc0", "doc1", "doc2"]
        assert body["top_n"] == 2
        return httpx.Response(
            200,
            json={
                "results": [
                    {"index": 2, "relevance_score": 0.9},
                    {"index": 0, "relevance_score": 0.5},
                ]
            },
        )

    client = _client(_handler(recorder, handler))
    ranked = run(client.rerank("等差数列", ["doc0", "doc1", "doc2"], top_n=2))
    assert ranked == [(2, 0.9), (0, 0.5)]


def test_rerank_out_of_range_index_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": [{"index": 3, "relevance_score": 0.1}]})

    client = _client(handler)
    with pytest.raises(MemoryProviderError) as exc:
        run(client.rerank("q", ["d0", "d1"], top_n=1))
    assert exc.value.code == "MEM_UPSTREAM_INVALID_RESPONSE"


def test_rerank_non_finite_score_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content='{"results": [{"index": 0, "relevance_score": NaN}]}',
            headers={"content-type": "application/json"},
        )

    client = _client(handler)
    with pytest.raises(MemoryProviderError) as exc:
        run(client.rerank("q", ["d0"], top_n=1))
    assert exc.value.code == "MEM_UPSTREAM_INVALID_RESPONSE"


def test_rerank_empty_documents_returns_empty():
    client = _client(lambda request: httpx.Response(500))
    assert run(client.rerank("q", [])) == []
