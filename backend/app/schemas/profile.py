from datetime import date

from app.schemas.common import APIModel


class ProfileUpdate(APIModel):
    grade: str | None = None
    province: str | None = None
    textbook: str | None = None
    daily_minutes: int | None = None
    exam_date: date | None = None
    subject_scopes: dict | None = None


class ProfileOut(APIModel):
    grade: str | None = None
    province: str | None = None
    textbook: str | None = None
    daily_minutes: int = 45
    exam_date: date | None = None
    subject_scopes: dict | None = None
