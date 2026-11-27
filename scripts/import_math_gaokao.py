#!/usr/bin/env python3
"""Controlled importer for the public gaokao math bank.

Input is cleaned JSONL (one record per line) or JSON (array / {"questions": []}),
validated by :mod:`app.schemas.math_bank` *before* touching the database.

Safety properties:

* ``--dry-run`` works inside a transaction that is always rolled back and never
  creates tables.
* ``--apply`` requires an explicit ``--confirm-revision`` equal to the dataset
  revision (or an interactive confirmation).
* Only public rows under ``gaokao-math:`` are considered; private/user rows and
  rows outside the target set are never written.
* Re-running the same dataset is idempotent and keeps row IDs.
* A target row whose stored provenance/hash drifted is rejected; the whole
  batch is aborted instead of partially overwriting reviewed content.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError

from app.db.engine import SessionLocal, engine
from app.models import ContentItem
from app.schemas.math_bank import GaokaoQuestionRecord, normalize_latex

TARGET_PREFIX = "gaokao-math:"
FORMAT_ORDER = ("single_choice", "multiple_choice", "fill_blank", "solution")
DEFAULT_SOURCE_REVISION = "20261123"

SECTION_MAP = {
    "单选题": "single_choice",
    "多选题": "multiple_choice",
    "填空题": "fill_blank",
    "解答题": "solution",
    "选考题：解答题": "elective_solution",
}
SCORING_STRATEGY = {
    "single_choice": "all_or_nothing",
    "multiple_choice": "partial_credit",
    "fill_blank": "per_blank",
    "solution": "rubric",
}
QUESTION_TYPES = frozenset(SCORING_STRATEGY)


class DatasetError(Exception):
    def __init__(self, issues: list[dict[str, Any]]):
        super().__init__("dataset validation failed")
        self.issues = issues


class AdapterError(Exception):
    pass


def _issue(index: int, source_key: Any, loc: str, kind: str, message: str) -> dict[str, Any]:
    return {
        "index": index,
        "source_key": source_key if isinstance(source_key, str) else None,
        "loc": loc,
        "type": kind,
        "message": message,
    }


def _load_input(path: Path) -> tuple[list[Any], str | None]:
    if not path.is_file():
        raise DatasetError([_issue(-1, None, "input", "missing_input", f"missing input file: {path}")])
    suffix = path.suffix.lower()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise DatasetError([_issue(-1, None, "input", "read_error", str(error))]) from error

    if suffix in (".jsonl", ".ndjson"):
        items: list[Any] = []
        for line_number, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise DatasetError(
                    [
                        _issue(
                            len(items),
                            None,
                            "line",
                            "invalid_json",
                            f"line {line_number}: {error}",
                        )
                    ]
                ) from error
        return items, None

    if suffix == ".json":
        try:
            document = json.loads(text)
        except json.JSONDecodeError as error:
            raise DatasetError([_issue(-1, None, "document", "invalid_json", str(error))]) from error
        if isinstance(document, list):
            return document, None
        if isinstance(document, dict):
            questions = document.get("questions")
            if not isinstance(questions, list):
                raise DatasetError(
                    [_issue(-1, None, "questions", "missing_questions", "JSON object must contain a questions array")]
                )
            revision = document.get("revision")
            if revision is not None and not isinstance(revision, str):
                raise DatasetError(
                    [_issue(-1, None, "revision", "invalid_revision", "dataset revision must be a string")]
                )
            return questions, revision
        raise DatasetError([_issue(-1, None, "document", "invalid_document", "JSON must be an array or object")])

    raise DatasetError(
        [_issue(-1, None, "input", "unsupported_suffix", f"expected .jsonl or .json, got {suffix or '<none>'}")]
    )


def _is_intermediate(item: dict) -> bool:
    return "question_type" in item and "stem_latex" in item


def _safe_token(value: str) -> str:
    token = re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_")
    return token[:80] or "figure"


def _figure_from_intermediate(source_key: str, figure: dict, role: str, index: int) -> dict:
    ref = figure.get("ref") or ""
    kind = figure.get("kind")
    if kind not in ("tikz", "bitmap", "composite"):
        kind = "unknown"
    ext = ".png" if kind == "bitmap" or ref.lower().endswith((".png", ".jpg", ".jpeg")) else ".svg"
    path = f"/math/figures/pending/{source_key.replace(':', '/')}/{_safe_token(role)}_{index}{ext}"
    sha = figure.get("sha256")
    return {
        "path": path,
        "alt": (f"{role}：{ref}"[:500] if ref else None),
        "status": "missing" if kind == "composite" else "pending",
        "source_ref": ref or None,
        "kind": kind,
        "sha256": sha if isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha) else None,
    }


def _option_from_intermediate(
    source_key: str, choice: dict, index: int
) -> tuple[dict, list[str]]:
    warnings: list[str] = []
    key = choice.get("key")
    text = str(choice.get("text_latex") or "").strip()
    raw_text = choice.get("raw_text_latex") or None
    figure_ref = choice.get("figure_ref")
    figure = None
    if figure_ref:
        figure = _figure_from_intermediate(
            source_key, {"ref": figure_ref, "kind": "unknown"}, f"choice_{key}", index
        )
        warnings.append("image_choice_pending")
    if not text and figure is None:
        warnings.append("empty_option_text")
    return (
        {
            "key": key,
            "text": text or None,
            "raw_text": raw_text if isinstance(raw_text, str) and raw_text.strip() else None,
            "figure": figure,
        },
        warnings,
    )


def _answer_from_intermediate(item: dict, warnings: list[str]) -> dict | None:
    qtype = item["question_type"]
    raw = item.get("answer") or {}
    status = raw.get("status")
    kind = raw.get("kind")
    value = raw.get("value")
    evidence = {
        "raw_latex": raw.get("raw_latex") if isinstance(raw.get("raw_latex"), str) else None,
        "final_answer_mention": (
            raw.get("final_answer_mention")
            if isinstance(raw.get("final_answer_mention"), str)
            else None
        ),
    }

    result = None
    if status == "provided":
        if (
            qtype == "single_choice"
            and kind == "single_choice"
            and isinstance(value, str)
            and re.fullmatch(r"[A-D]", value.strip().upper())
        ):
            result = {"kind": "single", "value": value.strip().upper(), **evidence}
        elif qtype == "multiple_choice" and kind == "multiple_choice" and isinstance(value, list):
            letters = [str(letter).strip().upper() for letter in value if isinstance(letter, str)]
            if (
                2 <= len(letters) <= 4
                and len(set(letters)) == len(letters)
                and all(re.fullmatch(r"[A-D]", letter) for letter in letters)
            ):
                result = {"kind": "multiple", "values": letters, **evidence}
            else:
                warnings.append("answer_value_invalid")
        elif qtype == "fill_blank" and kind == "fill_blank" and isinstance(value, list) and value:
            blanks = [[str(blank)] for blank in value if isinstance(blank, str) and blank.strip()]
            if len(blanks) == len(value) == item.get("blank_count"):
                result = {"kind": "fill", "blanks": blanks, **evidence}
            else:
                warnings.append("fill_blank_count_mismatch")
        elif qtype == "solution" and kind == "solution":
            pass
        else:
            warnings.append("answer_kind_mismatch")
    elif status in ("needs_review", "missing"):
        if qtype != "solution":
            warnings.append(f"answer_status_{status}")
    elif status:
        warnings.append("answer_status_unknown")

    if result is None and qtype == "solution":
        result = {"kind": "solution", "final": None, "subanswers": [], **evidence}

    if result is None:
        warnings.append("answer_missing")
    return result


def _adapt_intermediate(item: dict, revision: str) -> dict:
    qtype = item.get("question_type")
    if qtype not in QUESTION_TYPES:
        raise AdapterError(f"unsupported_question_type:{qtype}")
    source_key = item.get("source_key")
    if not isinstance(source_key, str) or not source_key:
        raise AdapterError("missing_source_key")
    source = item.get("source")
    if not isinstance(source, dict):
        raise AdapterError("missing_source")
    for key in ("year", "paper", "number", "commit", "license"):
        if source.get(key) in (None, ""):
            raise AdapterError(f"missing_source_{key}")

    warnings: list[str] = []
    review = item.get("review") or {}
    for issue in review.get("issues") or []:
        warnings.append(str(issue))
    for note in review.get("notes") or []:
        warnings.append(f"note:{note}")
    if review.get("status") not in (None, "ok"):
        warnings.append(f"review_{review.get('status')}")

    blank_count = item.get("blank_count")
    if not isinstance(blank_count, int) or isinstance(blank_count, bool):
        blank_count = 0

    options: list[dict] = []
    for index, choice in enumerate(item.get("choices") or [], 1):
        if not isinstance(choice, dict):
            warnings.append("invalid_choice")
            continue
        option, option_warnings = _option_from_intermediate(source_key, choice, index)
        options.append(option)
        warnings.extend(option_warnings)

    if qtype in ("single_choice", "multiple_choice"):
        identities = [
            normalize_latex(option["text"])
            if option["text"] is not None
            else ("figure:" + option["figure"]["path"] if option["figure"] else "")
            for option in options
        ]
        if len(set(identities)) != len(identities):
            warnings.append("duplicate_option_text")

    duplicate_of = item.get("duplicate_of")
    if duplicate_of is not None:
        if not isinstance(duplicate_of, str) or not duplicate_of:
            warnings.append("duplicate_of_invalid")
            duplicate_of = None
        else:
            warnings.append("duplicate_exact")

    stem_figures: list[dict] = []
    solution_figures: list[dict] = []
    for index, figure in enumerate(item.get("figures") or [], 1):
        if not isinstance(figure, dict):
            warnings.append("invalid_figure")
            continue
        role = str(figure.get("role") or "figure")
        model = _figure_from_intermediate(source_key, figure, role, index)
        if role == "solution":
            solution_figures.append(model)
        else:
            stem_figures.append(model)
        if model["kind"] == "composite":
            warnings.append("composite_figure_not_rendered")
        else:
            warnings.append("figure_pending")
        if figure.get("exists") is False:
            warnings.append("figure_source_missing")

    answer = _answer_from_intermediate(item, warnings)
    raw_answer = item.get("answer") or {}
    answer_mention = (
        raw_answer.get("final_answer_mention")
        if isinstance(raw_answer, dict)
        and isinstance(raw_answer.get("final_answer_mention"), str)
        and raw_answer["final_answer_mention"].strip()
        else None
    )

    solution = item.get("solution") or {}
    explanation = None
    if isinstance(solution, dict) and isinstance(solution.get("latex"), str) and solution["latex"].strip():
        explanation = {
            "text": None,
            "solution_latex": solution["latex"],
            "raw_solution_latex": (
                solution.get("raw_latex")
                if isinstance(solution.get("raw_latex"), str) and solution["raw_latex"].strip()
                else None
            ),
            "final_answer_mention": (
                solution.get("final_answer_mention")
                if isinstance(solution.get("final_answer_mention"), str)
                else None
            ),
            "figures": solution_figures,
        }
    else:
        warnings.append("solution_missing")

    points = item.get("points")
    if isinstance(points, (int, float)) and not isinstance(points, bool) and points > 0:
        max_score = float(points)
        rule_known = True
    else:
        max_score = None
        rule_known = False
        if item.get("points_status") == "provided" or points is not None:
            warnings.append("points_missing_or_invalid")

    difficulty = item.get("difficulty")
    if isinstance(difficulty, int) and not isinstance(difficulty, bool) and 1 <= difficulty <= 3:
        difficulty_value = difficulty
        difficulty_status = "provided"
    else:
        difficulty_value = None
        difficulty_status = "unmapped"
        if difficulty is not None:
            warnings.append("difficulty_invalid")

    raw_section = source.get("section")
    section = SECTION_MAP.get(raw_section) if isinstance(raw_section, str) else None
    if section is None:
        section = qtype
        warnings.append("section_unmapped")

    paper_name = source.get("paper_name")
    number = source["number"]
    if isinstance(paper_name, str) and paper_name.strip():
        title = f"{paper_name} 第{number}题"
    else:
        title = f"{source['year']}年{source['paper']}卷 第{number}题"

    source_content_hash = item.get("content_hash")
    if source_content_hash is not None and not (
        isinstance(source_content_hash, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", source_content_hash)
    ):
        warnings.append("source_content_hash_invalid")
        source_content_hash = None

    file_sha256 = source.get("file_sha256")
    if file_sha256 is not None and not (
        isinstance(file_sha256, str) and re.fullmatch(r"[0-9a-f]{64}", file_sha256)
    ):
        warnings.append("file_sha256_invalid")
        file_sha256 = None

    upstream_license = source.get("upstream_license")
    if upstream_license != "CC BY 4.0":
        if upstream_license is not None:
            warnings.append("upstream_license_unknown")
        upstream_license = None

    warnings = sorted({warning[:200] for warning in warnings if warning})[:50]

    return {
        "source_key": source_key,
        "difficulty": difficulty_value,
        "stem": {
            "question_format": qtype,
            "title": title,
            "text": item.get("stem_latex"),
            "raw_text": item.get("raw_stem_latex") or None,
            "answer_mention": answer_mention,
            "options": options,
            "blank_count": blank_count,
            "subquestion_count": item.get("subquestion_count") or 0,
            "figures": stem_figures,
            "source": {
                "year": source["year"],
                "paper": source["paper"],
                "number": number,
                "section": section,
                "section_label": raw_section,
                "paper_name": paper_name,
                "elective": bool(source.get("elective", False)),
                "revision": revision,
                "repo_commit": source["commit"],
                "license": source["license"],
                "content_hash": None,
                "source_content_hash": source_content_hash,
                "repo": source.get("repo"),
                "upstream": source.get("upstream"),
                "upstream_license": upstream_license,
                "file": source.get("file"),
                "file_sha256": file_sha256,
                "url": source.get("url"),
                "scope_note": source.get("scope_note"),
                "duplicate_of": duplicate_of,
                "appearances": [],
            },
            "scoring": {
                "max_score": max_score,
                "rule_known": rule_known,
                "strategy": SCORING_STRATEGY[qtype],
                "partial_rule": None,
            },
            "difficulty_status": difficulty_status,
            "needs_review": bool(warnings),
            "warnings": warnings,
        },
        "answer": answer,
        "explanation": explanation,
        "knowledge_point_ids": [],
    }


def load_dataset(
    path: Path, dataset_revision: str | None = None
) -> tuple[list[GaokaoQuestionRecord], str, list[dict[str, Any]]]:
    items, manifest_revision = _load_input(path)
    if not items:
        raise DatasetError([_issue(-1, None, "input", "empty_dataset", "dataset is empty")])

    revision_default = dataset_revision or manifest_revision or DEFAULT_SOURCE_REVISION

    issues: list[dict[str, Any]] = []
    records: list[GaokaoQuestionRecord] = []
    seen: dict[str, int] = {}
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            issues.append(_issue(index, None, "record", "not_an_object", "record must be a JSON object"))
            continue
        source_key = item.get("source_key")
        try:
            raw = _adapt_intermediate(item, revision_default) if _is_intermediate(item) else item
        except AdapterError as error:
            issues.append(_issue(index, source_key, "adapter", "adapter_error", str(error)))
            continue
        except (KeyError, TypeError, ValueError) as error:
            issues.append(
                _issue(index, source_key, "adapter", "adapter_error", f"{type(error).__name__}: {error}")
            )
            continue
        try:
            record = GaokaoQuestionRecord.model_validate(raw)
        except ValidationError as error:
            for detail in error.errors(include_url=False):
                loc = ".".join(str(part) for part in detail["loc"])
                issues.append(_issue(index, source_key, loc, detail["type"], detail["msg"]))
            continue
        if record.source_key in seen:
            issues.append(
                _issue(
                    index,
                    record.source_key,
                    "source_key",
                    "duplicate_source_key",
                    f"duplicate source_key also at index {seen[record.source_key]}",
                )
            )
            continue
        seen[record.source_key] = index
        records.append(record)

    if not records:
        raise DatasetError(issues or [_issue(-1, None, "input", "no_valid_records", "no valid records")])

    revisions = {record.dataset_revision for record in records}
    if len(revisions) != 1:
        raise DatasetError(
            [
                _issue(
                    -1,
                    None,
                    "revision",
                    "mixed_revisions",
                    f"records use multiple revisions: {sorted(revisions)}",
                )
            ]
        )
    dataset_revision = revisions.pop()
    if manifest_revision is not None and manifest_revision != dataset_revision:
        raise DatasetError(
            [
                _issue(
                    -1,
                    None,
                    "revision",
                    "manifest_revision_mismatch",
                    f"manifest={manifest_revision} records={dataset_revision}",
                )
            ]
        )
    return records, dataset_revision, issues


def _desired(record: GaokaoQuestionRecord) -> dict[str, Any]:
    return {
        "source_key": record.source_key,
        "subject": record.subject,
        "kind": record.kind,
        "source_type": record.source_type,
        "stem": record.stem.model_dump(mode="json"),
        "answer": record.answer.model_dump(mode="json") if record.answer is not None else None,
        "explanation": (
            record.explanation.model_dump(mode="json") if record.explanation is not None else None
        ),
        "difficulty": record.difficulty if record.difficulty is not None else 1,
        "knowledge_point_ids": list(record.knowledge_point_ids),
        "verification_status": record.verification_status,
        "created_by": None,
    }


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _row_matches(row: ContentItem, desired: dict[str, Any]) -> bool:
    return all(_canonical(getattr(row, key)) == _canonical(value) for key, value in desired.items())


def _stored_record(row: ContentItem) -> GaokaoQuestionRecord | None:
    """Re-validate a stored target row to detect content/provenance drift."""

    stem = row.stem if isinstance(row.stem, dict) else {}
    difficulty = None if stem.get("difficulty_status") == "unmapped" else row.difficulty
    payload = {
        "source_key": row.source_key,
        "subject": row.subject,
        "kind": row.kind,
        "source_type": row.source_type,
        "created_by": row.created_by,
        "difficulty": difficulty,
        "verification_status": row.verification_status,
        "verification_approved": row.verification_status == "verified",
        "stem": row.stem,
        "answer": row.answer,
        "explanation": row.explanation,
        "knowledge_point_ids": row.knowledge_point_ids or [],
    }
    try:
        return GaokaoQuestionRecord.model_validate(payload)
    except ValidationError:
        return None


def _drift_reason(row: ContentItem, record: GaokaoQuestionRecord) -> str | None:
    if row.created_by is not None:
        return "target_is_private"
    if row.subject != "math" or row.kind != "exercise":
        return "target_identity_mismatch"
    if row.source_type != "bank":
        return "target_source_type_mismatch"

    stored = _stored_record(row)
    if stored is None:
        return "target_integrity_mismatch"

    existing = stored.stem.source
    incoming = record.stem.source
    if existing.revision == incoming.revision:
        if existing.repo_commit != incoming.repo_commit:
            return "target_drift"
        if existing.content_hash != incoming.content_hash:
            return "target_drift"
    elif existing.revision > incoming.revision:
        return "revision_regression"

    if row.verification_status == "verified" and record.verification_status != "verified":
        return "verified_downgrade"
    return None


def _plan(
    records: list[GaokaoQuestionRecord], existing: dict[str, ContentItem]
) -> list[dict[str, Any]]:
    actions: list[dict[str, Any]] = []
    for record in records:
        row = existing.get(record.source_key)
        if row is None:
            actions.append({"source_key": record.source_key, "action": "create", "record": record})
            continue
        reason = _drift_reason(row, record)
        if reason is not None:
            actions.append(
                {
                    "source_key": record.source_key,
                    "action": "conflict",
                    "reason": reason,
                    "record": record,
                    "row": row,
                }
            )
            continue
        desired = _desired(record)
        action = "skip" if _row_matches(row, desired) else "update"
        actions.append(
            {"source_key": record.source_key, "action": action, "record": record, "row": row}
        )
    return actions


def _summary(records: list[GaokaoQuestionRecord]) -> dict[str, Any]:
    formats = Counter(record.stem.question_format for record in records)
    statuses = Counter(record.verification_status for record in records)
    return {
        "total": len(records),
        "formats": {name: formats.get(name, 0) for name in FORMAT_ORDER},
        "verification_status": dict(sorted(statuses.items())),
        "needs_review": sum(1 for record in records if record.stem.needs_review),
        "with_warnings": sum(1 for record in records if record.stem.warnings),
        "scoring_unknown": sum(
            1 for record in records if not record.stem.scoring.rule_known
        ),
        "difficulty_unmapped": sum(
            1 for record in records if record.stem.difficulty_status == "unmapped"
        ),
        "duplicate_refs": sum(
            1 for record in records if record.stem.source.duplicate_of is not None
        ),
        "unknown_answer": sum(
            1
            for record in records
            if record.answer is None
            or (hasattr(record.answer, "value") and record.answer.value is None)
            or (hasattr(record.answer, "values") and record.answer.values is None)
            or (hasattr(record.answer, "blanks") and record.answer.blanks is None)
        ),
    }


def _counts(actions: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"create": 0, "update": 0, "skip": 0, "conflict": 0}
    for action in actions:
        counts[action["action"]] += 1
    return counts


def _print_plan(records: list[GaokaoQuestionRecord], actions: list[dict[str, Any]], revision: str) -> None:
    summary = _summary(records)
    counts = _counts(actions)
    print(f"dataset_revision: {revision}")
    print(f"target_total: {summary['total']}")
    print("target_formats: " + " ".join(f"{name}={summary['formats'][name]}" for name in FORMAT_ORDER))
    print(f"needs_review: {summary['needs_review']}")
    print(f"with_warnings: {summary['with_warnings']}")
    print(f"scoring_unknown: {summary['scoring_unknown']}")
    print(f"difficulty_unmapped: {summary['difficulty_unmapped']}")
    print(f"duplicate_refs: {summary['duplicate_refs']}")
    print(f"unknown_answer: {summary['unknown_answer']}")
    print(f"planned_create: {counts['create']}")
    print(f"planned_update: {counts['update']}")
    print(f"planned_skip: {counts['skip']}")
    print(f"planned_conflict: {counts['conflict']}")
    for action in actions:
        if action["action"] == "conflict":
            print(
                json.dumps(
                    {
                        "source_key": action["source_key"],
                        "conflict": action["reason"],
                    },
                    ensure_ascii=False,
                )
            )


async def _load_existing(db: AsyncSession, records: list[GaokaoQuestionRecord]) -> dict[str, ContentItem]:
    keys = [record.source_key for record in records]
    rows = (
        await db.execute(
            select(ContentItem).where(
                ContentItem.subject == "math",
                ContentItem.source_key.in_(keys),
            )
        )
    ).scalars().all()
    return {row.source_key: row for row in rows if row.source_key}


async def _apply_plan(
    db: AsyncSession, actions: list[dict[str, Any]]
) -> dict[str, int]:
    stats = {"total": len(actions), "created": 0, "updated": 0, "skipped": 0}
    for action in actions:
        record: GaokaoQuestionRecord = action["record"]
        desired = _desired(record)
        if action["action"] == "create":
            db.add(ContentItem(**desired))
            stats["created"] += 1
        elif action["action"] == "update":
            row: ContentItem = action["row"]
            for key, value in desired.items():
                setattr(row, key, value)
            stats["updated"] += 1
        else:
            stats["skipped"] += 1
    await db.commit()
    return stats


async def _dry_run(
    records: list[GaokaoQuestionRecord], revision: str
) -> tuple[int, dict[str, Any]]:
    report: dict[str, Any] = {
        "mode": "dry_run",
        "dataset_revision": revision,
        "summary": _summary(records),
    }
    async with engine.connect() as conn:
        transaction = await conn.begin()
        try:
            async with AsyncSession(bind=conn, expire_on_commit=False) as db:
                existing = await _load_existing(db, records)
                actions = _plan(records, existing)
                _print_plan(records, actions, revision)
                report["plan"] = [
                    {
                        "source_key": action["source_key"],
                        "action": action["action"],
                        **({"reason": action["reason"]} if "reason" in action else {}),
                    }
                    for action in actions
                ]
                if any(action["action"] == "conflict" for action in actions):
                    report["stats"] = None
                    return 2, report
                stats = await _apply_plan(db, actions)
                report["stats"] = stats
        except (OperationalError, ProgrammingError) as error:
            await transaction.rollback()
            print(
                "受控错误：数据库表不存在或不可用；dry-run 不创建任何表。"
                "请先完成迁移/建表，再重试。",
                file=sys.stderr,
            )
            print(f"database_error: {type(error).__name__}", file=sys.stderr)
            report["error"] = "database_unavailable"
            return 2, report
        except IntegrityError as error:
            await transaction.rollback()
            print(f"受控错误：数据库约束冲突，dry-run 已回滚：{type(error).__name__}", file=sys.stderr)
            report["error"] = "integrity_conflict"
            return 2, report
        finally:
            if transaction.is_active:
                await transaction.rollback()

    print(f"dry_run_stats: {json.dumps(stats, ensure_ascii=False)}")
    print("dry_run: 已回滚，未写入数据库")
    return 0, report


async def _apply(
    records: list[GaokaoQuestionRecord], revision: str
) -> tuple[int, dict[str, Any]]:
    report: dict[str, Any] = {
        "mode": "apply",
        "dataset_revision": revision,
        "summary": _summary(records),
    }
    async with SessionLocal() as db:
        try:
            existing = await _load_existing(db, records)
            actions = _plan(records, existing)
            _print_plan(records, actions, revision)
            report["plan"] = [
                {
                    "source_key": action["source_key"],
                    "action": action["action"],
                    **({"reason": action["reason"]} if "reason" in action else {}),
                }
                for action in actions
            ]
            if any(action["action"] == "conflict" for action in actions):
                await db.rollback()
                report["stats"] = None
                return 2, report
            stats = await _apply_plan(db, actions)
        except (OperationalError, ProgrammingError) as error:
            await db.rollback()
            print(
                "受控错误：数据库表不存在或不可用；脚本不创建任何表。"
                "请先完成迁移/建表，再重试。",
                file=sys.stderr,
            )
            print(f"database_error: {type(error).__name__}", file=sys.stderr)
            report["error"] = "database_unavailable"
            return 2, report
        except IntegrityError as error:
            await db.rollback()
            print(f"受控错误：数据库约束冲突，已回滚：{type(error).__name__}", file=sys.stderr)
            report["error"] = "integrity_conflict"
            return 2, report
        except StaleDataError as error:
            await db.rollback()
            print(f"受控错误：目标行版本冲突，已回滚：{type(error).__name__}", file=sys.stderr)
            report["error"] = "version_conflict"
            return 2, report

    print(f"applied_stats: {json.dumps(stats, ensure_ascii=False)}")
    print("applied: 已提交；version 由既有乐观锁自动递增")
    report["stats"] = stats
    return 0, report


def _confirmed(confirm_revision: str, revision: str) -> bool:
    if confirm_revision:
        return confirm_revision == revision
    if not sys.stdin.isatty():
        print(
            "拒绝：非交互 --apply 必须提供 "
            f"--confirm-revision {revision}",
            file=sys.stderr,
        )
        return False
    reply = input(f"输入 {revision} 确认写入：").strip()
    return reply == revision


def _write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _print_issues(issues: list[dict[str, Any]]) -> None:
    for issue in issues:
        print(json.dumps(issue, ensure_ascii=False), file=sys.stderr)


async def run(args: argparse.Namespace) -> int:
    if bool(args.dry_run) == bool(args.apply):
        print("必须且只能指定 --dry-run 或 --apply", file=sys.stderr)
        return 2

    input_path = Path(args.input).resolve()
    revision_override = getattr(args, "revision", "") or None
    allow_blocked = bool(getattr(args, "allow_blocked", False))
    try:
        records, revision, blocked = load_dataset(input_path, revision_override)
    except DatasetError as error:
        _print_issues(error.issues)
        if args.report:
            _write_report(
                Path(args.report),
                {"mode": "apply" if args.apply else "dry_run", "input": str(input_path), "validation_errors": error.issues},
            )
        return 2

    if blocked:
        print(f"blocked_records: {len(blocked)}", file=sys.stderr)
        _print_issues(blocked)

    if args.apply and not _confirmed(args.confirm_revision, revision):
        return 2
    if args.apply and blocked and not allow_blocked:
        print(
            "拒绝：存在未通过数据契约的记录；先 dry-run 复核，"
            "或显式 --allow-blocked 仅导入有效记录。",
            file=sys.stderr,
        )
        if args.report:
            _write_report(
                Path(args.report),
                {
                    "mode": "apply",
                    "input": str(input_path),
                    "dataset_revision": revision,
                    "blocked": blocked,
                    "applied": False,
                },
            )
        return 2

    if args.dry_run:
        code, report = await _dry_run(records, revision)
    else:
        code, report = await _apply(records, revision)
    report["input"] = str(input_path)
    report["blocked"] = blocked
    if args.report:
        _write_report(Path(args.report), report)
    return code


def main() -> None:
    parser = argparse.ArgumentParser(description="import the controlled gaokao math bank")
    parser.add_argument("--input", type=Path, required=True, help="cleaned .jsonl or .json dataset")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="validate in a rolled-back transaction")
    mode.add_argument("--apply", action="store_true", help="write the validated records")
    parser.add_argument(
        "--confirm-revision",
        default="",
        help="required for non-interactive --apply; must equal the dataset revision",
    )
    parser.add_argument(
        "--revision",
        default="",
        help=f"dataset revision for intermediate inputs (default {DEFAULT_SOURCE_REVISION})",
    )
    parser.add_argument(
        "--allow-blocked",
        action="store_true",
        help="with --apply, write valid records while reporting blocked records",
    )
    parser.add_argument("--report", type=Path, default=None, help="optional JSON report path")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
