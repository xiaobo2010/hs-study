from datetime import datetime

from app.schemas.common import APIModel


class JobOut(APIModel):
    id: int
    kind: str
    status: str
    params: dict | None = None
    result: dict | None = None
    prompt_version: str | None = None
    created_at: datetime
    updated_at: datetime


class JobAccepted(APIModel):
    job_id: int
    status: str
