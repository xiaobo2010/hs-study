from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.schemas.common import APIModel

CoachRefKind = Literal["composition_work", "word", "problem"]
CoachSeedRole = Literal["user", "assistant"]


class CoachContextRefIn(APIModel):
    kind: CoachRefKind
    id: int


class CoachPageContextIn(APIModel):
    subject: str | None = Field(default=None, max_length=32)
    title: str = Field(min_length=1, max_length=255)
    source: str | None = Field(default=None, max_length=255)


class CoachChatIn(APIModel):
    content: str | None = Field(default=None, min_length=1, max_length=4000)
    context_ref: CoachContextRefIn | None = None
    page_context: CoachPageContextIn | None = None
    use_memory: bool = True


class CoachMessageSeedIn(APIModel):
    role: CoachSeedRole
    content: str = Field(min_length=1, max_length=4000)


class CoachSessionCreateIn(APIModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    messages: list[CoachMessageSeedIn] | None = None


class CoachSessionPatchIn(APIModel):
    title: str = Field(min_length=1, max_length=255)


class CoachLastMessageOut(APIModel):
    role: str
    content: str


class CoachSessionOut(APIModel):
    id: int
    title: str
    message_count: int
    last_message: CoachLastMessageOut | None
    created_at: datetime
    updated_at: datetime


class CoachMessageOut(APIModel):
    id: int
    role: str
    content: str
    meta: dict | None
    created_at: datetime


class CoachSessionDetailOut(APIModel):
    id: int
    title: str
    messages: list[CoachMessageOut]
    created_at: datetime
    updated_at: datetime


class CoachChatMetaOut(APIModel):
    prompt_version: str
    request_id: str
    session_id: int
    user_message_id: int | None
    assistant_message_id: int


def to_coach_message_out(message) -> CoachMessageOut:
    return CoachMessageOut(
        id=message.id,
        role=message.role,
        content=message.content,
        meta=message.meta,
        created_at=message.created_at,
    )
