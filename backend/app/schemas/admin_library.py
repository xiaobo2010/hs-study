import json
from datetime import datetime
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, StringConstraints, field_validator

from app.schemas.common import APIModel

Verification = Literal["pending", "verified", "failed"]
Difficulty = Annotated[int, Field(ge=1, le=3)]
ItemVersion = Annotated[int, Field(ge=1, le=2_147_483_647)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
SourceKey = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class LibraryInput(APIModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @field_validator("stem", "answer", "explanation", "definitions", "example", "collocations", "confusions", check_fields=False)
    @classmethod
    def validate_json(cls, value):
        stack = [(value, 0)]
        while stack:
            item, depth = stack.pop()
            if depth > 20:
                raise ValueError("json_too_deep")
            if isinstance(item, str) and (len(item) > 32_000 or "\x00" in item):
                raise ValueError("invalid_json_string")
            if isinstance(item, dict):
                stack.extend((key, depth + 1) for key in item)
                stack.extend((child, depth + 1) for child in item.values())
            elif isinstance(item, list):
                stack.extend((child, depth + 1) for child in item)
        try:
            serialized = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
        except (ValueError, TypeError) as exc:
            raise ValueError("invalid_json") from exc
        if len(serialized) > 65_536:
            raise ValueError("json_too_large")
        return value

    @field_validator("subject", "kind", "source_key", "headword", "code", "name", "parent_code", "level", check_fields=False)
    @classmethod
    def validate_identity(cls, value: str | None) -> str | None:
        if value is not None and any(not char.isprintable() for char in value):
            raise ValueError("invalid_identity")
        return value


class LibraryPatch(LibraryInput):
    expected_version: ItemVersion
    stem: dict | None = None
    answer: dict | None = None
    explanation: dict | None = None
    difficulty: Difficulty | None = None
    knowledge_point_ids: list[ItemVersion] | None = Field(default=None, max_length=500)
    verification_status: Verification | None = None

    @field_validator("difficulty", "verification_status", "knowledge_point_ids")
    @classmethod
    def reject_null(cls, value):
        if value is None:
            raise ValueError("null_not_allowed")
        return value


class LibraryImportItem(LibraryInput):
    source_key: SourceKey
    subject: Label
    kind: Label
    stem: dict | None
    answer: dict | None
    explanation: dict | None = None
    difficulty: Difficulty = 1
    verification_status: Verification = "pending"
    knowledge_point_ids: list[ItemVersion] = Field(default_factory=list, max_length=500)
    id: ItemVersion | None = None
    version: ItemVersion | None = None
    source_type: Label | None = None
    created_by: ItemVersion | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @field_validator("created_at", "updated_at", mode="before")
    @classmethod
    def parse_export_timestamp(cls, value):
        return datetime.fromisoformat(value) if isinstance(value, str) else value


class LibraryImport(LibraryInput):
    items: list[object] = Field(max_length=500)
    dry_run: bool = True


Headword = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
Level = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
ShortText = Annotated[str, StringConstraints(max_length=128)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class WordPatch(LibraryInput):
    headword: Headword | None = None
    phonetic: ShortText | None = None
    definitions: list[dict] | None = Field(default=None, max_length=500)
    example: dict | None = None
    collocations: list[str] | None = Field(default=None, max_length=500)
    confusions: list[str | dict] | None = Field(default=None, max_length=500)
    level: Level | None = None

    @field_validator("headword")
    @classmethod
    def require_headword(cls, value):
        if value is None:
            raise ValueError("null_not_allowed")
        return value

    @field_validator("phonetic")
    @classmethod
    def validate_phonetic(cls, value):
        return cls.validate_identity(value)


class WordImportItem(WordPatch):
    id: ItemVersion | None = None
    headword: Headword


class KnowledgePatch(LibraryInput):
    name: Name | None = None
    description: Annotated[str, StringConstraints(max_length=32_000)] | None = None
    parent_code: Code | None = None

    @field_validator("name")
    @classmethod
    def require_name(cls, value):
        if value is None:
            raise ValueError("null_not_allowed")
        return value

    @field_validator("description")
    @classmethod
    def validate_description(cls, value):
        return cls.validate_json(value)


class KnowledgeImportItem(KnowledgePatch):
    id: ItemVersion | None = None
    parent_id: ItemVersion | None = None
    code: Code
    subject: Label
    name: Name
