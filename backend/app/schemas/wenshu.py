from __future__ import annotations

from typing import Any

from pydantic import ConfigDict, Field

from app.schemas.common import APIModel, to_camel


class WenshuMeIn(APIModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="allow",
    )

    fav: list[str] = Field(default_factory=list, max_length=2000)
    my_cards: list[dict[str, Any]] = Field(default_factory=list, max_length=1000)
    my_essays: list[dict[str, Any]] = Field(default_factory=list, max_length=500)
    my_passages: list[dict[str, Any]] = Field(default_factory=list, max_length=500)
    notes: dict[str, Any] = Field(default_factory=dict)
    drafts: dict[str, Any] = Field(default_factory=dict)
    practice: dict[str, Any] = Field(default_factory=dict)
    question_drafts: dict[str, Any] = Field(default_factory=dict)
    langup: dict[str, Any] = Field(default_factory=dict)
    read: list[str] = Field(default_factory=list, max_length=5000)
    version: int | None = Field(default=None, ge=0, strict=True)
