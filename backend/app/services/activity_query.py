from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import Date, DateTime, Integer, and_, case, cast, func, literal, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Attempt, VocabState

TZ = ZoneInfo("Asia/Shanghai")
STREAK_CAP = 60

SQLITE_FULL_ISO = (
    "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]"
    "[T ][0-9][0-9]:[0-9][0-9]:[0-9][0-9]*"
)
SQLITE_DATE_ISO = "[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]"
PG_ISO = (
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"([T ][0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?"
    r"(Z|[+-][0-9]{2}:?[0-9]{2})?)?$"
)
PG_HAS_TIME = r"[T ]"
PG_HAS_ZONE = r"(Z|[+-][0-9]{2}:?[0-9]{2})$"


def _dialect(db: AsyncSession) -> str:
    return db.get_bind().dialect.name


def _sqlite_vocab_day():
    timestamp = func.json_extract(VocabState.fsrs_state, "$.last_attempt_at")
    is_string = func.json_type(VocabState.fsrs_state, "$.last_attempt_at") == "text"
    date_part = func.substr(timestamp, 1, 10)
    structure = or_(
        timestamp.op("GLOB")(SQLITE_FULL_ISO),
        timestamp.op("GLOB")(SQLITE_DATE_ISO),
    )
    date_valid = func.date(date_part) == date_part
    time_valid = and_(
        cast(func.substr(timestamp, 12, 2), Integer) <= 23,
        cast(func.substr(timestamp, 15, 2), Integer) <= 59,
        cast(func.substr(timestamp, 18, 2), Integer) <= 59,
    )
    parsed = func.datetime(
        func.strftime("%Y-%m-%d %H:%M:%S", timestamp), "+8 hours"
    )
    valid = and_(is_string, structure, date_valid, time_valid, parsed.is_not(None))
    return case((valid, func.date(parsed)), else_=None)


def _postgres_vocab_day():
    state = cast(VocabState.fsrs_state, JSONB)
    timestamp = state.op("->>")("last_attempt_at")
    is_string = func.jsonb_typeof(state.op("->")("last_attempt_at")) == "string"
    structure = timestamp.op("~")(PG_ISO)
    has_time = timestamp.op("~")(PG_HAS_TIME)
    has_zone = has_time & timestamp.op("~")(PG_HAS_ZONE)
    normalized = case(
        (has_zone, timestamp),
        (has_time, timestamp + literal("+00:00")),
        else_=timestamp + literal("T00:00:00+00:00"),
    )
    valid = and_(
        is_string,
        structure,
        func.pg_input_is_valid(normalized, "timestamptz"),
    )
    day = cast(
        func.timezone(
            "Asia/Shanghai",
            cast(normalized, DateTime(timezone=True)),
        ),
        Date,
    )
    return case((valid, day), else_=None)


def _vocab_day(dialect: str):
    if dialect == "postgresql":
        return _postgres_vocab_day()
    return _sqlite_vocab_day()


def _as_date(value: date | str | None) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _day_value(dialect: str, day: date) -> date | str:
    return day.isoformat() if dialect == "sqlite" else day


async def attempt_days(db: AsyncSession, user_id: int, today: date) -> set[date]:
    dialect = _dialect(db)
    start = datetime.combine(
        today - timedelta(days=STREAK_CAP), time.min, tzinfo=TZ
    ).astimezone(timezone.utc)
    if dialect == "postgresql":
        day = cast(func.timezone("Asia/Shanghai", Attempt.created_at), Date)
    else:
        day = func.date(
            func.datetime(
                func.strftime("%Y-%m-%d %H:%M:%S", Attempt.created_at),
                "+8 hours",
            )
        )
    stmt = (
        select(day)
        .where(Attempt.user_id == user_id, Attempt.created_at >= start)
        .distinct()
    )
    rows = (await db.execute(stmt)).scalars().all()
    return {_as_date(row) for row in rows if _as_date(row) is not None}


async def load_word_activity(
    db: AsyncSession, user_id: int, today: date
) -> tuple[set[date], int, int]:
    dialect = _dialect(db)
    day = _vocab_day(dialect)
    today_value = _day_value(dialect, today)
    window_start = _day_value(dialect, today - timedelta(days=STREAK_CAP))
    base = (VocabState.user_id == user_id, day.is_not(None))
    total = await db.scalar(
        select(func.count()).select_from(VocabState).where(*base)
    )
    done_today = await db.scalar(
        select(func.count())
        .select_from(VocabState)
        .where(*base, day == today_value)
    )
    rows = (
        await db.execute(
            select(day)
            .where(*base, day >= window_start)
            .distinct()
        )
    ).scalars().all()
    days = {_as_date(row) for row in rows if _as_date(row) is not None}
    return days, int(done_today or 0), int(total or 0)


async def load_activity(
    db: AsyncSession, user_id: int, today: date
) -> tuple[set[date], int]:
    days = await attempt_days(db, user_id, today)
    word_days, done_today, _ = await load_word_activity(db, user_id, today)
    return days | word_days, done_today
