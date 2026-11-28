from __future__ import annotations

import math
from typing import Annotated, Any, Literal

from pydantic import (
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.schemas.common import APIModel, to_camel

TitleText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
QuestionText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]

INK_DOCUMENT_VERSION = 1
INK_MAX_DIMENSION = 10_000.0
INK_MAX_ITEMS = 5000
INK_MAX_POINTS = 20_000
PLOT_ANNOTATION_WIDTH = 760.0
PLOT_ANNOTATION_HEIGHT = 440.0


class StrictAPIModel(APIModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
        extra="forbid",
    )


class LibraryItemOut(APIModel):
    id: str
    kind: str
    title: str
    summary: str
    status: str
    size_bytes: int
    created_at: str
    updated_at: str
    href: str
    download_url: str | None = None
    deletable: bool
    downloadable: bool
    renamable: bool = False
    purpose: str | None = None


class LibraryListOut(APIModel):
    items: list[LibraryItemOut]
    next_cursor: str | None
    storage: dict[str, Any]


WRITING_PRACTICE_PURPOSES = ("outline", "ai_revision", "paragraph", "imitation", "language", "collection")
MAX_WRITING_CONTENT = 100_000


class WritingPracticePayload(StrictAPIModel):
    kind: Literal[
        "outline",
        "ai_revision",
        "paragraph",
        "imitation",
        "language",
        "collection",
    ]
    content: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_WRITING_CONTENT)
    ]
    source: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None
    metadata: dict[str, Any] | None = None


MaterialContent = Annotated[
    str, StringConstraints(min_length=1, max_length=MAX_WRITING_CONTENT)
]
MaterialTag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
MaterialSource = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
MaterialNote = Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]


class LibraryPatchIn(StrictAPIModel):
    title: TitleText | None = None
    payload: WritingPracticePayload | None = None
    content: MaterialContent | None = None
    themes: list[MaterialTag] | None = Field(default=None, max_length=50)
    angles: list[MaterialTag] | None = Field(default=None, max_length=50)
    source: MaterialSource | None = None
    note: MaterialNote | None = None
    updated_at: str | None = Field(default=None, max_length=64)


def _plot_expression(value: str) -> str:
    text = value.strip()
    if not text or len(text) > 200:
        raise ValueError("function expression length must be 1..200")
    return text


def _plot_range(value: list[float]) -> list[float]:
    if not all(math.isfinite(item) for item in value):
        raise ValueError("range values must be finite")
    if value[0] >= value[1]:
        raise ValueError("range start must be less than end")
    return value


class PlotStateFunction(StrictAPIModel):
    expression: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    color: Annotated[
        str, StringConstraints(strict=True, pattern=r"^#[0-9a-fA-F]{6}$")
    ] | None = None
    visible: bool = Field(strict=True)

    @field_validator("expression")
    @classmethod
    def validate_expression(cls, value: str) -> str:
        return _plot_expression(value)


def _ink_number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("ink numbers must be real numbers")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("ink numbers must be finite")
    return number


InkNumber = Annotated[float, BeforeValidator(_ink_number)]


class InkPointIn(StrictAPIModel):
    x: InkNumber = Field(ge=-INK_MAX_DIMENSION, le=INK_MAX_DIMENSION)
    y: InkNumber = Field(ge=-INK_MAX_DIMENSION, le=INK_MAX_DIMENSION)
    pressure: InkNumber = Field(ge=0.0, le=1.0)
    time: InkNumber = Field(ge=0.0, le=1e15)
    pointer_type: Literal["pen", "touch", "mouse"] | None = None


class InkStyleIn(StrictAPIModel):
    color: Annotated[
        str,
        StringConstraints(
            strict=True,
            pattern=r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$",
        ),
    ]
    width: InkNumber = Field(ge=0.5, le=64.0)
    line_dash: Literal["solid", "dashed", "dotted"]


InkId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
InkCoordinate = Annotated[InkNumber, Field(ge=-INK_MAX_DIMENSION, le=INK_MAX_DIMENSION)]
InkPositive = Annotated[InkNumber, Field(gt=0.0, le=INK_MAX_DIMENSION)]


class InkStrokeIn(StrictAPIModel):
    id: InkId
    kind: Literal["stroke"]
    tool: Literal["pen", "highlighter"]
    style: InkStyleIn
    points: list[InkPointIn] = Field(min_length=1, max_length=INK_MAX_POINTS)


class InkShapeIn(StrictAPIModel):
    id: InkId
    kind: Literal["shape"]
    shape: Literal["line", "rect", "circle", "ellipse", "triangle"]
    style: InkStyleIn
    start: InkPointIn
    end: InkPointIn


class InkAxesIn(StrictAPIModel):
    id: InkId
    kind: Literal["axes"]
    axes: Literal["cartesian", "polar"]
    style: InkStyleIn
    x: InkCoordinate
    y: InkCoordinate
    width: InkPositive
    height: InkPositive
    step: InkNumber | None = Field(default=None, ge=1.0, le=1000.0)


InkItemIn = Annotated[InkStrokeIn | InkShapeIn | InkAxesIn, Field(discriminator="kind")]


class InkDocumentIn(StrictAPIModel):
    version: int = Field(strict=True, ge=INK_DOCUMENT_VERSION, le=INK_DOCUMENT_VERSION)
    width: InkNumber = Field(gt=0.0, le=INK_MAX_DIMENSION)
    height: InkNumber = Field(gt=0.0, le=INK_MAX_DIMENSION)
    items: list[InkItemIn] = Field(max_length=INK_MAX_ITEMS)

    @model_validator(mode="after")
    def validate_document(self) -> InkDocumentIn:
        if self.width != PLOT_ANNOTATION_WIDTH or self.height != PLOT_ANNOTATION_HEIGHT:
            raise ValueError("annotation canvas must be 760x440")
        total = 0
        for item in self.items:
            total += len(item.points) if isinstance(item, InkStrokeIn) else 2
            if total > INK_MAX_POINTS:
                raise ValueError("annotation has too many points")
        return self


class PlotStatePayload(StrictAPIModel):
    functions: list[PlotStateFunction] = Field(min_length=1, max_length=8)
    x_range: list[float] = Field(min_length=2, max_length=2)
    y_range: list[float] = Field(min_length=2, max_length=2)
    annotation: InkDocumentIn | None = None

    @field_validator("x_range", "y_range")
    @classmethod
    def validate_range(cls, value: list[float]) -> list[float]:
        return _plot_range(value)


class FunctionPlotPayload(StrictAPIModel):
    functions: list[str] = Field(min_length=1, max_length=8)
    x_range: list[float] = Field(min_length=2, max_length=2)
    y_range: list[float] = Field(min_length=2, max_length=2)
    state: PlotStatePayload | None = None
    svg: str | None = Field(default=None, max_length=512 * 1024)

    @field_validator("functions")
    @classmethod
    def validate_functions(cls, value: list[str]) -> list[str]:
        return [_plot_expression(item) for item in value]

    @field_validator("x_range", "y_range")
    @classmethod
    def validate_range(cls, value: list[float]) -> list[float]:
        return _plot_range(value)

    @model_validator(mode="after")
    def validate_state(self) -> FunctionPlotPayload:
        if self.state is None:
            return self
        if len(self.state.functions) != len(self.functions):
            raise ValueError("state functions must match functions")
        if any(
            state.expression != expression
            for state, expression in zip(self.state.functions, self.functions, strict=True)
        ):
            raise ValueError("state functions must match functions in order")
        if self.state.x_range != self.x_range or self.state.y_range != self.y_range:
            raise ValueError("state ranges must match xRange and yRange")
        return self


class CalculationHistoryItem(StrictAPIModel):
    expression: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    result: str | int | float
    angle_mode: Literal["deg", "rad"] | None = None

    @field_validator("result")
    @classmethod
    def reject_bool_result(cls, value: str | int | float) -> str | int | float:
        if isinstance(value, bool):
            raise ValueError("result must not be boolean")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("result must be finite")
        return value

    @field_validator("angle_mode", mode="before")
    @classmethod
    def normalize_angle_mode(cls, value: object) -> object:
        return value.lower() if isinstance(value, str) else value


class CalculationPayload(StrictAPIModel):
    expression: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    result: str | int | float
    angle_mode: Literal["deg", "rad"] = "deg"
    history: list[CalculationHistoryItem] = Field(default_factory=list, max_length=50)

    @field_validator("result")
    @classmethod
    def reject_bool_result(cls, value: str | int | float) -> str | int | float:
        if isinstance(value, bool):
            raise ValueError("result must not be boolean")
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError("result must be finite")
        return value

    @field_validator("angle_mode", mode="before")
    @classmethod
    def normalize_angle_mode(cls, value: object) -> object:
        return value.lower() if isinstance(value, str) else value


class LibraryCreateIn(StrictAPIModel):
    kind: Literal["function_plot", "calculation", "writing_practice"]
    title: TitleText
    payload: dict[str, Any]


class CoursewareMetaOut(APIModel):
    id: str
    title: str
    status: str
    page_count: int
    source_type: str
    source_name: str | None
    size_bytes: int
    converted_bytes: int
    error_code: str | None = None
    format_preserved: bool = False
    has_fonts: bool = False
    created_at: str
    updated_at: str


class CoursewareUploadOut(APIModel):
    courseware: CoursewareMetaOut
    job_id: str | None = None


class CoursewareHeadingOut(APIModel):
    level: int = Field(ge=1, le=6)
    text: str = Field(min_length=1, max_length=120)


class CoursewarePageOut(APIModel):
    number: int
    title: str
    text: str
    html: str
    reading_html: str = ""
    font_families: list[str] = Field(default_factory=list)
    headings: list[CoursewareHeadingOut] = Field(default_factory=list)


class CoursewareOutlinePageOut(APIModel):
    page: int = Field(ge=1)
    title: str
    headings: list[CoursewareHeadingOut] | None = None


class CoursewareOutlineOut(APIModel):
    courseware_id: str
    title: str
    page_count: int
    pages: list[CoursewareOutlinePageOut]


class CoursewareAskScopeIn(StrictAPIModel):
    pages: list[Annotated[int, Field(ge=1, strict=True)]] = Field(
        default_factory=list, max_length=10
    )

    @field_validator("pages")
    @classmethod
    def unique_pages(cls, value: list[int]) -> list[int]:
        return list(dict.fromkeys(value))


class CoursewareAskIn(StrictAPIModel):
    question: QuestionText
    page: int = Field(ge=1, strict=True)
    selected_text: str | None = Field(default=None, max_length=4000, strict=True)
    scope: CoursewareAskScopeIn | None = None

    @field_validator("selected_text")
    @classmethod
    def normalize_selected_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip()
        return text or None


class CoursewareReferenceOut(APIModel):
    page: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=500)


class BlackboardStepOut(APIModel):
    heading: str = Field(min_length=1, max_length=100)
    body: str = Field(min_length=1, max_length=2000)


class BlackboardPointerOut(APIModel):
    page: int = Field(ge=1)
    quote: str = Field(min_length=1, max_length=500)


class CoursewareBlackboardOut(APIModel):
    title: str = Field(min_length=1, max_length=120)
    steps: list[BlackboardStepOut] = Field(default_factory=list, max_length=10)
    pointers: list[BlackboardPointerOut] = Field(default_factory=list, max_length=8)


class CoursewareAnswerOut(APIModel):
    answer: str
    references: list[CoursewareReferenceOut]
    blackboard: CoursewareBlackboardOut


class CoursewareAnswerModel(StrictAPIModel):
    answer: str = Field(min_length=1, max_length=8000)
    references: list[CoursewareReferenceOut] = Field(default_factory=list, max_length=3)
    blackboard: CoursewareBlackboardOut

    @field_validator("answer")
    @classmethod
    def strip_answer(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("answer must not be empty")
        return text

    @model_validator(mode="after")
    def validate_blackboard(self) -> CoursewareAnswerModel:
        self.blackboard.title = self.blackboard.title.strip()
        if not self.blackboard.title:
            raise ValueError("blackboard title must not be empty")
        if len(self.blackboard.steps) > 10:
            raise ValueError("too many blackboard steps")
        if len(self.blackboard.pointers) > 10:
            raise ValueError("too many blackboard pointers")
        for step in self.blackboard.steps:
            step.heading = step.heading.strip()
            step.body = step.body.strip()
            if not step.heading or not step.body:
                raise ValueError("blackboard step heading and body must not be empty")
        for pointer in self.blackboard.pointers:
            pointer.quote = pointer.quote.strip()
            if not pointer.quote:
                raise ValueError("blackboard pointer quote must not be empty")
        return self
