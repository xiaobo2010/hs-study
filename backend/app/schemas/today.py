from datetime import datetime

from app.schemas.common import APIModel


class TodayTaskOut(APIModel):
    id: str
    subject: str
    title: str
    detail: str
    count: int
    done_count: int
    route: str


class TodayBundleOut(APIModel):
    tasks: list[TodayTaskOut]
    streak: int
    recent_days: list[bool]
    generated_at: datetime


class TaskCompleteOut(APIModel):
    id: str
    done: bool
    completed: int
