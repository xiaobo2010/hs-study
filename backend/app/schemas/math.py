from datetime import date as CalendarDate
from datetime import datetime
from typing import Annotated

from pydantic import Field, StringConstraints, field_validator

from app.schemas.common import APIModel


class DailyProblemOut(APIModel):
    id: int
    title: str
    stem: str


class DailyOut(APIModel):
    date: CalendarDate
    problem: DailyProblemOut | None


class DailyAttemptIn(APIModel):
    date: CalendarDate
    problem_id: int = Field(gt=0, strict=True)
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]

    @field_validator("date", mode="before")
    @classmethod
    def parse_calendar_date(cls, value: object) -> CalendarDate:
        if isinstance(value, str):
            parsed = CalendarDate.fromisoformat(value)
            if parsed.isoformat() == value:
                return parsed
        raise ValueError("expected YYYY-MM-DD")


class DailyAttemptOut(APIModel):
    correct: bool
    expected_answer: str
    explanation: str | None


class DiagnoseIn(APIModel):
    text: str | None = None
    image_asset_id: int | None = None


class SolutionGradeIn(APIModel):
    problem_text: str | None = Field(default=None, max_length=6000, strict=True)
    answer_asset_id: Annotated[
        str, StringConstraints(strict=True, pattern=r"^[1-9][0-9]{0,18}$", max_length=19)
    ]
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=255, strict=True)

    @field_validator("answer_asset_id")
    @classmethod
    def validate_asset_id(cls, value: str) -> str:
        if int(value) > 9223372036854775807:
            raise ValueError("asset id out of range")
        return value


class VariantGenerateIn(APIModel):
    source_item_id: int


class VariantOut(APIModel):
    id: str
    label: str
    stem: str
    hint: str
    kind: str = "variant_isomorphic"
    verification_status: str = "pending"
    source_item_id: int | None = None


class MistakeOut(APIModel):
    id: str
    stem: str
    knowledge: str
    error_type: str
    status: str
    date: str
    analysis: str


class MistakeAttemptIn(APIModel):
    answer: str
    hint_used: bool = False
    duration_s: int | None = None


class MistakeAttemptOut(APIModel):
    attempt_id: int
    correct: bool
    mastery: int | None = None
    next_review_at: datetime | None = None
    analysis: str = ""


class VariantAttemptOut(APIModel):
    attempt_id: int
    correct: bool
    mastery: int | None = None
    next_review_at: datetime | None = None
    analysis: str = ""


class MasteredOut(APIModel):
    acknowledged: bool
    note: str
