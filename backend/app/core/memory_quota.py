"""记忆条目数套餐限额：已拍板 2026-11-20，可配置。

Owner 不限（None）。M2 路由接线时在同一事务内做容量检查。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User

MEMORY_LIMIT_FREE = 200
MEMORY_LIMIT_PREMIUM = 5000
MEMORY_LIMIT_ULTRA = 10000
MEMORY_LIMIT_OWNER: int | None = None


def limit_for(plan: str | None) -> int | None:
    if plan == "owner":
        return MEMORY_LIMIT_OWNER
    if plan == "ultra":
        return MEMORY_LIMIT_ULTRA
    if plan == "premium":
        return MEMORY_LIMIT_PREMIUM
    return MEMORY_LIMIT_FREE


async def lock_memory_quota(db: AsyncSession, user_id: int) -> None:
    """PostgreSQL 下锁用户行，串行化同用户容量检查与条目插入。"""
    bind = db.bind
    if bind is None or bind.dialect.name != "postgresql":
        return
    await db.execute(select(User.id).where(User.id == user_id).with_for_update())
