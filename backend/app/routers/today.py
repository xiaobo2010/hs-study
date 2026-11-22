import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, apply_user_scope, get_current_user
from app.db.engine import get_db
from app.models import Attempt, ReviewTask, VocabState, WritingVersion, WritingWork
from app.schemas.today import (
    ActivityCountsOut,
    TaskCompleteOut,
    TodayActivityOut,
    TodayBundleOut,
    TodayTaskOut,
)

router = APIRouter(prefix="/today", tags=["today"])

TZ = ZoneInfo("Asia/Shanghai")
CACHE_TTL_SECONDS = 300
STREAK_CAP = 60

SUBJECT_META = {
    "chinese": ("语文复习", "到期默写与错题变式", "/chinese/dictation"),
    "math": ("数学复习", "错题变式与知识点巩固", "/math/mistakes"),
    "english": ("英语复习", "到期词汇与训练组卷", "/english/words"),
}
DEFAULT_META = ("今日复习", "按学习计划到期任务", "/")

_cache: dict[int, tuple[TodayBundleOut, float]] = {}


def clear_today_cache(user_id: int | None = None) -> None:
    if user_id is None:
        _cache.clear()
    else:
        _cache.pop(user_id, None)


def _shanghai_date(value: datetime) -> date:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(TZ).date()


def _streak(days: set[date], today: date) -> int:
    if today in days:
        cursor = today
    elif today - timedelta(days=1) in days:
        cursor = today - timedelta(days=1)
    else:
        return 0
    count = 0
    while count < STREAK_CAP and cursor in days:
        count += 1
        cursor -= timedelta(days=1)
    return count


async def _load_word_activity(
    db: AsyncSession, user: CurrentUser, today: date
) -> tuple[set[date], int, int]:
    stmt = apply_user_scope(select(VocabState.fsrs_state), VocabState, user)
    rows = (await db.execute(stmt)).scalars().all()
    days: set[date] = set()
    done_today = 0
    total = 0
    for fsrs in rows:
        if not isinstance(fsrs, dict):
            continue
        try:
            day = _shanghai_date(datetime.fromisoformat(fsrs.get("last_attempt_at")))
        except (TypeError, ValueError, OverflowError):
            continue
        days.add(day)
        total += 1
        if day == today:
            done_today += 1
    return days, done_today, total


async def _load_activity(db: AsyncSession, user: CurrentUser, today: date) -> tuple[set[date], int]:
    stmt = apply_user_scope(select(Attempt.created_at), Attempt, user)
    rows = (await db.execute(stmt)).scalars().all()
    days = {_shanghai_date(row) for row in rows if row is not None}
    word_days, done_today, _ = await _load_word_activity(db, user, today)
    return days | word_days, done_today


async def _due_word_count(db: AsyncSession, user: CurrentUser, now: datetime) -> int:
    count = await db.scalar(
        select(func.count())
        .select_from(VocabState)
        .where(
            VocabState.user_id == user.id,
            or_(VocabState.due_at.is_(None), VocabState.due_at <= now),
        )
    )
    return int(count or 0)


async def _activity_counts(db: AsyncSession, user: CurrentUser, today: date) -> TodayActivityOut:
    start = datetime.combine(today, datetime.min.time(), tzinfo=TZ).astimezone(timezone.utc)
    end = datetime.combine(
        today + timedelta(days=1), datetime.min.time(), tzinfo=TZ
    ).astimezone(timezone.utc)
    start_bound: datetime | str = start
    end_bound: datetime | str = end
    if db.get_bind().dialect.name == "sqlite":
        start_bound = start.strftime("%Y-%m-%d %H:%M:%S")
        end_bound = end.strftime("%Y-%m-%d %H:%M:%S")
    attempt_total, attempt_today = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(Attempt.created_at >= start_bound, Attempt.created_at < end_bound),
            ).where(Attempt.user_id == user.id)
        )
    ).one()
    writing_total, writing_today = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(
                    WritingVersion.created_at >= start_bound, WritingVersion.created_at < end_bound
                ),
            )
            .select_from(WritingVersion)
            .join(WritingWork, WritingWork.id == WritingVersion.work_id)
            .where(
                WritingWork.user_id == user.id,
                WritingVersion.text.is_not(None),
                func.length(func.trim(WritingVersion.text, " \t\n\r")) > 0,
            )
        )
    ).one()
    _, words_today, words_total = await _load_word_activity(db, user, today)
    return TodayActivityOut(
        today=ActivityCountsOut(
            attempts=attempt_today,
            words=words_today,
            writing_versions=writing_today,
        ),
        total=ActivityCountsOut(
            attempts=attempt_total,
            words=words_total,
            writing_versions=writing_total,
        ),
    )


async def _build_bundle(db: AsyncSession, user: CurrentUser, now: datetime) -> TodayBundleOut:
    today = _shanghai_date(now)
    stmt = apply_user_scope(select(ReviewTask), ReviewTask, user).where(ReviewTask.status == "pending")
    tasks = (await db.execute(stmt)).scalars().all()
    groups: dict[str, int] = {}
    for task in tasks:
        if task.due_at is not None:
            due_at = task.due_at if task.due_at.tzinfo else task.due_at.replace(tzinfo=timezone.utc)
            if due_at > now:
                continue
        groups[task.subject] = groups.get(task.subject, 0) + 1
    activity_days, word_done_today = await _load_activity(db, user, today)
    due_words = await _due_word_count(db, user, now)
    if due_words or word_done_today:
        groups["english"] = groups.get("english", 0) + due_words + word_done_today
    done_counts: dict[str, int] = {"english": word_done_today} if "english" in groups else {}
    result: list[TodayTaskOut] = []
    for subject, count in groups.items():
        title, detail, route = SUBJECT_META.get(subject, DEFAULT_META)
        result.append(
            TodayTaskOut(
                id=f"review-{subject}",
                subject=subject,
                title=title,
                detail=detail,
                count=count,
                done_count=done_counts.get(subject, 0),
                route=route,
            )
        )
    recent_days = [today - timedelta(days=offset) in activity_days for offset in range(6, -1, -1)]
    return TodayBundleOut(
        tasks=result,
        streak=_streak(activity_days, today),
        recent_days=recent_days,
        generated_at=now,
    )


@router.get("/tasks", response_model=TodayBundleOut)
async def list_tasks(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TodayBundleOut:
    now = datetime.now(timezone.utc)
    today = _shanghai_date(now)
    cached = _cache.get(user.id)
    if (
        cached is not None
        and cached[1] > time.monotonic()
        and _shanghai_date(cached[0].generated_at) == today
    ):
        bundle = cached[0]
    else:
        bundle = await _build_bundle(db, user, now)
        _cache[user.id] = (bundle, time.monotonic() + CACHE_TTL_SECONDS)
    activity = await _activity_counts(db, user, today)
    return bundle.model_copy(update={"activity": activity})


@router.post("/tasks/{task_id}/complete", response_model=TaskCompleteOut)
async def complete_task(
    task_id: str,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TaskCompleteOut:
    if not task_id.startswith("review-"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="task_not_found")
    subject = task_id.removeprefix("review-")
    if not subject:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="task_not_found")
    if subject == "english":
        now = datetime.now(timezone.utc)
        due_words = await _due_word_count(db, user, now)
        _, done_today, _ = await _load_word_activity(db, user, _shanghai_date(now))
        if due_words > 0:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="task_requires_learning")
        if done_today == 0:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="task_not_found")
    stmt = (
        update(ReviewTask)
        .where(ReviewTask.user_id == user.id, ReviewTask.subject == subject, ReviewTask.status == "pending")
        .values(status="done")
    )
    result = await db.execute(stmt)
    await db.commit()
    clear_today_cache(user.id)
    return TaskCompleteOut(id=task_id, done=True, completed=result.rowcount or 0)
