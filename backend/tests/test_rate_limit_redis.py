import asyncio
import logging

import pytest

from app.ai import billing
from app.ai.config import ai_settings
from app.core.config import settings

WINDOW_S = 60


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, int] = {}
        self.expires: list[tuple[str, int]] = []

    async def incr(self, key: str) -> int:
        self.data[key] = self.data.get(key, 0) + 1
        return self.data[key]

    async def expire(self, key: str, ttl: int) -> bool:
        self.expires.append((key, ttl))
        return True


class BrokenRedis:
    async def incr(self, key: str) -> int:
        raise RuntimeError("redis down")

    async def expire(self, key: str, ttl: int) -> bool:
        raise RuntimeError("redis down")


class Clock:
    def __init__(self, now: float = 1_700_000_000.0) -> None:
        self.now = now

    def time(self) -> float:
        return self.now

    def monotonic(self) -> float:
        return self.now


def burst(key, calls, **kwargs):
    async def run() -> list[bool]:
        return [await billing.rate_limited(key, **kwargs) for _ in range(calls)]

    return asyncio.run(run())


@pytest.fixture(autouse=True)
def _reset_rate_state():
    billing.reset_rate_store()
    yield
    billing.reset_rate_store()


def test_memory_path_cap_and_multiplier(monkeypatch):
    monkeypatch.setattr(ai_settings(), "rate_limit_per_minute", 2)

    assert burst("free", 3) == [True, True, False]
    assert burst("premium", 7, multiplier=3) == [True] * 6 + [False]
    assert burst("owner", 50, multiplier=0) == [True] * 50


def test_memory_path_explicit_limit_and_reset(monkeypatch):
    monkeypatch.setattr(ai_settings(), "rate_limit_per_minute", 2)

    assert burst("ocr:1", 4, limit=3) == [True, True, True, False]
    billing.reset_rate_store()
    assert burst("ocr:1", 3, limit=3) == [True, True, True]
    assert billing.rate_store_kind() == "memory"
    assert isinstance(billing.get_rate_store(), billing.MemoryRateStore)


def test_redis_minute_bucket_and_window_rollover(monkeypatch):
    clock = Clock()
    fake = FakeRedis()
    monkeypatch.setattr(billing, "time", clock)
    monkeypatch.setattr(settings, "redis_url", "redis://fake")
    monkeypatch.setattr(billing, "_store", billing.RedisRateStore(fake))
    monkeypatch.setattr(ai_settings(), "rate_limit_per_minute", 2)

    assert billing.rate_store_kind() == "redis"
    assert burst("u:1", 3) == [True, True, False]

    bucket = int(clock.now // WINDOW_S)
    key = f"rl:u:1:{bucket}"
    assert fake.data[key] == 3
    assert fake.expires == [(key, WINDOW_S)]

    clock.now += WINDOW_S + 1
    assert burst("u:1", 2) == [True, True]
    next_key = f"rl:u:1:{int(clock.now // WINDOW_S)}"
    assert fake.data[next_key] == 2
    assert fake.expires[-1] == (next_key, WINDOW_S)


def test_redis_errors_degrade_to_memory_once(monkeypatch, caplog):
    monkeypatch.setattr(settings, "redis_url", "redis://fake")
    monkeypatch.setattr(billing, "_store", billing.RedisRateStore(BrokenRedis()))
    monkeypatch.setattr(ai_settings(), "rate_limit_per_minute", 2)
    caplog.set_level(logging.WARNING, logger="app.ai.billing")

    assert burst("u:2", 3) == [True, True, False]
    assert billing._degraded is True
    assert [r.message for r in caplog.records].count(
        "rate limit store degraded to memory: RuntimeError"
    ) == 1

    assert burst("u:2", 1) == [False]
    assert [r.message for r in caplog.records].count(
        "rate limit store degraded to memory: RuntimeError"
    ) == 1


def test_store_selection_follows_redis_url(monkeypatch):
    assert billing.rate_store_kind() == "memory"
    assert isinstance(billing.get_rate_store(), billing.MemoryRateStore)

    billing.reset_rate_store()
    monkeypatch.setattr(settings, "redis_url", "redis://127.0.0.1:6399")
    assert billing.rate_store_kind() == "redis"
    assert isinstance(billing.get_rate_store(), billing.RedisRateStore)
