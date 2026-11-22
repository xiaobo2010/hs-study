from datetime import datetime

from pydantic import Field

from app.schemas.common import APIModel


class TodayTaskOut(APIModel):
    id: str
    subject: str
    title: str
    detail: str
    count: int
    done_count: int
    route: str


class ActivityCountsOut(APIModel):
    attempts: int = 0
    words: int = 0
    writing_versions: int = 0


class TodayActivityOut(APIModel):
    today: ActivityCountsOut = Field(default_factory=ActivityCountsOut)
    total: ActivityCountsOut = Field(default_factory=ActivityCountsOut)


class TodayBundleOut(APIModel):
    tasks: list[TodayTaskOut]
    streak: int
    recent_days: list[bool]
    generated_at: datetime
    activity: TodayActivityOut = Field(default_factory=TodayActivityOut)


class TaskCompleteOut(APIModel):
    id: str
    done: bool
    completed: int
