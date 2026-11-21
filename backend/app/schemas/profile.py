from datetime import date
import re
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.common import APIModel


class ProfileUpdate(APIModel):
    nickname: str | None = Field(default=None, max_length=40)
    avatar_url: str | None = None

    @field_validator("nickname", mode="before")
    @classmethod
    def normalize_nickname(cls, value):
        return value.strip() or None if isinstance(value, str) else value

    @field_validator("avatar_url")
    @classmethod
    def validate_avatar(cls, value):
        if value is None or value == "":
            return None
        if not re.fullmatch(r"(?:/api/v1/assets/[1-9][0-9]*|builtin:avatar-[1-6])", value):
            raise ValueError("头像必须为本站图片或内置头像")
        return value
    grade: str | None = None
    province: str | None = None
    textbook: str | None = None
    daily_minutes: int | None = None
    exam_date: date | None = None
    subject_scopes: dict | None = None


class ProfileOut(APIModel):
    nickname: str | None = None
    avatar_url: str | None = None
    grade: str | None = None
    province: str | None = None
    textbook: str | None = None
    daily_minutes: int = 45
    exam_date: date | None = None
    subject_scopes: dict | None = None


class StudyStatsOut(APIModel):
    mistakes_total: int = 0
    mistakes_mastered: int = 0
    essay_total: int = 0
    essay_avg_score: float = 0
    words_mastered: int = 0
    words_target: int = 0
    streak: int = 0


class MasteryItemOut(APIModel):
    name: str
    mastery: int


class MasteryGroupOut(APIModel):
    key: str
    name: str
    items: list[MasteryItemOut]


class CalendarDayOut(APIModel):
    date: int
    count: int
    state: Literal["done", "partial", "none", "future"]
    planned_count: int


class CalendarOut(APIModel):
    month: str
    days: list[CalendarDayOut]
    summary: str
