from typing import Literal

from pydantic import Field, field_validator

from app.schemas.common import APIModel

PlanGate = Literal["free", "premium", "owner"]


class AiModelCreate(APIModel):
    name: str = Field(min_length=1, max_length=128)
    display_name: str | None = Field(default=None, max_length=128)
    rate: float = Field(gt=0)
    min_plan: PlanGate | None = None
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name must not be empty")
        return value


class AiModelPatch(APIModel):
    rate: float | None = Field(default=None, gt=0)
    min_plan: PlanGate | None = None
    display_name: str | None = Field(default=None, max_length=128)
    enabled: bool | None = None


class AiProviderCreate(APIModel):
    name: str = Field(min_length=1, max_length=64)
    base_url: str = Field(min_length=1, max_length=512)
    api_key: str = Field(min_length=1, max_length=4096)

    @field_validator("name", "base_url", "api_key")
    @classmethod
    def strip_values(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be empty")
        return value


class AiProviderPatch(APIModel):
    enabled: bool | None = None
    priority: int | None = Field(default=None, ge=-100000, le=100000)
    name: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("name must not be empty")
        return value


class AiProviderKeyRotate(APIModel):
    api_key: str = Field(min_length=1, max_length=4096)

    @field_validator("api_key")
    @classmethod
    def clean_key(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("api key must not be empty")
        return value


class AiKeyPatch(APIModel):
    enabled: bool | None = None
    expires_at: str | None = None
