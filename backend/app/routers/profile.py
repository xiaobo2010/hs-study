import calendar
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, get_current_user
from app.db.engine import get_db
from app.models import (Asset, Attempt, ContentItem, KnowledgePoint, Mastery,
                        ReviewTask, UserProfile, VocabState, Word,
                        WritingFeedback, WritingVersion, WritingWork)
from app.schemas.profile import (CalendarDayOut, CalendarOut, MasteryGroupOut,
                                 MasteryItemOut, ProfileOut, ProfileUpdate, StudyStatsOut)

router = APIRouter(prefix="/profile", tags=["profile"])
TZ = ZoneInfo("Asia/Shanghai")
SUBJECTS = {"chinese": "语文", "math": "数学", "english": "英语"}


def _to_out(profile: UserProfile | None) -> ProfileOut:
    if profile is None:
        return ProfileOut()
    return ProfileOut(
        nickname=profile.nickname,
        avatar_url=profile.avatar_url,
        grade=profile.grade,
        province=profile.province,
        textbook=profile.textbook_version,
        daily_minutes=profile.daily_minutes,
        exam_date=profile.exam_date,
        subject_scopes=profile.subject_scopes,
    )


@router.get("", response_model=ProfileOut)
async def read_profile(
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProfileOut:
    profile = (
        await db.execute(select(UserProfile).where(UserProfile.user_id == user.id))
    ).scalar_one_or_none()
    return _to_out(profile)


@router.put("", response_model=ProfileOut)
async def update_profile(
    payload: ProfileUpdate,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProfileOut:
    if payload.avatar_url and payload.avatar_url.startswith("/api/v1/assets/"):
        asset = await db.scalar(select(Asset).where(
            Asset.id == int(payload.avatar_url.rsplit("/", 1)[1]), Asset.user_id == user.id
        ))
        if asset is None:
            raise HTTPException(404, "asset_not_found")
        if asset.mime not in {"image/png", "image/jpeg", "image/webp"}:
            raise HTTPException(422, "avatar_must_be_image")
    profile = await db.get(UserProfile, user.id)
    if profile is None:
        profile = UserProfile(user_id=user.id)
        db.add(profile)
    data = payload.model_dump(exclude_unset=True)
    if "textbook" in data:
        profile.textbook_version = data.pop("textbook")
    for key, value in data.items():
        setattr(profile, key, value)
    await db.commit()
    await db.refresh(profile)
    return _to_out(profile)


def _local_day(value: datetime) -> date:
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(TZ).date()


async def _activity(db: AsyncSession, user_id: int):
    completed: Counter = Counter()
    content_counts: Counter = Counter()
    attempts = (await db.scalars(select(Attempt).where(Attempt.user_id == user_id))).all()
    for attempt in attempts:
        day = _local_day(attempt.created_at)
        completed[day] += 1
        if attempt.content_item_id is not None:
            content_counts[(day, attempt.content_item_id)] += 1
    versions = (await db.scalars(select(WritingVersion).join(WritingWork).where(
        WritingWork.user_id == user_id, WritingVersion.text.is_not(None)
    ))).all()
    for version in versions:
        if version.text and version.text.strip():
            completed[_local_day(version.created_at)] += 1
    vocab = (await db.scalars(select(VocabState).where(VocabState.user_id == user_id))).all()
    for state in vocab:
        raw = (state.fsrs_state or {}).get("last_attempt_at")
        if raw:
            try:
                completed[_local_day(datetime.fromisoformat(raw))] += 1
            except (ValueError, TypeError):
                pass
    return completed, content_counts


@router.get("/stats", response_model=StudyStatsOut)
async def read_stats(user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    mistakes = (await db.execute(select(Attempt, ContentItem).outerjoin(
        ContentItem, Attempt.content_item_id == ContentItem.id
    ).where(Attempt.user_id == user.id, Attempt.correct.is_(False)))).all()
    mastery = (await db.scalars(select(Mastery).where(Mastery.user_id == user.id))).all()
    mastered = {row.knowledge_point_id for row in mastery if (row.evidence or {}).get("manualMastered")}
    mastered_count = sum(1 for _, item in mistakes if item and item.knowledge_point_ids
                          and item.knowledge_point_ids[0] in mastered)
    works = (await db.scalars(select(WritingWork).where(WritingWork.user_id == user.id))).all()
    feedbacks = (await db.execute(select(WritingWork.id, WritingFeedback).join(
        WritingVersion, WritingVersion.work_id == WritingWork.id
    ).join(WritingFeedback, WritingFeedback.version_id == WritingVersion.id).where(
        WritingWork.user_id == user.id
    ).order_by(WritingVersion.version_no, WritingFeedback.id))).all()
    latest_scores = {}
    for work_id, feedback in feedbacks:
        score = (feedback.score or {}).get("totalScore")
        maximum = (feedback.score or {}).get("totalMax")
        if isinstance(score, (int, float)) and isinstance(maximum, (int, float)) and maximum > 0:
            latest_scores[work_id] = max(0, min(60, score / maximum * 60))
    profile = await db.get(UserProfile, user.id)
    scopes = (profile.subject_scopes or {}) if profile else {}
    book = (scopes.get("english") or {}).get("wordBook") or "gaokao-3500"
    vocab = (await db.scalars(select(VocabState).join(Word).where(
        VocabState.user_id == user.id, Word.level == book
    ))).all()
    words_mastered = sum(1 for row in vocab if (row.fsrs_state or {}).get("reps", 0) > 1
                         and row.lapses == 0)
    completed, _ = await _activity(db, user.id)
    today = datetime.now(TZ).date()
    cursor = today if completed[today] else today - timedelta(days=1)
    streak = 0
    while completed[cursor]:
        streak += 1
        cursor -= timedelta(days=1)
    return StudyStatsOut(mistakes_total=len(mistakes), mistakes_mastered=mastered_count,
                         essay_total=len(works), essay_avg_score=round(sum(latest_scores.values()) / len(latest_scores), 2) if latest_scores else 0,
                         words_mastered=words_mastered, words_target=await db.scalar(select(func.count()).select_from(Word).where(Word.level == book)) or 0,
                         streak=streak)


@router.get("/mastery", response_model=list[MasteryGroupOut])
async def read_mastery(user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Attempt, ContentItem).join(
        ContentItem, Attempt.content_item_id == ContentItem.id
    ).where(Attempt.user_id == user.id, Attempt.correct.is_not(None),
            Attempt.created_at >= datetime.now(timezone.utc) - timedelta(days=30)))).all()
    totals: Counter = Counter()
    correct: Counter = Counter()
    for attempt, item in rows:
        for point_id in set(item.knowledge_point_ids or []):
            totals[point_id] += 1
            correct[point_id] += int(attempt.correct)
    points = (await db.scalars(select(KnowledgePoint).where(
        KnowledgePoint.id.in_(list(totals))
    ).order_by(KnowledgePoint.id))).all()
    groups = {key: MasteryGroupOut(key=key, name=name, items=[]) for key, name in SUBJECTS.items()}
    for point in points:
        if point.subject in groups:
            groups[point.subject].items.append(MasteryItemOut(name=point.name, mastery=round(100 * correct[point.id] / totals[point.id])))
    return list(groups.values())


@router.get("/calendar", response_model=CalendarOut)
async def read_calendar(month: str | None = Query(default=None, pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$"),
                        user: CurrentUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    today = datetime.now(TZ).date()
    month = month or today.strftime("%Y-%m")
    try:
        first = date.fromisoformat(month + "-01")
    except ValueError:
        raise HTTPException(422, "invalid_month") from None
    completed, _ = await _activity(db, user.id)
    due: Counter = Counter()
    tasks = (await db.scalars(select(ReviewTask).where(ReviewTask.user_id == user.id))).all()
    for task in tasks:
        if task.due_at is None or task.status not in {"pending", "done"}:
            continue
        day = _local_day(task.due_at)
        due[day] += 1
    days = []
    for number in range(1, calendar.monthrange(first.year, first.month)[1] + 1):
        day = first.replace(day=number)
        count = completed[day]
        planned = max(count, due[day])
        state = "future" if day > today else "done" if count and count == planned else "partial" if count else "none"
        days.append(CalendarDayOut(date=number, count=count, planned_count=planned, state=state))
    active = sum(day.count > 0 for day in days)
    total = sum(day.count for day in days)
    return CalendarOut(month=month, days=days, summary=f"本月已学习 {active} 天，完成 {total} 项任务。")
