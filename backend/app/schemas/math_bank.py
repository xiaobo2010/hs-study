"""Strict data contract for the public gaokao math bank.

This module is a *data* schema, not an API schema.  It validates the cleaned
JSONL/JSON records consumed by ``scripts/import_math_gaokao.py`` before any
write to ``ContentItem``.  It intentionally does not change the DB model:
``subject``/``kind``/``stem``/``answer``/``explanation`` map to the existing
``ContentItem`` columns, while everything else (scoring, review flags,
provenance, content hash) lives inside the ``stem`` JSON.

Rules that are enforced here, not left to the importer:

* ``source_key`` is ``gaokao-math:{year}:{paper}:q{nn}[a|b]`` and must agree
  with the provenance metadata.
* Four question formats: ``single_choice``, ``multiple_choice``,
  ``fill_blank``, ``solution``.
* Choice questions carry exactly A/B/C/D options; an option may be text or a
  figure (``text=null`` + ``figure``), never a ``[图A]`` placeholder.
* Answer letters must exist in the options.  Duplicate option text is allowed
  only for pending rows that explicitly warn/need review; ``verified`` rows
  must have unique option identities.
* Fill questions declare ``blank_count`` and, when known, one answer group per
  blank (ordered).
* Unknown answers are ``null`` and force ``stem.needs_review = true``.  The
  importer never extracts an answer from the tail of a solution; a
  ``final_answer_mention`` is evidence only.
* ``solution`` may have ``final = null`` when a reference solution exists.
* Unknown score/difficulty are represented honestly: ``scoring.max_score=null``
  with ``rule_known=false``, and ``difficulty=null`` with
  ``stem.difficulty_status="unmapped"``.  No placeholder values.
* Known ``partial_credit`` rules must be finite and complete: either
  ``full/partial/zero`` or ``all_correct/partial_no_wrong/any_wrong``;
  full==max_score, wrong==0, partial within 0..max_score; mixed/missing keys
  cannot claim ``rule_known=true``.
* ``verified`` requires explicit approval, no warnings/review flags, a known
  answer + explanation, known score/difficulty and unique option identities.
* ``content_hash`` is recomputed over normalized LaTeX and a provided hash
  must match.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import math
import re
import unicodedata
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

SOURCE_KEY_PATTERN = r"^gaokao-math:(?P<year>20\d{2}):(?P<paper>[a-z0-9]+(?:-[a-z0-9]+)*):q(?P<number>\d{2})(?P<suffix>[ab])?$"
SOURCE_KEY_RE = re.compile(SOURCE_KEY_PATTERN)

PAPER_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
REVISION_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$"
COMMIT_PATTERN = r"^[0-9a-f]{40}$"
HASH_PATTERN = r"^sha256:[0-9a-f]{64}$"
FIGURE_PATH_PATTERN = r"^/math/figures/[A-Za-z0-9][A-Za-z0-9/_.-]*\.(?:svg|png|jpg|jpeg)$"
OPTION_KEY_PATTERN = r"^[A-D]$"

QUESTION_FORMATS = ("single_choice", "multiple_choice", "fill_blank", "solution")
SCORING_STRATEGIES = ("all_or_nothing", "partial_credit", "per_blank", "rubric", "manual")
LICENSES = ("CC BY-SA 4.0", "CC BY 4.0", "public-domain", "permission-granted")

PARTIAL_RULE_KEY_GROUPS = (
    frozenset({"full", "partial", "zero"}),
    frozenset({"all_correct", "partial_no_wrong", "any_wrong"}),
)
PARTIAL_FULL_KEYS = frozenset({"full", "all_correct"})
PARTIAL_MID_KEYS = frozenset({"partial", "partial_no_wrong"})
PARTIAL_ZERO_KEYS = frozenset({"zero", "any_wrong"})

QuestionFormat = Literal["single_choice", "multiple_choice", "fill_blank", "solution"]
ScoringStrategy = Literal["all_or_nothing", "partial_credit", "per_blank", "rubric", "manual"]
DifficultyStatus = Literal["provided", "estimated", "unmapped"]
LicenseName = Literal["CC BY-SA 4.0", "CC BY 4.0", "public-domain", "permission-granted"]

TitleText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
BodyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40_000)]
AnswerText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2_000)]
BlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
WarningText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
SubAnswerLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)]
AltText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
EvidenceText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1_000)]
Sha256Text = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9a-f]{64}$")]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def normalize_latex(value: str) -> str:
    """Normalize spacing-only LaTeX differences for hashing.

    This deliberately does not rewrite mathematical meaning.  It only removes
    presentation-only commands/spaces so the same content imported twice keeps
    the same hash.
    """

    text = unicodedata.normalize("NFC", value)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\\left\s*", "", text)
    text = re.sub(r"\\right\s*", "", text)
    text = re.sub(r"\\dfrac(?![A-Za-z])", r"\\frac", text)
    text = re.sub(r"\\[!,;:]", "", text)
    text = re.sub(r"\\(?:quad|qquad)(?![A-Za-z])", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


class QuestionFigure(StrictModel):
    path: Annotated[str, StringConstraints(strip_whitespace=True, pattern=FIGURE_PATH_PATTERN)]
    alt: AltText | None = None
    status: Literal["ready", "pending", "missing"] = "pending"
    source_ref: EvidenceText | None = None
    kind: Literal["tikz", "bitmap", "composite", "unknown"] = "unknown"
    sha256: Sha256Text | None = None

    @field_validator("path")
    @classmethod
    def reject_path_traversal(cls, value: str) -> str:
        if ".." in value.split("/") or "//" in value:
            raise ValueError("figure_path_traversal")
        return value


class QuestionOption(StrictModel):
    key: Annotated[str, StringConstraints(strip_whitespace=True, pattern=OPTION_KEY_PATTERN)]
    text: BodyText | None = None
    raw_text: BodyText | None = None
    figure: QuestionFigure | None = None

    @model_validator(mode="after")
    def require_text_or_figure(self) -> "QuestionOption":
        if self.text is None and self.figure is None:
            raise ValueError("option_requires_text_or_figure")
        return self


def _option_identity(option: QuestionOption) -> str:
    if option.text is not None:
        return normalize_latex(option.text)
    if option.figure is not None:
        return "figure:" + option.figure.path
    return ""


class QuestionAppearance(StrictModel):
    year: int = Field(ge=2022, le=2030)
    paper: Annotated[str, StringConstraints(strip_whitespace=True, pattern=PAPER_PATTERN)]
    number: int = Field(ge=1, le=99)
    paper_name: EvidenceText | None = None


def is_public_http_url(value: str) -> bool:
    raw = (value or "").strip()
    if not raw or len(raw) > 1_000 or "\\" in raw:
        return False
    if any(char.isspace() or ord(char) < 0x20 for char in raw):
        return False
    try:
        parts = urlsplit(raw)
    except ValueError:
        return False
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https"):
        return False
    if not parts.netloc or parts.username is not None or parts.password is not None:
        return False
    host = (parts.hostname or "").rstrip(".").lower()
    if not host or host == "localhost" or host.endswith(".localhost"):
        return False
    if host.endswith((".local", ".internal", ".lan", ".home", ".corp")):
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        labels = host.split(".")
        if len(labels) < 2 or any(
            not label or label.startswith("-") or label.endswith("-") for label in labels
        ):
            return False
    else:
        if not address.is_global:
            return False
    try:
        port = parts.port
    except ValueError:
        return False
    if port is not None and (scheme, port) not in (("http", 80), ("https", 443)):
        return False
    return True


class QuestionSource(StrictModel):
    year: int = Field(ge=2022, le=2030)
    paper: Annotated[str, StringConstraints(strip_whitespace=True, pattern=PAPER_PATTERN)]
    number: int = Field(ge=1, le=99)
    section: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[a-z_]+$")] | None = None
    revision: Annotated[str, StringConstraints(strip_whitespace=True, pattern=REVISION_PATTERN)]
    repo_commit: Annotated[str, StringConstraints(strip_whitespace=True, pattern=COMMIT_PATTERN)] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    origin: Literal["web", "upload"] | None = Field(default=None, exclude_if=lambda value: value is None)
    license: LicenseName
    permission_evidence: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1_000)
    ] | None = Field(default=None, exclude_if=lambda value: value is None)
    content_hash: Annotated[str, StringConstraints(strip_whitespace=True, pattern=HASH_PATTERN)] | None = None
    source_content_hash: Annotated[str, StringConstraints(strip_whitespace=True, pattern=HASH_PATTERN)] | None = None
    paper_name: EvidenceText | None = None
    section_label: EvidenceText | None = None
    elective: bool = False
    repo: EvidenceText | None = None
    upstream: EvidenceText | None = None
    upstream_license: Literal["CC BY 4.0"] | None = None
    file: EvidenceText | None = None
    file_sha256: Sha256Text | None = None
    url: EvidenceText | None = None
    scope_note: EvidenceText | None = None
    duplicate_of: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None = None
    appearances: list[QuestionAppearance] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def check_web_origin(self) -> "QuestionSource":
        if self.repo_commit is not None:
            if self.origin is not None:
                raise ValueError("repo_source_origin_conflict")
            return self
        if self.origin == "upload":
            if not isinstance(self.file, str) or not self.file.strip():
                raise ValueError("upload_origin_requires_file")
            if self.file_sha256 is None:
                raise ValueError("upload_origin_requires_file_sha256")
            if not self.permission_evidence:
                raise ValueError("upload_origin_requires_permission_evidence")
            if self.url is not None and not is_public_http_url(self.url):
                raise ValueError("upload_origin_requires_public_url")
            return self
        if self.url is None or not is_public_http_url(self.url):
            raise ValueError("web_origin_requires_public_url")
        if self.file_sha256 is None:
            raise ValueError("web_origin_requires_file_sha256")
        if not self.permission_evidence:
            raise ValueError("web_origin_requires_permission_evidence")
        return self


class ScoringRule(StrictModel):
    max_score: float | None = Field(default=None, gt=0, le=100)
    rule_known: bool = True
    strategy: ScoringStrategy
    partial_rule: dict[str, float] | None = None

    @field_validator("max_score", mode="before")
    @classmethod
    def finite_max_score(cls, value: object) -> object:
        if isinstance(value, (int, float)) and not isinstance(value, bool) and not math.isfinite(value):
            raise ValueError("max_score_must_be_finite")
        return value

    @field_validator("partial_rule")
    @classmethod
    def validate_partial_rule(cls, value: dict[str, float] | None) -> dict[str, float] | None:
        if value is None:
            return None
        if not value:
            raise ValueError("empty_partial_rule")
        for key, score in value.items():
            if not key or len(key) > 32:
                raise ValueError("invalid_partial_rule_key")
            if not math.isfinite(score):
                raise ValueError("partial_score_must_be_finite")
            if score < 0:
                raise ValueError("negative_partial_score")
        return value

    @model_validator(mode="after")
    def check_partial_rule(self) -> "ScoringRule":
        if self.max_score is None:
            if self.rule_known:
                raise ValueError("unknown_score_requires_rule_known_false")
            if self.partial_rule is not None:
                raise ValueError("partial_rule_requires_known_max_score")
            return self
        if not self.rule_known:
            raise ValueError("provided_score_requires_rule_known_true")
        if self.strategy == "partial_credit":
            if self.partial_rule is None:
                raise ValueError("known_partial_credit_requires_complete_partial_rule")
            keys = frozenset(self.partial_rule)
            if keys not in PARTIAL_RULE_KEY_GROUPS:
                raise ValueError("partial_rule_keys_must_be_complete_and_not_mixed")
            for key, score in self.partial_rule.items():
                if score > self.max_score:
                    raise ValueError("partial_score_exceeds_max")
                if key in PARTIAL_FULL_KEYS and score != self.max_score:
                    raise ValueError("partial_full_score_must_equal_max")
                if key in PARTIAL_ZERO_KEYS and score != 0:
                    raise ValueError("partial_zero_score_must_be_zero")
                if key in PARTIAL_MID_KEYS and not 0 <= score <= self.max_score:
                    raise ValueError("partial_mid_score_out_of_range")
        elif self.partial_rule is not None:
            raise ValueError("partial_rule_requires_partial_credit")
        return self


class QuestionStem(StrictModel):
    question_format: QuestionFormat
    title: TitleText
    text: BodyText
    raw_text: BodyText | None = None
    answer_mention: AnswerText | None = None
    options: list[QuestionOption] = Field(default_factory=list, max_length=4)
    blank_count: int = Field(default=0, ge=0, le=10)
    subquestion_count: int = Field(default=0, ge=0, le=20)
    figures: list[QuestionFigure] = Field(default_factory=list, max_length=20)
    source: QuestionSource
    scoring: ScoringRule
    difficulty_status: DifficultyStatus = "provided"
    difficulty_source: EvidenceText | None = Field(default=None, exclude_if=lambda value: value is None)
    needs_review: bool
    warnings: list[WarningText] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def check_difficulty_provenance(self) -> "QuestionStem":
        if self.difficulty_status == "estimated" and not self.difficulty_source:
            raise ValueError("estimated_difficulty_requires_source")
        return self

    @model_validator(mode="after")
    def check_question_shape(self) -> "QuestionStem":
        fmt = self.question_format
        keys = [option.key for option in self.options]

        if fmt in ("single_choice", "multiple_choice"):
            if keys != ["A", "B", "C", "D"]:
                raise ValueError("choice_requires_options_a_to_d")
            if len({_option_identity(option) for option in self.options}) != 4:
                if "duplicate_option_text" not in self.warnings:
                    raise ValueError("duplicate_option_text_requires_warning")
                if not self.needs_review:
                    raise ValueError("duplicate_option_text_requires_review")
            if self.blank_count != 0:
                raise ValueError("choice_blank_count_must_be_zero")
            expected = "all_or_nothing" if fmt == "single_choice" else "partial_credit"
            if self.scoring.strategy != expected:
                raise ValueError(f"choice_scoring_strategy_must_be_{expected}")
        elif fmt == "fill_blank":
            if self.options:
                raise ValueError("fill_must_not_have_options")
            if self.blank_count < 1:
                raise ValueError("fill_requires_blank_count")
            if self.scoring.strategy not in ("per_blank", "all_or_nothing"):
                raise ValueError("fill_scoring_strategy_invalid")
        else:  # solution
            if self.options:
                raise ValueError("solution_must_not_have_options")
            if self.blank_count != 0:
                raise ValueError("solution_blank_count_must_be_zero")
            if self.scoring.strategy not in ("rubric", "manual"):
                raise ValueError("solution_scoring_strategy_invalid")

        return self


class AnswerEvidence(StrictModel):
    raw_latex: BodyText | None = None
    final_answer_mention: AnswerText | None = None


class SingleChoiceAnswer(AnswerEvidence):
    kind: Literal["single"]
    value: Annotated[str, StringConstraints(strip_whitespace=True, pattern=OPTION_KEY_PATTERN)] | None = None


class MultipleChoiceAnswer(AnswerEvidence):
    kind: Literal["multiple"]
    values: list[
        Annotated[str, StringConstraints(strip_whitespace=True, pattern=OPTION_KEY_PATTERN)]
    ] | None = None

    @field_validator("values")
    @classmethod
    def validate_values(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if not 2 <= len(value) <= 4:
            raise ValueError("multiple_requires_two_to_four_letters")
        if len(set(value)) != len(value):
            raise ValueError("multiple_duplicate_letter")
        return sorted(value)


class FillBlankAnswer(AnswerEvidence):
    kind: Literal["fill"]
    blanks: list[list[BlankText]] | None = None

    @field_validator("blanks")
    @classmethod
    def validate_blanks(cls, value: list[list[str]] | None) -> list[list[str]] | None:
        if value is None:
            return None
        if not 1 <= len(value) <= 10:
            raise ValueError("fill_requires_one_to_ten_blanks")
        for group in value:
            if not 1 <= len(group) <= 10:
                raise ValueError("blank_requires_one_to_ten_values")
            if len({normalize_latex(item) for item in group}) != len(group):
                raise ValueError("duplicate_blank_value")
        return value


class SubAnswer(StrictModel):
    label: SubAnswerLabel
    text: BodyText


class SolutionAnswer(AnswerEvidence):
    kind: Literal["solution"]
    final: AnswerText | None = None
    subanswers: list[SubAnswer] = Field(default_factory=list, max_length=10)


QuestionAnswer = Annotated[
    SingleChoiceAnswer | MultipleChoiceAnswer | FillBlankAnswer | SolutionAnswer,
    Field(discriminator="kind"),
]


class QuestionExplanation(StrictModel):
    text: BodyText | None = None
    solution_latex: BodyText | None = None
    raw_solution_latex: BodyText | None = None
    final_answer_mention: AnswerText | None = None
    figures: list[QuestionFigure] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def require_content(self) -> "QuestionExplanation":
        if self.text is None and self.solution_latex is None:
            raise ValueError("explanation_requires_text_or_solution")
        return self


class GaokaoQuestionRecord(StrictModel):
    """One cleaned gaokao math question ready for controlled import."""

    source_key: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255, pattern=SOURCE_KEY_PATTERN)
    ]
    subject: Literal["math"] = "math"
    kind: Literal["exercise"] = "exercise"
    source_type: Literal["bank"] = "bank"
    created_by: None = None
    difficulty: int | None = Field(default=None, ge=1, le=3)
    verification_status: Literal["pending", "verified"] = "pending"
    verification_approved: bool = False
    stem: QuestionStem
    answer: QuestionAnswer | None = None
    explanation: QuestionExplanation | None = None
    knowledge_point_ids: list[Annotated[int, Field(gt=0, le=2_147_483_647)]] = Field(
        default_factory=list, max_length=20
    )

    @model_validator(mode="after")
    def check_record(self) -> "GaokaoQuestionRecord":
        match = SOURCE_KEY_RE.fullmatch(self.source_key)
        if match is None:
            raise ValueError("invalid_source_key")
        if int(match["year"]) != self.stem.source.year:
            raise ValueError("source_key_year_mismatch")
        if match["paper"] != self.stem.source.paper:
            raise ValueError("source_key_paper_mismatch")
        if int(match["number"]) != self.stem.source.number:
            raise ValueError("source_key_number_mismatch")

        fmt = self.stem.question_format
        answer = self.answer
        if answer is not None:
            expected = {
                "single_choice": SingleChoiceAnswer,
                "multiple_choice": MultipleChoiceAnswer,
                "fill_blank": FillBlankAnswer,
                "solution": SolutionAnswer,
            }[fmt]
            if not isinstance(answer, expected):
                raise ValueError("answer_kind_does_not_match_question_format")

            if fmt in ("single_choice", "multiple_choice"):
                option_keys = {option.key for option in self.stem.options}
                letters = {answer.value} if isinstance(answer, SingleChoiceAnswer) else set(answer.values or [])
                if letters - option_keys:
                    raise ValueError("answer_letter_not_in_options")
            elif fmt == "fill_blank" and answer.blanks is not None:
                if len(answer.blanks) != self.stem.blank_count:
                    raise ValueError("fill_blank_count_mismatch")

        if _answer_is_unknown(answer) and not self.stem.needs_review:
            raise ValueError("unknown_answer_requires_review")
        if self.explanation is None and not self.stem.needs_review:
            raise ValueError("missing_explanation_requires_review")
        if self.stem.warnings and not self.stem.needs_review:
            raise ValueError("warnings_require_review")

        if self.difficulty is None:
            if self.stem.difficulty_status != "unmapped":
                raise ValueError("unknown_difficulty_requires_unmapped_status")
        elif self.stem.difficulty_status not in ("provided", "estimated"):
            raise ValueError("provided_difficulty_requires_mapped_status")

        # Guard against the known draft adapter that injects placeholder
        # scores/difficulty while warning that they are unverified.
        if "scoring_unverified" in self.stem.warnings and self.stem.scoring.rule_known:
            raise ValueError("scoring_unverified_requires_rule_known_false")
        if "difficulty_unverified" in self.stem.warnings and self.difficulty is not None:
            raise ValueError("difficulty_unverified_requires_unknown_difficulty")

        if self.verification_status == "verified":
            if not self.verification_approved:
                raise ValueError("verified_requires_explicit_approval")
            if self.stem.needs_review:
                raise ValueError("verified_requires_review_complete")
            if self.stem.warnings:
                raise ValueError("verified_requires_no_warnings")
            if _answer_is_unknown(answer):
                raise ValueError("verified_requires_known_answer")
            if self.explanation is None:
                raise ValueError("verified_requires_explanation")
            if self.difficulty is None or self.stem.difficulty_status != "provided":
                raise ValueError("verified_requires_known_difficulty")
            if not self.stem.scoring.rule_known or self.stem.scoring.max_score is None:
                raise ValueError("verified_requires_known_score")
            if fmt in ("single_choice", "multiple_choice") and len(
                {_option_identity(option) for option in self.stem.options}
            ) != len(self.stem.options):
                raise ValueError("verified_requires_unique_options")

        computed = compute_content_hash(self.stem, answer, self.explanation)
        provided = self.stem.source.content_hash
        if provided is not None and provided != computed:
            raise ValueError("content_hash_mismatch")
        self.stem.source.content_hash = computed
        return self

    @property
    def dataset_revision(self) -> str:
        return self.stem.source.revision


def _answer_is_unknown(answer: QuestionAnswer | None) -> bool:
    if answer is None:
        return True
    if isinstance(answer, SingleChoiceAnswer):
        return answer.value is None
    if isinstance(answer, MultipleChoiceAnswer):
        return answer.values is None
    if isinstance(answer, FillBlankAnswer):
        return answer.blanks is None
    return False


def _canonical_answer(answer: QuestionAnswer | None) -> dict | None:
    if answer is None:
        return None
    if isinstance(answer, SingleChoiceAnswer):
        return {"kind": "single", "value": answer.value}
    if isinstance(answer, MultipleChoiceAnswer):
        return {"kind": "multiple", "values": answer.values}
    if isinstance(answer, FillBlankAnswer):
        blanks = [[normalize_latex(item) for item in group] for group in (answer.blanks or [])]
        return {"kind": "fill", "blanks": blanks}
    return {
        "kind": "solution",
        "final": normalize_latex(answer.final) if answer.final is not None else None,
        "subanswers": [
            {"label": normalize_latex(item.label), "text": normalize_latex(item.text)}
            for item in answer.subanswers
        ],
    }


def compute_content_hash(
    stem: QuestionStem,
    answer: QuestionAnswer | None,
    explanation: QuestionExplanation | None,
) -> str:
    """Return the stable ``sha256:`` hash used for idempotency/drift checks."""

    payload = {
        "question_format": stem.question_format,
        "text": normalize_latex(stem.text),
        "options": [
            [
                option.key,
                normalize_latex(option.text) if option.text is not None else None,
                option.figure.path if option.figure is not None else None,
            ]
            for option in stem.options
        ],
        "blank_count": stem.blank_count,
        "figures": [figure.path for figure in stem.figures],
        "answer": _canonical_answer(answer),
        "explanation": {
            "text": normalize_latex(explanation.text) if explanation and explanation.text else None,
            "solution_latex": (
                normalize_latex(explanation.solution_latex)
                if explanation and explanation.solution_latex
                else None
            ),
            "figures": [figure.path for figure in (explanation.figures if explanation else [])],
        },
    }
    serialized = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(serialized).hexdigest()


def contract_json_schema() -> dict:
    """JSON Schema committed at ``data/seeds/math/gaokao/schema.json``."""

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        **GaokaoQuestionRecord.model_json_schema(),
    }
