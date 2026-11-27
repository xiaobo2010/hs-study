"""Read model and grading helpers for the public gaokao math bank.

The bank rows are ``ContentItem`` records written by
``scripts/import_math_gaokao.py`` and validated by the frozen
``app.schemas.math_bank`` contract.  This service never writes ``ContentItem``;
it only answers two questions:

* how does a row look on the wire *without* leaking ``answer``/``explanation``?
* how is a submitted answer graded, and is the grading rule actually known?

Grading is deliberately conservative: a numeric ``score`` is only produced when
the question's own ``stem.scoring`` states a known rule (``rule_known=true`` and
a concrete ``max_score``).  Unknown rules still judge correctness (``correct``)
but return ``score=None`` plus ``score_status="rule_unknown"``.  No official
per-paper rule (6/3/2 …) is hard-coded here.

Two separate gates are exposed:

* ``answerable`` — the server will accept an attempt.  It only needs a usable
  answer key/structure; pending review, unknown scoring, missing figures or a
  missing explanation do **not** block correctness practice.
* ``practice_ready`` — the row is a fully reviewed artifact: verified, known
  answer + explanation, all figures ready, unique options, no warnings.  This is
  the only gate that may be presented as "complete"; it is never true for a
  pending row.
"""

from __future__ import annotations

import base64
import json
import math
import re
from dataclasses import dataclass
from typing import Any, Sequence

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ContentItem
from app.services.math_answers import answers_equivalent, multi_select_equivalent

BANK_SOURCE_PREFIX = "gaokao-math:"
QUESTION_FORMATS = ("single_choice", "multiple_choice", "fill_blank", "solution")
ANSWER_KIND_BY_FORMAT = {
    "single_choice": "single",
    "multiple_choice": "multiple",
    "fill_blank": "fill",
    "solution": "solution",
}
FIGURE_RANK = {"ready": 0, "pending": 1, "missing": 2}
FIGURE_STATUSES = ("ready", "pending", "missing")
MAX_ANSWER_TEXT = 4_000
MAX_BLANK_TEXT = 500
MAX_SUBCHECKS = 10
MAX_SUBCHECK_LABEL = 16

PAPER_NAMES = {
    "new-1": "新高考 I 卷",
    "new-2": "新高考 II 卷",
    "national-1": "全国 I 卷",
    "national-2": "全国 II 卷",
    "national-a-sci": "全国甲卷（理）",
    "national-a-li": "全国甲卷（文）",
    "national-b-sci": "全国乙卷（理）",
    "national-b-li": "全国乙卷（文）",
    "beijing": "北京卷",
    "shanghai": "上海卷",
    "shanghai-spring": "上海春考",
    "tianjin": "天津卷",
    "zhejiang": "浙江卷",
}

# ``partial_rule`` keys are authored by the data lane; accept the documented
# spellings instead of inventing one canonical shape.  A missing key for the
# current outcome means "rule unknown" — never a guessed score.
_FULL_KEYS = ("all_correct", "full", "correct", "exact", "full_score")
_PARTIAL_KEYS = ("partial_no_wrong", "partial", "subset", "partial_correct")
_ZERO_KEYS = ("any_wrong", "wrong", "zero", "incorrect", "wrong_answer")
_OUTCOME_KEYS = (("full", _FULL_KEYS), ("partial", _PARTIAL_KEYS), ("wrong", _ZERO_KEYS))
# No per-blank weights exist in the frozen schema: a ``per_blank`` strategy
# only implies an equal split when no weight map is present.  Uninterpretable
# weights must degrade to "rule unknown" rather than silently equal-splitting.
_PER_BLANK_WEIGHT_KEYS = ("blank_scores", "blank_weights", "per_blank_scores", "weights")

_SINGLE_LETTER = re.compile(r"^[A-D]$")
_LETTER_RUN = re.compile(r"^[A-D]+$")


class BankAnswerInvalid(Exception):
    """422 ``bank_answer_invalid`` — malformed submitted answer."""


class BankAnswerKindMismatch(Exception):
    """409 ``bank_answer_kind_mismatch`` — answer kind vs question format."""


class BankSelfScoreOutOfRange(Exception):
    """422 ``bank_self_score_out_of_range``."""


class BankSelfScoreWithoutMax(Exception):
    """422 ``bank_self_score_without_max``."""


@dataclass(frozen=True)
class BankScoring:
    max_score: float | None
    strategy: str | None
    partial_rule: dict[str, float] | None
    rule_known: bool
    method: str | None
    category_scores: dict[str, float] | None = None


# --------------------------------------------------------------------------
# row helpers
# --------------------------------------------------------------------------


def public_bank_filter() -> tuple:
    """Public, managed gaokao rows only.

    Both ``created_by IS NULL`` and the ``gaokao-math:`` prefix are required:
    the prefix keeps the bank distinct from seeds/private content even if a
    future import path forgets to leave ``created_by`` empty.
    """

    return (
        ContentItem.subject == "math",
        ContentItem.kind == "exercise",
        ContentItem.source_type == "bank",
        ContentItem.created_by.is_(None),
        ContentItem.source_key.like(f"{BANK_SOURCE_PREFIX}%"),
        ContentItem.verification_status.in_(("verified", "pending")),
    )


def public_bank_query() -> Select:
    return select(ContentItem).where(*public_bank_filter())


def _stem(item: ContentItem) -> dict[str, Any]:
    return item.stem if isinstance(item.stem, dict) else {}


def _source(item: ContentItem) -> dict[str, Any]:
    source = _stem(item).get("source")
    return source if isinstance(source, dict) else {}


def _answer(item: ContentItem) -> dict[str, Any] | None:
    return item.answer if isinstance(item.answer, dict) else None


def _explanation(item: ContentItem) -> dict[str, Any] | None:
    return item.explanation if isinstance(item.explanation, dict) else None


def source_year(item: ContentItem) -> int | None:
    value = _source(item).get("year")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def source_paper(item: ContentItem) -> str | None:
    value = _source(item).get("paper")
    return value if isinstance(value, str) and value else None


def source_number(item: ContentItem) -> int | None:
    value = _source(item).get("number")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def paper_name_of(item: ContentItem) -> str | None:
    """Explicit ``source.paper_name`` first, mapping second."""

    explicit = _source(item).get("paper_name")
    if isinstance(explicit, str) and explicit.strip():
        return explicit.strip()
    year, paper = source_year(item), source_paper(item)
    if year is None or paper is None:
        return None
    return f"{year}年{PAPER_NAMES.get(paper, paper)}"


def question_format(item: ContentItem) -> str | None:
    value = _stem(item).get("question_format")
    return value if value in QUESTION_FORMATS else None


DEFAULT_DIFFICULTY_STATUS = "unmapped"
DIFFICULTY_STATUSES = ("provided", "estimated", "unmapped")


def question_difficulty_status(item: ContentItem) -> str:
    value = _stem(item).get("difficulty_status")
    return value if value in DIFFICULTY_STATUSES else DEFAULT_DIFFICULTY_STATUS


def question_difficulty_source(item: ContentItem) -> str | None:
    value = _stem(item).get("difficulty_source")
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value or None


def question_difficulty(item: ContentItem) -> int | None:
    """Only explicit, imported difficulty is exposed; DB defaults are not truth."""

    if question_difficulty_status(item) not in ("provided", "estimated"):
        return None
    value = item.difficulty
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 1 <= value <= 3 else None


def stem_title(item: ContentItem) -> str:
    value = _stem(item).get("title")
    if isinstance(value, str) and value.strip():
        return value.strip()
    name, number = paper_name_of(item), source_number(item)
    if name is not None and number is not None:
        return f"{name} 第 {number} 题"
    return item.source_key or ""


def attribution(item: ContentItem) -> str | None:
    name = paper_name_of(item)
    if name is None:
        return None
    source = _source(item)
    license_name = source.get("license")
    if not isinstance(license_name, str) or not license_name:
        license_name = "授权信息未提供"
    if not source.get("repo_commit"):
        url = source.get("url")
        filename = source.get("file")
        origin = url if isinstance(url, str) and url.strip() else (
            f"上传文件：{filename}" if source.get("origin") == "upload" and isinstance(filename, str) and filename.strip()
            else "来源待核对"
        )
        return f"{name} · {origin}（{license_name}）"
    return f"{name} · DxAThing 汇编（{license_name}）"


def _parse_figure(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    path = value.get("path")
    if not isinstance(path, str) or not path:
        return None
    status = value.get("status")
    kind = value.get("kind")
    sha256 = value.get("sha256")
    source_ref = value.get("source_ref")
    alt = value.get("alt")
    return {
        "path": path,
        "alt": alt if isinstance(alt, str) else None,
        "status": status if status in FIGURE_STATUSES else "pending",
        "source_ref": source_ref if isinstance(source_ref, str) else None,
        "kind": kind if isinstance(kind, str) else None,
        "sha256": sha256 if isinstance(sha256, str) else None,
    }


def _raw_figures(item: ContentItem) -> list[Any]:
    figures = _stem(item).get("figures")
    return figures if isinstance(figures, list) else []


def _worst_figure_status(figures: list[Any]) -> str:
    if not figures:
        return "none"
    worst = "ready"
    for figure in figures:
        status = figure.get("status") if isinstance(figure, dict) else None
        if status not in FIGURE_STATUSES:
            status = "pending"
        if FIGURE_RANK[status] > FIGURE_RANK[worst]:
            worst = status
    return worst


def _option_figures(item: ContentItem) -> list[dict[str, Any]]:
    figures: list[dict[str, Any]] = []
    for option in _raw_options(item):
        figure = option.get("figure")
        if isinstance(figure, dict):
            figures.append(figure)
    return figures


def figure_status(item: ContentItem) -> str:
    """Public figure status: stem figures + option figures (worst wins).

    Explanation figures are deliberately excluded here: they are not part of
    the pre-submission surface.  ``explanation_figure_status`` covers them for
    the completeness gate.
    """

    return _worst_figure_status([*_raw_figures(item), *_option_figures(item)])


def explanation_figure_status(item: ContentItem) -> str:
    explanation = _explanation(item) or {}
    figures = explanation.get("figures")
    return _worst_figure_status(figures if isinstance(figures, list) else [])


def _figures(item: ContentItem) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for figure in _raw_figures(item):
        parsed = _parse_figure(figure)
        if parsed is not None:
            result.append(parsed)
    return result


def _raw_options(item: ContentItem) -> list[dict[str, Any]]:
    options = _stem(item).get("options")
    if not isinstance(options, list):
        return []
    return [option for option in options if isinstance(option, dict)]


def _option_identity(option: dict[str, Any]) -> str:
    text = option.get("text")
    if isinstance(text, str) and text.strip():
        return "text:" + re.sub(r"\s+", "", text)
    figure = option.get("figure")
    if isinstance(figure, dict) and isinstance(figure.get("path"), str):
        return "figure:" + figure["path"]
    return ""


def _option_keys(item: ContentItem) -> list[str]:
    return [
        option["key"]
        for option in _raw_options(item)
        if isinstance(option.get("key"), str)
    ]


def unique_options(item: ContentItem) -> bool:
    """Reject ambiguous A/B/C/D lists (duplicate text or duplicate figure)."""

    if question_format(item) not in ("single_choice", "multiple_choice"):
        return True
    options = _raw_options(item)
    keys = [option.get("key") for option in options]
    if not keys or len(set(keys)) != len(keys):
        return False
    identities = [_option_identity(option) for option in options]
    return all(identities) and len(set(identities)) == len(identities)


def _options(item: ContentItem) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for option in _raw_options(item):
        key = option.get("key")
        if not isinstance(key, str):
            continue
        text = option.get("text")
        raw_text = option.get("raw_text")
        result.append(
            {
                "key": key,
                "text": text if isinstance(text, str) else None,
                "raw_text": raw_text if isinstance(raw_text, str) else None,
                "figure": _parse_figure(option.get("figure")),
            }
        )
    return result


def _blank_count(item: ContentItem) -> int:
    value = _stem(item).get("blank_count")
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


def _subquestion_count(item: ContentItem) -> int:
    value = _stem(item).get("subquestion_count")
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


# --------------------------------------------------------------------------
# scoring metadata
# --------------------------------------------------------------------------


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def _coerce_score(value: Any) -> float | None:
    number = _finite_number(value)
    if number is None or number <= 0:
        return None
    return number


def _coerce_partial_rule(value: Any) -> dict[str, float] | None:
    if not isinstance(value, dict) or not value:
        return None
    result: dict[str, float] = {}
    for key, raw in value.items():
        if not isinstance(key, str) or not key:
            continue
        number = _finite_number(raw)
        if number is None or number < 0:
            continue
        result[key] = number
    return result or None


def _raw_scoring(item: ContentItem) -> dict[str, Any]:
    scoring = _stem(item).get("scoring")
    return scoring if isinstance(scoring, dict) else {}


def _category_key(rule: dict[str, float], aliases: Sequence[str]) -> str | None:
    """Resolve one outcome to a single alias; conflicting duplicates are invalid."""

    matches = [alias for alias in aliases if alias in rule]
    if not matches:
        return None
    if len({rule[alias] for alias in matches}) != 1:
        return None
    return matches[0]


def _multiple_category_scores(
    rule: dict[str, float] | None, max_score: float | None
) -> dict[str, float] | None:
    """Validate a full multiple-choice rule before trusting it.

    Complete means every outcome (full/partial/wrong) resolves to a key, all
    values are finite, ``0 <= wrong <= partial <= full <= max``, ``full == max``
    and ``wrong == 0``.  Anything else is "unknown" — never a guessed score.
    """

    if rule is None or max_score is None:
        return None
    resolved: dict[str, float] = {}
    for outcome, aliases in _OUTCOME_KEYS:
        key = _category_key(rule, aliases)
        if key is None:
            return None
        resolved[outcome] = rule[key]
    full, partial, wrong = resolved["full"], resolved["partial"], resolved["wrong"]
    if not math.isclose(full, max_score, rel_tol=0, abs_tol=1e-9):
        return None
    if not math.isclose(wrong, 0.0, rel_tol=0, abs_tol=1e-9):
        return None
    if not 0.0 <= wrong <= partial <= full <= max_score:
        return None
    return resolved


def _has_blank_weights(raw: dict[str, Any]) -> bool:
    """A per-blank weight map would invalidate the equal-split convention."""

    for key in _PER_BLANK_WEIGHT_KEYS:
        value = raw.get(key)
        if isinstance(value, (dict, list)) and value:
            return True
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return True
    return False


def _resolve_scoring(item: ContentItem) -> BankScoring:
    fmt = question_format(item)
    raw = _raw_scoring(item)
    max_score = _coerce_score(raw.get("max_score"))
    strategy = raw.get("strategy") if isinstance(raw.get("strategy"), str) else None
    partial_rule = _coerce_partial_rule(raw.get("partial_rule"))
    category_scores: dict[str, float] | None = None
    known = False
    method: str | None = None

    if raw.get("rule_known") is True and max_score is not None:
        if fmt == "single_choice":
            if strategy == "all_or_nothing" and partial_rule is None:
                known, method = True, "all_or_nothing"
        elif fmt == "multiple_choice":
            if strategy == "all_or_nothing" and partial_rule is None:
                known, method = True, "all_or_nothing"
            elif strategy == "partial_credit":
                category_scores = _multiple_category_scores(partial_rule, max_score)
                if category_scores is not None:
                    known, method = True, "partial_rule"
        elif fmt == "fill_blank":
            if strategy == "all_or_nothing" and partial_rule is None:
                known, method = True, "all_or_nothing"
            elif strategy == "per_blank" and partial_rule is None and not _has_blank_weights(raw):
                known, method = True, "per_blank_equal_split"
        elif fmt == "solution" and strategy in ("rubric", "manual"):
            known, method = True, "self_assessment"
    if fmt == "solution" and method is None:
        # Self-assessment still exists without a max, but a numeric self score
        # is refused until a known max appears.
        method = "self_assessment"

    return BankScoring(
        max_score=max_score,
        strategy=strategy,
        partial_rule=partial_rule,
        rule_known=known,
        method=method,
        category_scores=category_scores,
    )


def scoring_known(item: ContentItem) -> bool:
    """Read the explicit ``scoring.rule_known`` flag plus a complete rule."""

    return _resolve_scoring(item).rule_known


def bank_scoring(item: ContentItem) -> BankScoring:
    return _resolve_scoring(item)


def explanation_present(item: ContentItem) -> bool:
    explanation = _explanation(item)
    if explanation is None:
        return False
    for key in ("text", "solution_latex"):
        value = explanation.get(key)
        if isinstance(value, str) and value.strip():
            return True
    return False


def answer_known(item: ContentItem) -> bool:
    """Whether the row carries a full answer object (strictly verified shape)."""

    fmt = question_format(item)
    answer = _answer(item)
    if answer is None:
        return False
    if fmt == "single_choice":
        value = answer.get("value")
        return isinstance(value, str) and bool(_SINGLE_LETTER.match(value.strip().upper()))
    if fmt == "multiple_choice":
        values = answer.get("values")
        return isinstance(values, list) and bool(values)
    if fmt == "fill_blank":
        blanks = answer.get("blanks")
        count = _blank_count(item)
        if not isinstance(blanks, list) or not blanks or count <= 0:
            return False
        if len(blanks) != count:
            return False
        return all(isinstance(group, list) and group for group in blanks)
    if fmt == "solution":
        return answer.get("kind") == "solution"
    return False


def answerable(item: ContentItem) -> bool:
    """Server will accept an attempt for this row.

    Pending review, unknown scoring, missing explanation/figures and duplicate
    options with warnings must not block correctness training, so only the
    minimum gradeable structure is required here.
    """

    fmt = question_format(item)
    if fmt is None or not browsable(item):
        return False
    if fmt in ("single_choice", "multiple_choice") and not unique_options(item):
        return False
    answer = _answer(item)
    if fmt == "single_choice":
        if not isinstance(answer, dict):
            return False
        value = answer.get("value")
        if not isinstance(value, str):
            return False
        letter = value.strip().upper()
        return bool(_SINGLE_LETTER.match(letter)) and letter in _option_keys(item)
    if fmt == "multiple_choice":
        if not isinstance(answer, dict):
            return False
        values = answer.get("values")
        if not isinstance(values, list) or not values:
            return False
        return all(
            isinstance(raw, str) and (raw.strip().upper() in _option_keys(item))
            for raw in values
        )
    if fmt == "fill_blank":
        if not isinstance(answer, dict):
            return False
        blanks = answer.get("blanks")
        count = _blank_count(item)
        if not isinstance(blanks, list) or count <= 0 or len(blanks) != count:
            return False
        return all(isinstance(group, list) and group for group in blanks)
    # solution: self-assessment needs a reference explanation, the answer key
    # may legitimately be null (never synthesized from final_answer_mention).
    return explanation_present(item)


def practice_ready(item: ContentItem) -> bool:
    """Only a fully reviewed row may ever be presented as complete."""

    stem = _stem(item)
    warnings = stem.get("warnings")
    return (
        item.verification_status == "verified"
        and answer_known(item)
        and explanation_present(item)
        and figure_status(item) in ("none", "ready")
        and explanation_figure_status(item) in ("none", "ready")
        and unique_options(item)
        and not bool(stem.get("needs_review"))
        and not (isinstance(warnings, list) and warnings)
    )


def browsable(item: ContentItem) -> bool:
    """Row has everything the browse/detail contract needs."""

    return (
        question_format(item) is not None
        and source_year(item) is not None
        and source_paper(item) is not None
        and source_number(item) is not None
    )


def answer_payload(item: ContentItem) -> dict[str, Any] | None:
    return _answer(item)


def explanation_payload(item: ContentItem) -> dict[str, Any] | None:
    return _explanation(item)


def subquestion_labels(item: ContentItem) -> list[str]:
    answer = _answer(item) or {}
    subanswers = answer.get("subanswers")
    if not isinstance(subanswers, list):
        return []
    labels: list[str] = []
    for subanswer in subanswers:
        if isinstance(subanswer, dict) and isinstance(subanswer.get("label"), str):
            labels.append(subanswer["label"])
    return labels


# --------------------------------------------------------------------------
# wire shapes (no answer / explanation here)
# --------------------------------------------------------------------------


def list_item(item: ContentItem) -> dict[str, Any]:
    scoring = bank_scoring(item)
    return {
        "source_key": item.source_key,
        "title": stem_title(item),
        "year": source_year(item),
        "paper": source_paper(item),
        "paper_name": paper_name_of(item),
        "number": source_number(item),
        "question_format": question_format(item),
        "difficulty": question_difficulty(item),
        "difficulty_status": question_difficulty_status(item),
        "difficulty_source": question_difficulty_source(item),
        "figure_status": figure_status(item),
        "needs_review": bool(_stem(item).get("needs_review")),
        "verification_status": item.verification_status,
        "answerable": answerable(item),
        "practice_ready": practice_ready(item),
        "scoring": {
            "max_score": scoring.max_score,
            "strategy": scoring.strategy,
            "rule_known": scoring.rule_known,
        },
    }


def detail(item: ContentItem) -> dict[str, Any]:
    scoring = bank_scoring(item)
    stem = _stem(item)
    warnings = stem.get("warnings")
    text = stem.get("text")
    raw_text = stem.get("raw_text")
    return {
        "source_key": item.source_key,
        "title": stem_title(item),
        "question_format": question_format(item),
        "year": source_year(item),
        "paper": source_paper(item),
        "paper_name": paper_name_of(item),
        "number": source_number(item),
        "difficulty": question_difficulty(item),
        "difficulty_status": question_difficulty_status(item),
        "difficulty_source": question_difficulty_source(item),
        "needs_review": bool(stem.get("needs_review")),
        "warnings": [w for w in warnings if isinstance(w, str)] if isinstance(warnings, list) else [],
        "verification_status": item.verification_status,
        "answerable": answerable(item),
        "practice_ready": practice_ready(item),
        "figure_status": figure_status(item),
        "stem": {
            "text": text if isinstance(text, str) else "",
            "raw_text": raw_text if isinstance(raw_text, str) else None,
            "options": _options(item),
            "blank_count": _blank_count(item),
            "subquestion_count": _subquestion_count(item),
            "figures": _figures(item),
            "difficulty_status": question_difficulty_status(item),
            "difficulty_source": question_difficulty_source(item),
        },
        "scoring": {
            "max_score": scoring.max_score,
            "strategy": scoring.strategy,
            "partial_rule": scoring.partial_rule,
            "rule_known": scoring.rule_known,
            "rule_source": None,
        },
        "subquestion_labels": subquestion_labels(item),
        "has_explanation": explanation_present(item),
        "attribution": attribution(item),
    }


# --------------------------------------------------------------------------
# filtering / pagination
# --------------------------------------------------------------------------


def encode_cursor(item_id: int) -> str:
    payload = json.dumps({"id": item_id}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def decode_cursor(cursor: str) -> int:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()))
        value = payload["id"]
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError
        return value
    except Exception as exc:  # noqa: BLE001 - normalised below
        raise ValueError("invalid_cursor") from exc


def _matches(
    item: ContentItem,
    *,
    years: set[int] | None,
    paper: str | None,
    formats: set[str] | None,
    difficulty: int | None,
    knowledge_point_id: int | None,
    has_figure: bool | None,
    needs_review: bool | None,
) -> bool:
    if years is not None and source_year(item) not in years:
        return False
    if paper is not None and source_paper(item) != paper:
        return False
    if formats is not None and question_format(item) not in formats:
        return False
    if difficulty is not None and question_difficulty(item) != difficulty:
        return False
    if knowledge_point_id is not None:
        ids = item.knowledge_point_ids or []
        if knowledge_point_id not in ids:
            return False
    if has_figure is not None and (figure_status(item) != "none") != has_figure:
        return False
    if needs_review is not None and bool(_stem(item).get("needs_review")) != needs_review:
        return False
    return True


async def list_questions(
    db: AsyncSession,
    *,
    years: Sequence[int] | None = None,
    paper: str | None = None,
    formats: Sequence[str] | None = None,
    difficulty: int | None = None,
    knowledge_point_id: int | None = None,
    has_figure: bool | None = None,
    needs_review: bool | None = None,
    cursor: str | None = None,
    limit: int = 20,
    include_pending: bool = True,
) -> tuple[list[ContentItem], str | None]:
    rows = (await db.execute(public_bank_query())).scalars().all()
    year_set = set(years) if years else None
    format_set = {value for value in formats if value in QUESTION_FORMATS} if formats else None
    selected = [
        item
        for item in rows
        if browsable(item)
        and (include_pending or item.verification_status == "verified")
        and _matches(
            item,
            years=year_set,
            paper=paper,
            formats=format_set,
            difficulty=difficulty,
            knowledge_point_id=knowledge_point_id,
            has_figure=has_figure,
            needs_review=needs_review,
        )
    ]
    selected.sort(key=lambda item: item.id)
    if cursor:
        cursor_id = decode_cursor(cursor)
        selected = [item for item in selected if item.id > cursor_id]
    page = selected[: limit + 1]
    has_more = len(page) > limit
    page = page[:limit]
    next_cursor = encode_cursor(page[-1].id) if has_more and page else None
    return page, next_cursor


async def papers(
    db: AsyncSession, *, include_pending: bool = True
) -> list[dict[str, Any]]:
    rows = (await db.execute(public_bank_query())).scalars().all()
    grouped: dict[tuple[int, str], list[ContentItem]] = {}
    for item in rows:
        fmt = question_format(item)
        year, paper = source_year(item), source_paper(item)
        if fmt is None or year is None or paper is None:
            continue
        if not include_pending and item.verification_status != "verified":
            continue
        grouped.setdefault((year, paper), []).append(item)

    result: list[dict[str, Any]] = []
    for (year, paper), items in sorted(grouped.items()):
        counts = {fmt: 0 for fmt in QUESTION_FORMATS}
        known = {fmt: True for fmt in QUESTION_FORMATS}
        for item in items:
            fmt = question_format(item)
            counts[fmt] += 1
            known[fmt] = known[fmt] and scoring_known(item)
        result.append(
            {
                "year": year,
                "paper": paper,
                "paper_name": paper_name_of(items[0]),
                "counts": {fmt: counts[fmt] for fmt in QUESTION_FORMATS},
                "scoring_known": {
                    fmt: bool(counts[fmt]) and known[fmt] for fmt in QUESTION_FORMATS
                },
            }
        )
    return result


# --------------------------------------------------------------------------
# grading
# --------------------------------------------------------------------------


def _expand_letters(raw: Any) -> list[str]:
    """Expand ``"BC"`` / ``"B,C"`` / ``" b c "`` into ``["B", "C"]``."""

    if not isinstance(raw, str):
        raise BankAnswerInvalid()
    text = re.sub(r"[\s,，、;；/|]+", "", raw.strip().upper())
    if not text or not _LETTER_RUN.match(text):
        raise BankAnswerInvalid()
    return list(text)


def _normalize_letter(raw: Any) -> str:
    if not isinstance(raw, str):
        raise BankAnswerInvalid()
    letter = raw.strip().upper()
    if not _SINGLE_LETTER.match(letter):
        raise BankAnswerInvalid()
    return letter


def _rule_payload(scoring: BankScoring, known: bool, method: str | None) -> dict[str, Any]:
    return {"strategy": scoring.strategy, "known": known, "method": method}


def _all_or_nothing(
    scoring: BankScoring, correct: bool
) -> tuple[float | None, str, dict[str, Any]]:
    if scoring.rule_known and scoring.max_score is not None:
        return (
            scoring.max_score if correct else 0.0,
            "scored",
            _rule_payload(scoring, True, "all_or_nothing"),
        )
    return None, "rule_unknown", _rule_payload(scoring, False, None)


def _partial_rule_score(
    scoring: BankScoring, expected: set[str], selected: set[str]
) -> tuple[float | None, str, dict[str, Any]]:
    correct = selected == expected
    if scoring.strategy == "all_or_nothing":
        return _all_or_nothing(scoring, correct)
    if not scoring.rule_known or scoring.category_scores is None:
        return None, "rule_unknown", _rule_payload(scoring, False, None)
    if correct:
        outcome = "full"
    elif selected and selected < expected:
        outcome = "partial"
    else:
        outcome = "wrong"
    return (
        round(float(scoring.category_scores[outcome]), 2),
        "scored",
        _rule_payload(scoring, True, "partial_rule"),
    )


def grade_answer(item: ContentItem, payload: dict[str, Any]) -> dict[str, Any]:
    """Grade one submitted answer and return the response envelope.

    Raises ``BankAnswerKindMismatch`` / ``BankAnswerInvalid`` /
    ``BankSelfScoreOutOfRange`` / ``BankSelfScoreWithoutMax``.
    """

    fmt = question_format(item)
    kind = payload.get("kind")
    if ANSWER_KIND_BY_FORMAT.get(fmt or "") != kind:
        raise BankAnswerKindMismatch()

    expected = _answer(item)
    scoring = bank_scoring(item)

    if fmt == "single_choice":
        return _grade_single(item, payload, expected, scoring)
    if fmt == "multiple_choice":
        return _grade_multiple(item, payload, expected, scoring)
    if fmt == "fill_blank":
        return _grade_fill(item, payload, expected, scoring)
    return _grade_solution(item, payload, scoring)


def _grade_single(
    item: ContentItem,
    payload: dict[str, Any],
    expected: dict[str, Any] | None,
    scoring: BankScoring,
) -> dict[str, Any]:
    value = _normalize_letter(payload.get("value"))
    option_keys = _option_keys(item)
    if option_keys and value not in option_keys:
        raise BankAnswerInvalid()
    expected_value = expected.get("value") if expected else None
    if not isinstance(expected_value, str):
        raise BankAnswerInvalid()
    expected_letter = expected_value.strip().upper()
    correct = value == expected_letter
    score, score_status, rule = _all_or_nothing(scoring, correct)
    return {
        "correct": correct,
        "self_assessed_correct": None,
        "detail": {
            "per_option": {key: key == expected_letter for key in option_keys},
            "selected": [value],
        },
        "score": score,
        "max_score": scoring.max_score,
        "score_status": score_status,
        "rule": rule,
        "submitted": {"kind": "single", "value": value},
    }


def _grade_multiple(
    item: ContentItem,
    payload: dict[str, Any],
    expected: dict[str, Any] | None,
    scoring: BankScoring,
) -> dict[str, Any]:
    raw_values = payload.get("values")
    if not isinstance(raw_values, list) or not raw_values:
        raise BankAnswerInvalid()
    option_keys = _option_keys(item)
    letters: set[str] = set()
    for raw in raw_values:
        for letter in _expand_letters(raw):
            if option_keys and letter not in option_keys:
                raise BankAnswerInvalid()
            letters.add(letter)
    if option_keys and not letters <= set(option_keys):
        raise BankAnswerInvalid()
    if len(letters) > (len(option_keys) or 4):
        raise BankAnswerInvalid()

    raw_expected = expected.get("values") if expected else None
    if not isinstance(raw_expected, list) or not raw_expected:
        raise BankAnswerInvalid()
    expected_set = {_normalize_letter(raw) for raw in raw_expected}
    selected = sorted(letters)
    correct = multi_select_equivalent(sorted(expected_set), selected)
    score, score_status, rule = _partial_rule_score(scoring, expected_set, letters)
    return {
        "correct": correct,
        "self_assessed_correct": None,
        "detail": {
            "per_option": {key: key in expected_set for key in option_keys},
            "selected": selected,
        },
        "score": score,
        "max_score": scoring.max_score,
        "score_status": score_status,
        "rule": rule,
        "submitted": {"kind": "multiple", "values": selected},
    }


def _grade_fill(
    item: ContentItem,
    payload: dict[str, Any],
    expected: dict[str, Any] | None,
    scoring: BankScoring,
) -> dict[str, Any]:
    raw_blanks = payload.get("blanks")
    if not isinstance(raw_blanks, list):
        raise BankAnswerInvalid()
    groups = expected.get("blanks") if expected else None
    if not isinstance(groups, list) or not groups:
        raise BankAnswerInvalid()
    if len(raw_blanks) != len(groups):
        raise BankAnswerInvalid()

    submitted: list[str] = []
    for raw in raw_blanks:
        if not isinstance(raw, str):
            raise BankAnswerInvalid()
        text = raw.strip()
        if not text or len(text) > MAX_BLANK_TEXT:
            raise BankAnswerInvalid()
        submitted.append(text)

    per_blank: list[dict[str, Any]] = []
    matched_count = 0
    for index, (text, group) in enumerate(zip(submitted, groups, strict=True)):
        if not isinstance(group, list) or not group:
            raise BankAnswerInvalid()
        matched = any(
            isinstance(accepted, str) and answers_equivalent(accepted, text)
            for accepted in group
        )
        matched_count += int(matched)
        per_blank.append(
            {
                "index": index,
                "label": str(index + 1),
                "matched": matched,
                "accepted": [value for value in group if isinstance(value, str)],
            }
        )

    total = len(groups)
    correct = matched_count == total
    if scoring.strategy == "all_or_nothing":
        score, score_status, rule = _all_or_nothing(scoring, correct)
    elif scoring.method == "per_blank_equal_split" and scoring.max_score is not None:
        score = round(scoring.max_score * matched_count / total, 2)
        score_status = "scored"
        rule = _rule_payload(scoring, True, "per_blank_equal_split")
    else:
        score, score_status, rule = None, "rule_unknown", _rule_payload(scoring, False, None)

    return {
        "correct": correct,
        "self_assessed_correct": None,
        "detail": {"per_blank": per_blank},
        "score": score,
        "max_score": scoring.max_score,
        "score_status": score_status,
        "rule": rule,
        "submitted": {"kind": "fill", "blanks": submitted},
    }


def _validate_solution_text(payload: dict[str, Any]) -> str:
    raw = payload.get("text")
    if not isinstance(raw, str):
        raise BankAnswerInvalid()
    text = raw.strip()
    if not text or len(text) > MAX_ANSWER_TEXT:
        raise BankAnswerInvalid()
    return text


def _grade_solution(
    item: ContentItem,
    payload: dict[str, Any],
    scoring: BankScoring,
) -> dict[str, Any]:
    text = _validate_solution_text(payload)
    self_grade = payload.get("self_grade")
    score: float | None = None
    score_status = "none"
    detail: dict[str, Any] | None = None
    self_assessed: bool | None = None
    submitted: dict[str, Any] = {"kind": "solution", "text": text}
    rule = _rule_payload(scoring, scoring.rule_known, "self_assessment")

    if self_grade is not None:
        if not isinstance(self_grade, dict):
            raise BankAnswerInvalid()
        raw_score = self_grade.get("self_score")
        raw_subchecks = self_grade.get("subchecks")
        if raw_score is None and raw_subchecks is None:
            raise BankAnswerInvalid()

        per_sub: list[dict[str, Any]] | None = None
        if raw_score is not None:
            if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)):
                raise BankAnswerInvalid()
            if scoring.max_score is None or not scoring.rule_known:
                raise BankSelfScoreWithoutMax()
            if raw_score < 0 or raw_score > scoring.max_score:
                raise BankSelfScoreOutOfRange()
            score = round(float(raw_score), 2)

        if raw_subchecks is not None:
            if not isinstance(raw_subchecks, list) or len(raw_subchecks) > MAX_SUBCHECKS:
                raise BankAnswerInvalid()
            per_sub = []
            for raw in raw_subchecks:
                if not isinstance(raw, dict):
                    raise BankAnswerInvalid()
                label, correct = raw.get("label"), raw.get("correct")
                if not isinstance(label, str):
                    raise BankAnswerInvalid()
                label = label.strip()
                if not label or len(label) > MAX_SUBCHECK_LABEL:
                    raise BankAnswerInvalid()
                if not isinstance(correct, bool):
                    raise BankAnswerInvalid()
                per_sub.append({"label": label, "correct": correct})
            if per_sub:
                self_assessed = all(entry["correct"] for entry in per_sub)
            detail = {"per_sub": per_sub}

        if score is None and not per_sub:
            raise BankAnswerInvalid()
        score_status = "self"
        submitted["selfGrade"] = {
            key: value
            for key, value in {
                "selfScore": score,
                "subchecks": per_sub,
            }.items()
            if value is not None
        }

    return {
        "correct": None,
        "self_assessed_correct": self_assessed,
        "detail": detail,
        "score": score,
        "max_score": scoring.max_score,
        "score_status": score_status,
        "rule": rule,
        "submitted": submitted,
    }


def snapshot(attempt_id: int, item: ContentItem, result: dict[str, Any]) -> dict[str, Any]:
    """Response envelope assembled from a grading result."""

    return {
        "attempt_id": attempt_id,
        "source_key": item.source_key,
        "question_format": question_format(item),
        "verification_status": item.verification_status,
        "correct": result.get("correct"),
        "self_assessed_correct": result.get("self_assessed_correct"),
        "detail": result.get("detail"),
        "score": result.get("score"),
        "max_score": result.get("max_score"),
        "score_status": result.get("score_status", "none"),
        "rule": result.get("rule") or {"strategy": None, "known": False, "method": None},
        "expected": _answer(item),
        "explanation": _explanation(item),
        "submitted_answer": result.get("submitted"),
    }
