from __future__ import annotations

import asyncio
import time
from contextlib import suppress

from sqlalchemy import text

from app.core.config import settings
from app.db.engine import SessionLocal


async def database_ready() -> bool:
    try:
        async with asyncio.timeout(max(0.1, settings.readiness_timeout_seconds)):
            async with SessionLocal() as db:
                return await db.scalar(text("SELECT 1")) == 1
    except Exception:
        return False


async def redis_ready() -> bool:
    if not settings.redis_url:
        return True
    from redis.asyncio import Redis

    client = Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=max(0.1, settings.readiness_timeout_seconds),
        socket_timeout=max(0.1, settings.readiness_timeout_seconds),
    )
    try:
        async with asyncio.timeout(max(0.1, settings.readiness_timeout_seconds)):
            return bool(await client.ping())
    except Exception:
        return False
    finally:
        with suppress(Exception):
            await client.aclose()


async def check_readiness(worker_task: asyncio.Task | None) -> dict:
    from app.workers import SWEEP_INTERVAL_S, worker_health

    database, redis = await asyncio.gather(database_ready(), redis_ready())
    worker = worker_health()
    sweep = worker.get("last_sweep_monotonic")
    recent = sweep is not None and time.monotonic() - sweep <= max(15.0, SWEEP_INTERVAL_S * 3)
    checks = {
        "database": database,
        "redis": redis,
        "worker": bool(worker_task is not None and not worker_task.done() and worker.get("running") and recent),
    }
    return {
        "status": "ready" if all(checks.values()) else "not_ready",
        "checks": checks,
        "redisRequired": bool(settings.redis_url),
    }
