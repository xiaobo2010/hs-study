from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


Subject = Literal["chinese", "math", "english"]


class ReferenceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=255)
    subject: Subject
    source_url: str | None = Field(default=None, alias="sourceUrl", max_length=4096)
    content: str = Field(min_length=1, max_length=1_000_000)
    source_key: str | None = Field(default=None, alias="sourceKey", min_length=1, max_length=64)


class ReferencePatch(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=1, max_length=255)
    subject: Subject | None = None
    source_url: str | None = Field(default=None, alias="sourceUrl", max_length=4096)
    content: str | None = Field(default=None, min_length=1, max_length=1_000_000)
    expected_version: int | None = Field(default=None, alias="expectedVersion", ge=1)

    @field_validator("title", "subject", "content")
    @classmethod
    def non_null(cls, value):
        if value is None:
            raise ValueError("field cannot be null")
        return value

    @model_validator(mode="after")
    def has_changes(self):
        if not self.model_fields_set - {"expected_version"}:
            raise ValueError("at least one editable field is required")
        return self


class ReferenceReview(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, str_strip_whitespace=True)

    decision: Literal["retain", "remove"]
    note: str | None = Field(default=None, max_length=4000)
    expected_version: int | None = Field(default=None, alias="expectedVersion", ge=1)


class ReferenceReindex(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    expected_version: int | None = Field(default=None, alias="expectedVersion", ge=1)
