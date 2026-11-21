from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.common import APIModel


class MathNoteCreate(APIModel):
    knowledge_code: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1, max_length=20000)


class MathNoteUpdate(APIModel):
    knowledge_code: str | None = Field(default=None, min_length=1, max_length=64)
    title: str | None = Field(default=None, min_length=1, max_length=255)
    content: str | None = Field(default=None, min_length=1, max_length=20000)


class MathNoteOut(APIModel):
    id: int
    knowledge_code: str
    title: str
    content: str
    created_at: datetime
    updated_at: datetime


def to_math_note_out(note) -> MathNoteOut:
    return MathNoteOut(
        id=note.id,
        knowledge_code=note.knowledge_code,
        title=note.title,
        content=note.content,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )
