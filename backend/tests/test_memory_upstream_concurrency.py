import asyncio

import httpx
import pytest

from app.ai import memory_providers
from app.ai.memory_config import MemorySettings
from app.core.config import settings

DIM = 1024


class RecordingTransport(httpx.AsyncBaseTransport):
    def __init__(self):
        super().__init__()
        self.current = 0
        self.peak = 0
        self.calls = 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.current += 1
        self.calls += 1
        self.peak = max(self.peak, self.current)
        try:
            await asyncio.sleep(0.03)
            if "embeddings" in request.url.path:
                body = {"data": [{"index": 0, "embedding": [0.1] * DIM}]}
            else:
                body = {"results": [{"index": 0, "relevance_score": 0.5}]}
            return httpx.Response(200, json=body)
        finally:
            self.current -= 1


def make_client(transport: RecordingTransport) -> memory_providers.MemoryProviderClient:
    test_settings = MemorySettings(api_key="test-key")
    return memory_providers.MemoryProviderClient(settings=test_settings, transport=transport)


def test_rerank_concurrency_capped_by_upstream_semaphore(monkeypatch):
    monkeypatch.setattr(settings, "memory_upstream_concurrency", 2)
    transport = RecordingTransport()
    client = make_client(transport)

    async def run() -> None:
        await asyncio.gather(*(client.rerank("q", [f"doc{i}"]) for i in range(10)))

    asyncio.run(run())
    # 正确性不受影响：全部 10 次调用完成；并发峰值不超过上限
    assert transport.calls == 10
    assert transport.peak <= 2


def test_rerank_concurrency_allowed_below_cap(monkeypatch):
    monkeypatch.setattr(settings, "memory_upstream_concurrency", 4)
    transport = RecordingTransport()
    client = make_client(transport)

    async def run() -> None:
        await asyncio.gather(*(client.rerank("q", [f"doc{i}"]) for i in range(10)))

    asyncio.run(run())
    # 并发不被压成串行（>1），同时受上限约束（<=4）
    assert 1 < transport.peak <= 4


def test_embed_requests_pass_through_same_gate(monkeypatch):
    monkeypatch.setattr(settings, "memory_upstream_concurrency", 1)
    transport = RecordingTransport()
    client = make_client(transport)

    async def run() -> None:
        await asyncio.gather(*(client.embed_texts([f"text{i}"]) for i in range(5)))

    asyncio.run(run())
    assert transport.calls == 5
    assert transport.peak == 1


def test_upstream_concurrency_default_is_conservative():
    # 默认 4：免费档上游配额未知，保守并发上限；只影响时延不影响正确性
    assert settings.memory_upstream_concurrency == 4
