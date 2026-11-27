from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, field_validator

from app.schemas.common import APIModel

DraftStatus = Literal["draft", "validated", "conflict", "applied"]
DraftOrigin = Literal["manual", "ai_candidate"]


class DraftCreateIn(APIModel):
    title: str = Field(min_length=1, max_length=255)
    revision: str = Field(min_length=1, max_length=64)
    records: list[Any] = Field(default_factory=list)
    capture_ids: list[int] = Field(default_factory=list, max_length=20)
    notes: str | None = Field(default=None, max_length=20_000)
    origin: DraftOrigin = "manual"

    @field_validator("title", "revision")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("blank_value")
        return cleaned

    @field_validator("capture_ids")
    @classmethod
    def validate_capture_ids(cls, value: list[int]) -> list[int]:
        if any(
            isinstance(item, bool) or item <= 0 or item > 2_147_483_647 for item in value
        ):
            raise ValueError("invalid_capture_id")
        return value


class DraftUpdateIn(APIModel):
    expected_version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=255)
    revision: str | None = Field(default=None, min_length=1, max_length=64)
    records: list[Any] | None = None
    capture_ids: list[int] | None = Field(default=None, max_length=20)
    notes: str | None = Field(default=None, max_length=20_000)

    @field_validator("title", "revision")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("blank_value")
        return cleaned

    @field_validator("capture_ids")
    @classmethod
    def validate_optional_capture_ids(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if any(
            isinstance(item, bool) or item <= 0 or item > 2_147_483_647 for item in value
        ):
            raise ValueError("invalid_capture_id")
        return value


class DraftVersionIn(APIModel):
    expected_version: int = Field(ge=1)


class DraftClaimIn(APIModel):
    pass


class DraftApplyIn(APIModel):
    expected_version: int = Field(ge=1)
    preview_token: str = Field(min_length=1, max_length=512)
    confirm_revision: str = Field(min_length=1, max_length=64)

    @field_validator("preview_token", "confirm_revision")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("blank_value")
        return cleaned
