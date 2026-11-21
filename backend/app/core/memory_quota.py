"""记忆条目数套餐限额：已拍板 2026-11-20，可配置。

Owner 不限（None）。M2 路由接线时在同一事务内做容量检查。
"""

from __future__ import annotations

MEMORY_LIMIT_FREE = 200
MEMORY_LIMIT_PREMIUM = 5000
MEMORY_LIMIT_OWNER: int | None = None


def limit_for(plan: str | None) -> int | None:
    if plan == "owner":
        return MEMORY_LIMIT_OWNER
    if plan == "premium":
        return MEMORY_LIMIT_PREMIUM
    return MEMORY_LIMIT_FREE
