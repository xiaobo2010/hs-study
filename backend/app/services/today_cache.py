import time
from collections import OrderedDict
from datetime import date, datetime, time as dt_time, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

from app.schemas.today import TodayBundleOut

TZ = ZoneInfo("Asia/Shanghai")
CACHE_TTL_SECONDS = 300
CACHE_MAX_ENTRIES = 512


class _CacheEntry(NamedTuple):
    bundle: TodayBundleOut
    expires_at: float
    day: date


_entries: OrderedDict[int, _CacheEntry] = OrderedDict()
_epoch = 0


def current_epoch() -> int:
    return _epoch


def _deadline(now: datetime, monotonic_now: float) -> float:
    local = now.astimezone(TZ)
    midnight = datetime.combine(local.date() + timedelta(days=1), dt_time.min, tzinfo=TZ)
    until_midnight = max((midnight - local).total_seconds(), 0.0)
    return monotonic_now + min(float(CACHE_TTL_SECONDS), until_midnight)


def _purge_expired(monotonic_now: float) -> None:
    expired = [
        user_id for user_id, entry in _entries.items() if entry.expires_at <= monotonic_now
    ]
    for user_id in expired:
        _entries.pop(user_id, None)


def get_cached_bundle(user_id: int, now: datetime) -> TodayBundleOut | None:
    entry = _entries.get(user_id)
    if entry is None:
        return None
    if entry.day != now.astimezone(TZ).date() or entry.expires_at <= time.monotonic():
        _entries.pop(user_id, None)
        return None
    _entries.move_to_end(user_id)
    return entry.bundle


def store_bundle(
    user_id: int, now: datetime, bundle: TodayBundleOut, epoch: int
) -> bool:
    if epoch != _epoch:
        return False
    monotonic_now = time.monotonic()
    _purge_expired(monotonic_now)
    _entries[user_id] = _CacheEntry(
        bundle, _deadline(now, monotonic_now), now.astimezone(TZ).date()
    )
    _entries.move_to_end(user_id)
    while len(_entries) > CACHE_MAX_ENTRIES:
        _entries.popitem(last=False)
    return True


def invalidate(user_id: int | None = None) -> None:
    global _epoch
    _epoch += 1
    if user_id is None:
        _entries.clear()
    else:
        _entries.pop(user_id, None)
