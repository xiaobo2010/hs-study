from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ContentItem

SHANGHAI = ZoneInfo("Asia/Shanghai")
DAILY_QUESTION_FORMAT = "daily_short_answer"


def shanghai_day() -> date:
    return datetime.now(SHANGHAI).date()


@dataclass(frozen=True)
class DailyProblem:
    id: int
    title: str
    stem: str
    expected_answer: str
    explanation: str | None


def _text(data: object, key: str) -> str | None:
    value = data.get(key) if isinstance(data, dict) else None
    return (value.strip() or None) if isinstance(value, str) else None


async def select_daily_problem(db: AsyncSession, day: date) -> DailyProblem | None:
    items = await db.scalars(
        select(ContentItem)
        .where(
            ContentItem.subject == "math",
            ContentItem.kind == "exercise",
            ContentItem.source_type == "bank",
            ContentItem.created_by.is_(None),
            ContentItem.verification_status == "verified",
            ContentItem.stem["question_format"].as_string() == DAILY_QUESTION_FORMAT,
        )
        .order_by(ContentItem.id)
    )
    problems = []
    for item in items:
        title = _text(item.stem, "title")
        stem = _text(item.stem, "text")
        answer = _text(item.answer, "text")
        if not title or not stem or not answer or len(answer) > 200:
            continue
        problems.append(DailyProblem(item.id, title, stem, answer, _text(item.explanation, "text")))
    return problems[day.toordinal() % len(problems)] if problems else None
