import base64
import binascii
import io
import warnings
from typing import Literal

from PIL import Image, UnidentifiedImageError
from pydantic import Field, field_validator, model_validator

from app.schemas.common import APIModel

PlanGate = Literal["free", "premium", "ultra", "owner"]
ModelCapability = Literal["text", "vision", "reasoning", "thinking_toggle"]

_REASONING_EFFORT_MAX = 32
_LOGO_MAX_BYTES = 128 * 1024
_LOGO_MAX_ENCODED = ((_LOGO_MAX_BYTES + 2) // 3) * 4 + 64
_LOGO_CANONICAL_MEDIA = {
    "image/png": "image/png",
    "image/jpeg": "image/jpeg",
    "image/jpg": "image/jpeg",
    "image/webp": "image/webp",
}
_LOGO_FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}


def clean_logo_url(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    header, separator, payload = text.partition(",")
    if not separator or not header.lower().startswith("data:") or ";base64" not in header.lower():
        raise ValueError("logo must be a base64 data URL")
    media = header[len("data:") :].split(";", 1)[0].strip().lower()
    if media not in _LOGO_CANONICAL_MEDIA:
        raise ValueError("logo must be a PNG, JPEG or WebP data URL")
    if len(payload) > _LOGO_MAX_ENCODED:
        raise ValueError("logo must be smaller than 128KB")
    if any(character.isspace() for character in payload):
        raise ValueError("logo data must not contain whitespace")
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("logo data is not valid base64") from None
    if not raw:
        raise ValueError("logo image is empty")
    if len(raw) >= _LOGO_MAX_BYTES:
        raise ValueError("logo must be smaller than 128KB")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as image:
                image_format = (image.format or "").upper()
                image.verify()
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise ValueError("logo is not a valid image") from None
    expected_media = _LOGO_FORMATS.get(image_format)
    if expected_media is None or expected_media != _LOGO_CANONICAL_MEDIA[media]:
        raise ValueError("logo format does not match its media type")
    encoded = base64.b64encode(raw).decode("ascii")
    return f"data:{expected_media};base64,{encoded}"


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
    logo_url: str | None = Field(default=None, max_length=_LOGO_MAX_ENCODED + 64)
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

    @field_validator("logo_url")
    @classmethod
    def clean_logo(cls, value: str | None) -> str | None:
        return clean_logo_url(value)


class AiModelPatch(APIModel):
    rate: float | None = Field(default=None, gt=0)
    min_plan: PlanGate | None = None
    display_name: str | None = Field(default=None, max_length=128)
    logo_url: str | None = Field(default=None, max_length=_LOGO_MAX_ENCODED + 64)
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

    @field_validator("logo_url")
    @classmethod
    def clean_logo(cls, value: str | None) -> str | None:
        return clean_logo_url(value)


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
