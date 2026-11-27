from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.common import APIModel

PlanGate = Literal["free", "premium", "ultra", "owner"]
ModelCapability = Literal["text", "vision", "reasoning", "thinking_toggle"]

_REASONING_EFFORT_MAX = 32


def _dedupe(values: list[str]) -> list[str]:
    result: list[str] = []
    for value in values:
        if value not in result:
            result.append(value)
    return result


def _clean_efforts(values: list[str]) -> list[str]:
    cleaned: list[str] = []
    for value in values:
        item = value.strip()
        if not item or len(item) > _REASONING_EFFORT_MAX:
            raise ValueError("reasoning efforts must be non-empty short strings")
        if item not in cleaned:
            cleaned.append(item)
    return cleaned


class AiModelCreate(APIModel):
    name: str = Field(min_length=1, max_length=128)
    display_name: str | None = Field(default=None, max_length=128)
    provider_id: int = Field(gt=0)
    upstream_name: str = Field(min_length=1, max_length=128)
    context_window: int | None = Field(default=None, gt=0)
    max_output_tokens: int | None = Field(default=None, gt=0)
    capabilities: list[ModelCapability] = Field(default_factory=list)
    reasoning_efforts: list[str] = Field(default_factory=list)
    default_reasoning_effort: str | None = Field(default=None, max_length=_REASONING_EFFORT_MAX)
    rate: float = Field(gt=0)
    min_plan: PlanGate | None = None
    enabled: bool = True

    @field_validator("name", "upstream_name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be empty")
        return value

    @field_validator("reasoning_efforts")
    @classmethod
    def clean_efforts(cls, value: list[str]) -> list[str]:
        return _clean_efforts(value)

    @field_validator("capabilities")
    @classmethod
    def dedupe_capabilities(cls, value: list[str]) -> list[str]:
        return _dedupe(value)

    @model_validator(mode="after")
    def validate_reasoning(self):
        if self.default_reasoning_effort is not None:
            effort = self.default_reasoning_effort.strip()
            if not effort:
                raise ValueError("default reasoning effort must not be empty")
            if "reasoning" not in self.capabilities:
                raise ValueError("default reasoning effort requires the reasoning capability")
            if self.reasoning_efforts and effort not in self.reasoning_efforts:
                raise ValueError("default reasoning effort must be one of reasoningEfforts")
            self.default_reasoning_effort = effort
        return self


class AiModelPatch(APIModel):
    rate: float | None = Field(default=None, gt=0)
    min_plan: PlanGate | None = None
    display_name: str | None = Field(default=None, max_length=128)
    enabled: bool | None = None
    provider_id: int | None = Field(default=None, gt=0)
    upstream_name: str | None = Field(default=None, min_length=1, max_length=128)
    context_window: int | None = Field(default=None, gt=0)
    max_output_tokens: int | None = Field(default=None, gt=0)
    capabilities: list[ModelCapability] | None = None
    reasoning_efforts: list[str] | None = None
    default_reasoning_effort: str | None = Field(default=None, max_length=_REASONING_EFFORT_MAX)

    @field_validator("upstream_name")
    @classmethod
    def clean_upstream_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("upstream name must not be empty")
        return value

    @field_validator("reasoning_efforts")
    @classmethod
    def clean_efforts(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return _clean_efforts(value)

    @field_validator("default_reasoning_effort")
    @classmethod
    def clean_default_effort(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("default reasoning effort must not be empty")
        return value

    @field_validator("capabilities")
    @classmethod
    def dedupe_capabilities(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _dedupe(value)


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
