"""Wire contract for ``/api/v1/math/bank``.

Uses the project-wide ``APIModel`` convention: JSON is camelCase, requests may
also be sent with snake_case field names (``populate_by_name``).  This module is
API-only and never mutates ``app.schemas.math_bank`` (the frozen import contract
owned by the data lane).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import Field

from app.schemas.common import APIModel

FigureStatus = Literal["none", "ready", "pending", "missing"]
ScoreStatus = Literal["scored", "rule_unknown", "self", "none"]
DifficultyStatus = Literal["provided", "estimated", "unmapped"]


# --------------------------------------------------------------------------
# papers
# --------------------------------------------------------------------------


class PaperCountsOut(APIModel):
    single_choice: int = 0
    multiple_choice: int = 0
    fill_blank: int = 0
    solution: int = 0


class PaperScoringKnownOut(APIModel):
    single_choice: bool = False
    multiple_choice: bool = False
    fill_blank: bool = False
    solution: bool = False


class PaperOut(APIModel):
    year: int
    paper: str
    paper_name: str
    counts: PaperCountsOut
    scoring_known: PaperScoringKnownOut


class PapersOut(APIModel):
    papers: list[PaperOut]


# --------------------------------------------------------------------------
# questions
# --------------------------------------------------------------------------


class ListScoringOut(APIModel):
    max_score: float | None = None
    strategy: str | None = None
    rule_known: bool


class FigureOut(APIModel):
    path: str
    alt: str | None = None
    status: Literal["ready", "pending", "missing"]
    source_ref: str | None = None
    kind: str | None = None
    sha256: str | None = None


class OptionOut(APIModel):
    key: str
    text: str | None = None
    raw_text: str | None = None
    figure: FigureOut | None = None


class StemOut(APIModel):
    text: str
    raw_text: str | None = None
    options: list[OptionOut] = Field(default_factory=list)
    blank_count: int = 0
    subquestion_count: int = 0
    figures: list[FigureOut] = Field(default_factory=list)
    difficulty_status: DifficultyStatus = "unmapped"
    difficulty_source: str | None = None


class DetailScoringOut(APIModel):
    max_score: float | None = None
    strategy: str | None = None
    partial_rule: dict[str, float] | None = None
    rule_known: bool
    rule_source: str | None = None


class QuestionListItemOut(APIModel):
    source_key: str
    title: str
    year: int
    paper: str
    paper_name: str
    number: int
    question_format: str
    difficulty: int | None = None
    difficulty_status: DifficultyStatus = "unmapped"
    difficulty_source: str | None = None
    figure_status: FigureStatus
    needs_review: bool
    verification_status: str
    answerable: bool
    practice_ready: bool
    scoring: ListScoringOut


class QuestionListOut(APIModel):
    items: list[QuestionListItemOut]
    next_cursor: str | None = None


class QuestionDetailOut(APIModel):
    source_key: str
    title: str
    question_format: str
    year: int
    paper: str
    paper_name: str
    number: int
    difficulty: int | None = None
    difficulty_status: DifficultyStatus = "unmapped"
    difficulty_source: str | None = None
    needs_review: bool
    warnings: list[str] = Field(default_factory=list)
    verification_status: str
    answerable: bool
    practice_ready: bool
    figure_status: FigureStatus
    stem: StemOut
    scoring: DetailScoringOut
    subquestion_labels: list[str] = Field(default_factory=list)
    has_explanation: bool
    attribution: str | None = None


# --------------------------------------------------------------------------
# attempts (request)
# --------------------------------------------------------------------------


class SingleAnswerIn(APIModel):
    kind: Literal["single"]
    value: str | None = None


class MultipleAnswerIn(APIModel):
    kind: Literal["multiple"]
    values: list[str] | None = None


class FillAnswerIn(APIModel):
    kind: Literal["fill"]
    blanks: list[str] | None = None


class SubcheckIn(APIModel):
    label: str
    correct: bool


class SelfGradeIn(APIModel):
    self_score: float | None = None
    subchecks: list[SubcheckIn] | None = None


class SolutionAnswerIn(APIModel):
    kind: Literal["solution"]
    text: str | None = None
    self_grade: SelfGradeIn | None = None


AttemptAnswerIn = Annotated[
    SingleAnswerIn | MultipleAnswerIn | FillAnswerIn | SolutionAnswerIn,
    Field(discriminator="kind"),
]


class AttemptIn(APIModel):
    source_key: str
    duration_s: int | None = Field(default=None, ge=0, le=86_400)
    answer: AttemptAnswerIn


# --------------------------------------------------------------------------
# attempts (response)
# --------------------------------------------------------------------------


class BlankResultOut(APIModel):
    index: int
    label: str
    matched: bool
    accepted: list[str]


class SubResultOut(APIModel):
    label: str
    correct: bool


class AttemptDetailOut(APIModel):
    per_option: dict[str, bool] | None = None
    selected: list[str] | None = None
    per_blank: list[BlankResultOut] | None = None
    per_sub: list[SubResultOut] | None = None


class RuleOut(APIModel):
    strategy: str | None = None
    known: bool
    method: str | None = None


class AttemptOut(APIModel):
    attempt_id: int
    source_key: str | None = None
    question_format: str | None = None
    verification_status: str | None = None
    correct: bool | None = None
    self_assessed_correct: bool | None = None
    detail: AttemptDetailOut | None = None
    score: float | None = None
    max_score: float | None = None
    score_status: ScoreStatus
    rule: RuleOut
    expected: dict[str, Any] | None = None
    explanation: dict[str, Any] | None = None
    submitted_answer: dict[str, Any] | None = None
    created_at: datetime | None = None
