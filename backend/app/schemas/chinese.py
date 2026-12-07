from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.schemas.common import APIModel, QuestionText


class CompositionTopicOut(APIModel):
    id: str
    material: str
    requirements: list[str]
    angle_hints: list[str]
    ai_generated: bool = False


DictationGenreClass = Literal["prose", "poetry", "composite"]


class DictationItemOut(APIModel):
    id: str
    source: str
    hint: str
    answer: str
    common_errors: list[str]
    difficulty: int = 1
    piece: str = ""
    volume: str = "综合"
    module: str = "综合"
    unit: str = ""
    lesson: str = ""
    genre_class: DictationGenreClass = "composite"


class DictationCatalogEntryOut(APIModel):
    piece: str = ""
    author: str = ""
    volume: str = "综合"
    module: str = "综合"
    unit: str = ""
    lesson: str = ""
    genre_class: DictationGenreClass = "composite"


class DictationDueItemOut(DictationItemOut):
    task_id: int
    due_at: datetime


class FrameworkReviewIn(APIModel):
    topic_id: str | None = None
    topic_text: QuestionText | None = None
    thesis: str
    points: list[str]
    evidences: list[str]
    material_ids: list[int] | None = None


class OutlineIn(APIModel):
    topic_id: str | None = None
    topic_text: QuestionText | None = None
    mode: str
    thesis: str | None = None
    material_ids: list[int] | None = None


class CompositionSubmitIn(APIModel):
    topic_id: str | None = None
    topic_text: QuestionText | None = None
    work_id: int | None = None
    title: str | None = None
    text: str
    outline_id: int | None = None
    material_ids: list[int] | None = Field(default=None, max_length=10)


class DictationAttemptIn(APIModel):
    item_id: int
    kind: str | None = None
    text: str


class DictationAttemptOut(APIModel):
    item_id: int
    correct: bool
    answer: str | None = None
    source: str = ""
    diff: list[dict] = []
    error_type: str | None = None
    next_review_at: datetime | None = None


class MaterialIn(APIModel):
    kind: str = Field(max_length=32)
    title: str = Field(max_length=255)
    content: str = Field(max_length=100_000)
    themes: list[str] = []
    angles: list[str] = []
    source: str | None = Field(default=None, max_length=1000)
    note: str | None = Field(default=None, max_length=4000)
    origin: Literal["self", "web"] = "self"

    @field_validator("kind")
    @classmethod
    def _non_blank_kind(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("kind must not be blank")
        return value


class MaterialCollectIn(MaterialIn):
    card_id: str = Field(min_length=1, max_length=128)

    @field_validator("card_id")
    @classmethod
    def _strip_card_id(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("card_id must not be blank")
        return stripped

    @field_validator("kind", "title", "content")
    @classmethod
    def _non_blank_collect_fields(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("collect field must not be blank")
        return value


class MaterialPatchIn(APIModel):
    title: str | None = None
    content: str | None = None
    themes: list[str] | None = None
    angles: list[str] | None = None
    source: str | None = None
    note: str | None = None


class MaterialGenerateIn(APIModel):
    theme: str
    angle: str | None = None


class MaterialOut(APIModel):
    id: int
    kind: str
    title: str
    content: str
    themes: list = []
    angles: list = []
    origin: str
    source: str | None = None
    verification: str
    note: str | None = None
    linked_work_ids: list = []
    wenshu_card_id: str | None = None
    created_at: datetime


class WritingFeedbackOut(APIModel):
    score: dict | None = None
    dimensions: list = []
    paragraph_notes: list = []
    overall: str | None = None


class WritingVersionOut(APIModel):
    id: int
    version_no: int
    framework: dict | None = None
    text: str | None = None
    feedback: WritingFeedbackOut | None = None
    created_at: datetime


class WritingWorkOut(APIModel):
    id: int
    subject: str
    work_type: str
    title: str
    created_at: datetime
    versions: list[WritingVersionOut] = []
