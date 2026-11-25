from __future__ import annotations

from typing import Any, Literal

from pydantic import ConfigDict, Field, field_validator

from app.schemas.common import APIModel, to_camel

MaterialMatchStatus = Literal[
    "ok",
    "unconfigured",
    "model_mismatch",
    "index_empty",
    "pending",
    "unavailable",
    "not_requested",
]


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


class MaterialMatchIn(APIModel):
    text: str = Field(min_length=1, max_length=500)
    scope: Literal["all", "personal", "public"] = "all"
    limit: int = Field(default=8, ge=1, le=10)

    @field_validator("text")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("text must not be blank")
        return stripped


class MaterialMatchOut(APIModel):
    material_id: str
    scope: Literal["personal", "public"]
    matched_by: Literal["literal", "semantic"]
    title: str
    type: str
    snippet: str
    source: str | None = None
    verification: str | None = None
    dense_score: float | None = None
    rerank_score: float | None = None


class MaterialMatchMeta(APIModel):
    degraded: bool
    degraded_reason: str | None = None
    personal_status: MaterialMatchStatus
    public_status: MaterialMatchStatus


class MaterialMatchResponse(APIModel):
    matches: list[MaterialMatchOut]
    meta: MaterialMatchMeta
