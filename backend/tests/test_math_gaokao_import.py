from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import importlib.util
import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.db.engine import SessionLocal
from app.models import ContentItem, User
from app.schemas.math_bank import GaokaoQuestionRecord, contract_json_schema

ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = ROOT / "scripts" / "import_math_gaokao.py"
SCHEMA_PATH = ROOT / "data" / "seeds" / "math" / "gaokao" / "schema.json"
DATA_FILE = ROOT / "data" / "seeds" / "math" / "gaokao" / "questions_20261123.jsonl"
MANIFEST_PATH = ROOT / "data" / "seeds" / "math" / "gaokao" / "manifest.json"
RELEASE_FILE = ROOT / "data" / "seeds" / "math" / "gaokao" / "release" / "questions_20261123_release.jsonl"
GOLDEN_EVIDENCE = ROOT / "data" / "seeds" / "math" / "gaokao" / "golden-figures.json"
REVISION = "fixture-2026-11-26"
COMMIT = "0" * 40
LICENSE = "CC BY-SA 4.0"


def _load_script():
    spec = importlib.util.spec_from_file_location("import_math_gaokao", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


script = _load_script()


def _run(coro):
    return asyncio.run(coro)


def _args(input_path: Path, *, dry_run: bool = False, apply: bool = False, confirm: str = "", report=None, revision: str = "", allow_blocked: bool = False):
    return argparse.Namespace(
        input=input_path,
        dry_run=dry_run,
        apply=apply,
        confirm_revision=confirm,
        report=report,
        revision=revision,
        allow_blocked=allow_blocked,
    )


def _source(number: int, section: str) -> dict:
    return {
        "year": 2030,
        "paper": "fixture",
        "number": number,
        "section": section,
        "revision": REVISION,
        "repo_commit": COMMIT,
        "license": LICENSE,
    }


def _stem(*, number: int, section: str, fmt: str, title: str, text: str, **changes) -> dict:
    payload = {
        "question_format": fmt,
        "title": title,
        "text": text,
        "options": [],
        "blank_count": 0,
        "figures": [],
        "source": _source(number, section),
        "scoring": {"max_score": 5, "strategy": "all_or_nothing"},
        "needs_review": False,
        "warnings": [],
    }
    payload.update(changes)
    return payload


def _finalize(raw: dict) -> dict:
    return GaokaoQuestionRecord.model_validate(raw).model_dump(mode="json")


def _single_raw(number: int = 1, key: str = "q01") -> dict:
    return {
        "source_key": f"gaokao-math:2030:fixture:{key}",
        "difficulty": 2,
        "stem": _stem(
            number=number,
            section="single",
            fmt="single_choice",
            title=f"合成样例 单选 {number}",
            text="已知 \\(a=1\\)，则 \\(a+1=\\)（\\quad）",
            options=[
                {"key": "A", "text": "\\(1\\)"},
                {"key": "B", "text": "\\(2\\)"},
                {"key": "C", "text": "\\(3\\)"},
                {"key": "D", "text": "\\(4\\)"},
            ],
            figures=[
                {
                    "path": "/math/figures/fixture/q01.svg",
                    "alt": "合成示意图",
                    "status": "pending",
                }
            ],
        ),
        "answer": {"kind": "single", "value": "B"},
        "explanation": {"text": "\\(a+1=2\\)", "solution_latex": "由 \\(a=1\\) 得 \\(a+1=2\\)。"},
        "verification_status": "pending",
    }


def _fixture_records() -> list[dict]:
    single = _finalize(_single_raw())

    multiple = _finalize(
        {
            "source_key": "gaokao-math:2030:fixture:q02",
            "difficulty": 2,
            "stem": _stem(
                number=2,
                section="multiple",
                fmt="multiple_choice",
                title="合成样例 多选 2",
                text="下列结论正确的是（\\quad）",
                options=[
                    {"key": "A", "text": "\\(1=0\\)"},
                    {"key": "B", "text": "\\(2>1\\)"},
                    {"key": "C", "text": "\\(3>2\\)"},
                    {"key": "D", "text": "\\(4<3\\)"},
                ],
                scoring={
                    "max_score": 5,
                    "strategy": "partial_credit",
                    "partial_rule": {"full": 5, "partial": 2, "zero": 0},
                },
            ),
            "answer": {"kind": "multiple", "values": ["C", "B"]},
            "explanation": {"solution_latex": "B、C 正确。"},
            "verification_status": "pending",
        }
    )

    fill = _finalize(
        {
            "source_key": "gaokao-math:2030:fixture:q03",
            "difficulty": 2,
            "stem": _stem(
                number=3,
                section="fill",
                fmt="fill_blank",
                title="合成样例 填空 3",
                text="已知 \\(a=1\\)，则 \\(a+1=\\)\\fillinblank{}，\\(a+2=\\)\\fillinblank{}。",
                blank_count=2,
                scoring={"max_score": 5, "strategy": "per_blank"},
            ),
            "answer": {"kind": "fill", "blanks": [["2"], ["3", "3.0"]]},
            "explanation": {"solution_latex": "逐空代入得 2 与 3。"},
            "verification_status": "pending",
        }
    )

    solution = _finalize(
        {
            "source_key": "gaokao-math:2030:fixture:q04",
            "difficulty": 2,
            "stem": _stem(
                number=4,
                section="solution",
                fmt="solution",
                title="合成样例 解答 4",
                text="已知 \\(a=1\\)。（1）求 \\(a+1\\)；（2）求 \\(a+2\\)。",
                scoring={"max_score": 12, "strategy": "rubric"},
            ),
            "answer": {
                "kind": "solution",
                "final": None,
                "subanswers": [{"label": "1", "text": "\\(a+1=2\\)"}, {"label": "2", "text": "\\(a+2=3\\)"}],
            },
            "explanation": {"solution_latex": "（1）2；（2）3。"},
            "verification_status": "pending",
        }
    )
    return [single, multiple, fill, solution]


def _write_jsonl(path: Path, records: list[dict]) -> Path:
    path.write_text(
        "\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n",
        encoding="utf-8",
    )
    return path


def _bank_rows() -> list[ContentItem]:
    async def read():
        async with SessionLocal() as db:
            return (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key.like("gaokao-math:%"))
                )
            ).scalars().all()

    return _run(read())


def _seed_private() -> int:
    async def run():
        async with SessionLocal() as db:
            user = User(authentik_uid="uid-private", username="private", role="student")
            db.add(user)
            await db.flush()
            row = ContentItem(
                subject="math",
                kind="exercise",
                source_type="bank",
                source_key="user:math:private:1",
                verification_status="verified",
                created_by=user.id,
                stem={"question_format": "daily_short_answer", "title": "私有题", "text": "1+1"},
                answer={"text": "2"},
                explanation={"text": "2"},
            )
            db.add(row)
            await db.commit()
            return row.id

    return _run(run())


def _get_row(source_key: str) -> ContentItem:
    async def read():
        async with SessionLocal() as db:
            return (
                await db.execute(select(ContentItem).where(ContentItem.source_key == source_key))
            ).scalar_one()

    return _run(read())


def test_schema_json_is_generated_from_contract():
    assert json.loads(SCHEMA_PATH.read_text(encoding="utf-8")) == contract_json_schema()


def test_dry_run_validates_four_formats_and_rolls_back(tmp_path, capsys):
    path = _write_jsonl(tmp_path / "fixture.jsonl", _fixture_records())
    code = _run(script.run(_args(path, dry_run=True)))
    assert code == 0

    output = capsys.readouterr().out
    assert "target_total: 4" in output
    assert "target_formats: single_choice=1 multiple_choice=1 fill_blank=1 solution=1" in output
    assert "planned_create: 4" in output
    assert "dry_run: 已回滚，未写入数据库" in output
    assert _bank_rows() == []


def test_apply_creates_four_public_pending_rows_and_preserves_private(tmp_path, capsys):
    private_id = _seed_private()
    path = _write_jsonl(tmp_path / "fixture.jsonl", _fixture_records())

    code = _run(script.run(_args(path, apply=True, confirm=REVISION)))
    assert code == 0
    assert "applied: 已提交" in capsys.readouterr().out

    rows = {row.source_key: row for row in _bank_rows()}
    assert set(rows) == {
        "gaokao-math:2030:fixture:q01",
        "gaokao-math:2030:fixture:q02",
        "gaokao-math:2030:fixture:q03",
        "gaokao-math:2030:fixture:q04",
    }
    for row in rows.values():
        assert (row.subject, row.kind, row.source_type) == ("math", "exercise", "bank")
        assert row.created_by is None
        assert row.verification_status == "pending"
        assert row.stem["source"]["revision"] == REVISION
        assert row.stem["source"]["content_hash"].startswith("sha256:")

    single = rows["gaokao-math:2030:fixture:q01"]
    assert single.stem["question_format"] == "single_choice"
    assert [option["key"] for option in single.stem["options"]] == ["A", "B", "C", "D"]
    assert single.answer["kind"] == "single"
    assert single.answer["value"] == "B"
    assert single.stem["figures"][0]["path"] == "/math/figures/fixture/q01.svg"

    multiple = rows["gaokao-math:2030:fixture:q02"]
    assert multiple.answer["kind"] == "multiple"
    assert multiple.answer["values"] == ["B", "C"]
    assert multiple.stem["scoring"]["strategy"] == "partial_credit"

    fill = rows["gaokao-math:2030:fixture:q03"]
    assert fill.stem["blank_count"] == 2
    assert fill.answer["kind"] == "fill"
    assert fill.answer["blanks"] == [["2"], ["3", "3.0"]]

    solution = rows["gaokao-math:2030:fixture:q04"]
    assert solution.answer["kind"] == "solution"
    assert solution.answer["final"] is None
    assert solution.explanation["solution_latex"] == "（1）2；（2）3。"
    assert solution.stem["scoring"]["strategy"] == "rubric"

    async def read_private():
        async with SessionLocal() as db:
            return await db.get(ContentItem, private_id)

    private = _run(read_private())
    assert private.source_key == "user:math:private:1"
    assert private.created_by is not None
    assert private.stem["title"] == "私有题"


def test_apply_is_idempotent_and_preserves_ids(tmp_path, capsys):
    path = _write_jsonl(tmp_path / "fixture.jsonl", _fixture_records())
    assert _run(script.run(_args(path, apply=True, confirm=REVISION))) == 0
    before = {row.source_key: (row.id, row.version) for row in _bank_rows()}
    capsys.readouterr()

    assert _run(script.run(_args(path, apply=True, confirm=REVISION))) == 0
    output = capsys.readouterr().out
    assert '"created": 0' in output
    assert '"updated": 0' in output
    assert '"skipped": 4' in output
    after = {row.source_key: (row.id, row.version) for row in _bank_rows()}
    assert after == before


def test_apply_requires_explicit_revision_confirmation(tmp_path, capsys):
    path = _write_jsonl(tmp_path / "fixture.jsonl", _fixture_records())
    assert _run(script.run(_args(path, apply=True, confirm=""))) == 2
    assert _bank_rows() == []
    assert "--confirm-revision" in capsys.readouterr().err


def test_target_drift_is_rejected_without_partial_writes(tmp_path, capsys):
    path = _write_jsonl(tmp_path / "fixture.jsonl", _fixture_records())
    assert _run(script.run(_args(path, apply=True, confirm=REVISION))) == 0
    capsys.readouterr()

    async def tamper():
        async with SessionLocal() as db:
            row = (
                await db.execute(
                    select(ContentItem).where(ContentItem.source_key == "gaokao-math:2030:fixture:q01")
                )
            ).scalar_one()
            stem = dict(row.stem)
            stem["text"] = stem["text"] + "（被篡改）"
            row.stem = stem
            await db.commit()
            return row.id, row.version

    target_id, tampered_version = _run(tamper())

    assert _run(script.run(_args(path, apply=True, confirm=REVISION))) == 2
    output = capsys.readouterr().out
    assert "planned_conflict: 1" in output
    assert "target_integrity_mismatch" in output

    rows = _bank_rows()
    assert len(rows) == 4
    target = next(row for row in rows if row.id == target_id)
    assert target.stem["text"].endswith("（被篡改）")
    assert target.version == tampered_version


def test_existing_private_row_with_target_key_is_rejected(tmp_path, capsys):
    async def seed():
        async with SessionLocal() as db:
            user = User(authentik_uid="uid-private", username="private", role="student")
            db.add(user)
            await db.flush()
            row = ContentItem(
                subject="math",
                kind="exercise",
                source_type="bank",
                source_key="gaokao-math:2030:fixture:q01",
                verification_status="pending",
                created_by=user.id,
                stem={"question_format": "single_choice", "title": "用户占位", "text": "x"},
                answer={"kind": "single", "value": "A"},
                explanation={"text": "用户解析"},
            )
            db.add(row)
            await db.commit()

    _run(seed())
    path = _write_jsonl(tmp_path / "fixture.jsonl", _fixture_records())

    assert _run(script.run(_args(path, apply=True, confirm=REVISION))) == 2
    output = capsys.readouterr().out
    assert "target_is_private" in output
    rows = _bank_rows()
    assert len(rows) == 1
    assert rows[0].stem["title"] == "用户占位"


def test_unknown_answer_requires_review_and_blocks_verified():
    raw = _single_raw()
    raw["answer"] = None
    raw["stem"]["needs_review"] = False
    with pytest.raises(ValidationError, match="unknown_answer_requires_review"):
        GaokaoQuestionRecord.model_validate(raw)

    raw["stem"]["needs_review"] = True
    record = GaokaoQuestionRecord.model_validate(raw)
    assert record.answer is None
    assert record.stem.needs_review is True

    raw["verification_status"] = "verified"
    raw["verification_approved"] = True
    with pytest.raises(ValidationError, match="verified_requires_review_complete"):
        GaokaoQuestionRecord.model_validate(raw)


def test_provided_content_hash_must_match_payload():
    raw = _single_raw()
    raw["stem"]["source"]["content_hash"] = "sha256:" + "0" * 64
    with pytest.raises(ValidationError, match="content_hash_mismatch"):
        GaokaoQuestionRecord.model_validate(raw)


def test_json_object_input_is_supported(tmp_path, capsys):
    document = {"revision": REVISION, "questions": [_finalize(_single_raw())]}
    path = tmp_path / "fixture.json"
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")

    assert _run(script.run(_args(path, dry_run=True))) == 0
    output = capsys.readouterr().out
    assert "target_total: 1" in output
    assert "planned_create: 1" in output
    assert _bank_rows() == []


REAL_QUESTIONS = Path("/tmp/opencode/hs-math-audit/questions.jsonl")


def _intermediate_record(number: int, key: str, qtype: str, **changes) -> dict:
    section = {
        "single_choice": "单选题",
        "multiple_choice": "多选题",
        "fill_blank": "填空题",
        "solution": "解答题",
    }[qtype]
    choices = None
    blank_count = 0
    if qtype in ("single_choice", "multiple_choice"):
        choices = [
            {
                "key": letter,
                "text_latex": f"\\({letter}\\)",
                "figure_ref": None,
                "raw_text_latex": f"\\({letter}\\)",
            }
            for letter in "ABCD"
        ]
    if qtype == "single_choice":
        answer = {
            "kind": "single_choice",
            "value": "B",
            "raw_latex": "B",
            "status": "provided",
            "final_answer_mention": "B",
        }
    elif qtype == "multiple_choice":
        answer = {
            "kind": "multiple_choice",
            "value": ["C", "B"],
            "raw_latex": "BC",
            "status": "provided",
            "final_answer_mention": "BC",
        }
    elif qtype == "fill_blank":
        blank_count = 2
        answer = {
            "kind": "fill_blank",
            "value": ["2", "3"],
            "raw_latex": "2,3",
            "status": "provided",
            "final_answer_mention": None,
        }
    else:
        answer = {
            "kind": "solution",
            "value": None,
            "raw_latex": None,
            "status": "missing",
            "final_answer_mention": None,
        }

    record = {
        "schema_version": "math-gaokao-v1",
        "id": f"gaokao-math:2030:fixture:{key}",
        "source_key": f"gaokao-math:2030:fixture:{key}",
        "subject": "math",
        "kind": "exercise",
        "question_type": qtype,
        "stem_latex": f"合成 {qtype} 第{number}题",
        "raw_stem_latex": f"原始合成 {qtype} 第{number}题",
        "blank_count": blank_count,
        "subquestion_count": 1 if qtype == "solution" else 0,
        "choices": choices,
        "answer": answer,
        "solution": {
            "latex": f"合成参考解析 {number}",
            "raw_latex": f"原始合成参考解析 {number}",
            "status": "provided",
            "final_answer_mention": None,
        },
        "figures": [],
        "points": None,
        "points_status": "unmapped",
        "difficulty": None,
        "source": {
            "year": 2030,
            "paper": "fixture",
            "paper_name": "2030 合成卷",
            "section": section,
            "number": number,
            "elective": False,
            "repo": "https://github.com/example/repo",
            "commit": COMMIT,
            "upstream": "https://github.com/example/upstream",
            "file": "content/2030/fixture.tex",
            "file_sha256": "a" * 64,
            "url": "https://example.test/fixture.tex",
            "license": "CC BY-SA 4.0",
            "upstream_license": "CC BY 4.0",
            "scope_note": "synthetic",
        },
        "review": {"status": "ok", "issues": [], "notes": []},
        "content_hash": "sha256:" + "b" * 64,
        "duplicate_of": None,
    }
    record.update(changes)
    return record


def test_intermediate_adapter_maps_four_types_without_fabricating(tmp_path):
    records = [
        _intermediate_record(1, "q01", "single_choice"),
        _intermediate_record(2, "q02", "multiple_choice"),
        _intermediate_record(3, "q03", "fill_blank"),
        _intermediate_record(4, "q04", "solution"),
    ]
    path = _write_jsonl(tmp_path / "intermediate.jsonl", records)

    adapted, revision, blocked = script.load_dataset(path, "20261123")
    assert revision == "20261123"
    assert blocked == []
    by_key = {record.source_key: record for record in adapted}
    assert len(by_key) == 4

    for record in by_key.values():
        assert record.verification_status == "pending"
        assert record.verification_approved is False
        assert record.difficulty is None
        assert record.stem.difficulty_status == "unmapped"
        assert record.stem.scoring.max_score is None
        assert record.stem.scoring.rule_known is False
        assert record.stem.needs_review is False
        assert record.stem.warnings == []
        assert record.stem.source.source_content_hash == "sha256:" + "b" * 64
        assert record.stem.source.file == "content/2030/fixture.tex"
        assert record.stem.source.file_sha256 == "a" * 64
        assert record.stem.source.url == "https://example.test/fixture.tex"
        assert record.stem.source.repo == "https://github.com/example/repo"
        assert record.stem.source.upstream == "https://github.com/example/upstream"
        assert record.stem.source.upstream_license == "CC BY 4.0"
        assert record.stem.source.paper_name == "2030 合成卷"
        assert record.stem.raw_text.startswith("原始合成")

    single = by_key["gaokao-math:2030:fixture:q01"]
    assert single.stem.question_format == "single_choice"
    assert single.stem.source.section == "single_choice"
    assert single.stem.source.section_label == "单选题"
    assert single.answer.kind == "single"
    assert single.answer.value == "B"
    assert single.stem.options[0].raw_text == "\\(A\\)"

    multiple = by_key["gaokao-math:2030:fixture:q02"]
    assert multiple.answer.kind == "multiple"
    assert multiple.answer.values == ["B", "C"]

    fill = by_key["gaokao-math:2030:fixture:q03"]
    assert fill.stem.blank_count == 2
    assert fill.answer.kind == "fill"
    assert fill.answer.blanks == [["2"], ["3"]]

    solution = by_key["gaokao-math:2030:fixture:q04"]
    assert solution.answer.kind == "solution"
    assert solution.answer.final is None
    assert solution.explanation.raw_solution_latex == "原始合成参考解析 4"
    assert solution.stem.subquestion_count == 1


def test_intermediate_image_option_uses_figure_not_placeholder(tmp_path):
    record = _intermediate_record(1, "q01", "single_choice")
    record["figures"] = [
        {
            "role": "stem",
            "kind": "tikz",
            "ref": "img/2030/fixture/q1.tex",
            "sha256": "c" * 64,
            "exists": True,
        }
    ]
    record["choices"][0]["text_latex"] = ""
    record["choices"][0]["figure_ref"] = "img/2030/fixture/q1_choiceA.tex"
    path = _write_jsonl(tmp_path / "image-option.jsonl", [record])

    adapted, _, blocked = script.load_dataset(path, "20261123")
    assert blocked == []
    row = adapted[0]
    assert row.stem.options[0].text is None
    assert row.stem.options[0].figure is not None
    assert row.stem.options[0].figure.source_ref == "img/2030/fixture/q1_choiceA.tex"
    assert row.stem.options[0].figure.path.startswith(
        "/math/figures/pending/gaokao-math/2030/fixture/q01/"
    )
    assert row.stem.figures[0].source_ref == "img/2030/fixture/q1.tex"
    assert row.stem.figures[0].kind == "tikz"
    assert row.stem.figures[0].status == "pending"
    assert row.stem.needs_review is True
    assert "figure_pending" in row.stem.warnings
    assert "image_choice_pending" in row.stem.warnings


def test_intermediate_duplicate_is_preserved_not_merged(tmp_path):
    canonical = _intermediate_record(18, "q18", "solution")
    duplicate = _intermediate_record(17, "q17", "solution")
    duplicate["duplicate_of"] = canonical["source_key"]
    duplicate["review"]["issues"] = ["duplicate_exact"]
    path = _write_jsonl(tmp_path / "duplicates.jsonl", [canonical, duplicate])

    adapted, _, blocked = script.load_dataset(path, "20261123")
    assert blocked == []
    assert len(adapted) == 2
    by_key = {record.source_key: record for record in adapted}
    copied = by_key["gaokao-math:2030:fixture:q17"]
    assert copied.stem.source.duplicate_of == "gaokao-math:2030:fixture:q18"
    assert copied.stem.needs_review is True
    assert "duplicate_exact" in copied.stem.warnings


def test_duplicate_option_text_is_pending_only_never_verified(tmp_path):
    record = _intermediate_record(5, "q05", "single_choice")
    record["choices"][3]["text_latex"] = record["choices"][0]["text_latex"]
    record["choices"][3]["raw_text_latex"] = record["choices"][0]["raw_text_latex"]
    record["review"]["issues"] = ["duplicate_choice_text"]
    path = _write_jsonl(tmp_path / "duplicate-option.jsonl", [record])

    adapted, _, blocked = script.load_dataset(path, "20261123")
    assert blocked == []
    assert len(adapted) == 1
    assert adapted[0].stem.needs_review is True
    assert "duplicate_option_text" in adapted[0].stem.warnings

    raw = adapted[0].model_dump(mode="json")
    raw["verification_status"] = "verified"
    raw["verification_approved"] = True
    with pytest.raises(ValidationError):
        GaokaoQuestionRecord.model_validate(raw)


def test_verified_requires_known_score_and_difficulty():
    raw = _single_raw()
    raw["verification_status"] = "verified"
    raw["verification_approved"] = True
    GaokaoQuestionRecord.model_validate(raw)

    unknown_score = copy.deepcopy(raw)
    unknown_score["stem"]["scoring"] = {
        "max_score": None,
        "rule_known": False,
        "strategy": "all_or_nothing",
    }
    with pytest.raises(ValidationError, match="verified_requires_known_score"):
        GaokaoQuestionRecord.model_validate(unknown_score)

    unknown_difficulty = copy.deepcopy(raw)
    unknown_difficulty["difficulty"] = None
    unknown_difficulty["stem"]["difficulty_status"] = "unmapped"
    with pytest.raises(ValidationError, match="verified_requires_known_difficulty"):
        GaokaoQuestionRecord.model_validate(unknown_difficulty)


@pytest.mark.skipif(not REAL_QUESTIONS.exists(), reason="cleaned 869-question dataset not available")
def test_real_869_dry_run_and_isolated_apply_idempotent(tmp_path, capsys):
    records, revision, blocked = script.load_dataset(DATA_FILE, "20261123")
    assert len(records) == 869
    assert revision == "20261123"
    assert blocked == []

    dry_report = tmp_path / "dry-run-report.json"
    assert _run(
        script.run(
            _args(
                DATA_FILE,
                dry_run=True,
                revision="20261123",
                report=dry_report,
            )
        )
    ) == 0
    dry_payload = json.loads(dry_report.read_text(encoding="utf-8"))
    assert dry_payload["summary"]["total"] == 869
    assert dry_payload["summary"]["scoring_unknown"] == 869
    assert dry_payload["summary"]["difficulty_unmapped"] == 869
    assert dry_payload["summary"]["needs_review"] == 190
    assert dry_payload["summary"]["with_warnings"] == 190
    assert dry_payload["summary"]["duplicate_refs"] == 1
    assert dry_payload["stats"]["created"] == 869
    assert _bank_rows() == []
    capsys.readouterr()

    apply_report = tmp_path / "apply-report.json"
    assert _run(
        script.run(
            _args(
                DATA_FILE,
                apply=True,
                confirm="20261123",
                revision="20261123",
                report=apply_report,
            )
        )
    ) == 0
    apply_payload = json.loads(apply_report.read_text(encoding="utf-8"))
    assert apply_payload["stats"]["created"] == 869
    before = {row.source_key: (row.id, row.version) for row in _bank_rows()}
    assert len(before) == 869
    capsys.readouterr()

    second_report = tmp_path / "apply-report-2.json"
    assert _run(
        script.run(
            _args(
                DATA_FILE,
                apply=True,
                confirm="20261123",
                revision="20261123",
                report=second_report,
            )
        )
    ) == 0
    second_payload = json.loads(second_report.read_text(encoding="utf-8"))
    assert second_payload["stats"]["created"] == 0
    assert second_payload["stats"]["updated"] == 0
    assert second_payload["stats"]["skipped"] == 869
    after = {row.source_key: (row.id, row.version) for row in _bank_rows()}
    assert after == before

    rows = {row.source_key: row for row in _bank_rows()}
    assert rows["gaokao-math:2025:beijing:q15"].answer is None
    assert rows["gaokao-math:2025:beijing:q15"].stem["answer_mention"] == "BC"
    assert rows["gaokao-math:2025:beijing:q14"].stem["question_format"] == "single_choice"
    assert rows["gaokao-math:2023:national-b-sci:q05"].stem["needs_review"] is True
    assert "duplicate_option_text" in rows["gaokao-math:2023:national-b-sci:q05"].stem["warnings"]
    duplicate = rows["gaokao-math:2022:national-a-sci:q17"]
    assert duplicate.stem["source"]["duplicate_of"] == "gaokao-math:2022:national-a-li:q18"
    assert duplicate.stem["needs_review"] is True

    assert rows["gaokao-math:2024:new-1:q07"].stem["needs_review"] is False
    assert rows["gaokao-math:2024:new-1:q11"].stem["needs_review"] is False
    assert rows["gaokao-math:2024:new-1:q17"].stem["needs_review"] is False
    assert rows["gaokao-math:2024:new-1:q12"].stem["needs_review"] is True
    assert "figure_pending" not in rows["gaokao-math:2024:new-1:q12"].stem["warnings"]
    assert "missing_fillinblank_marker" in rows["gaokao-math:2024:new-1:q12"].stem["warnings"]

    ready_paths = set()
    for row in rows.values():
        figures = list(row.stem.get("figures", []))
        if isinstance(row.explanation, dict):
            figures.extend(row.explanation.get("figures", []))
        for option in row.stem.get("options", []):
            if isinstance(option, dict) and option.get("figure"):
                figures.append(option["figure"])
        for figure in figures:
            if figure.get("status") == "ready":
                ready_paths.add(figure["path"])
    assert ready_paths == {
        "/math/figures/2024/new-1/q07_solution.png",
        "/math/figures/2024/new-1/q11_stem.png",
        "/math/figures/2024/new-1/q12_stem.png",
        "/math/figures/2024/new-1/q17_stem.png",
        "/math/figures/2024/new-1/q17_solution.png",
    }


def test_legacy_placeholder_draft_is_rejected():
    raw = _single_raw()
    raw["difficulty"] = 2
    raw["stem"]["needs_review"] = True
    raw["stem"]["warnings"] = ["difficulty_unverified", "scoring_unverified"]
    raw["stem"]["scoring"] = {
        "max_score": 1.0,
        "strategy": "all_or_nothing",
        "partial_rule": None,
    }
    with pytest.raises(ValidationError, match="scoring_unverified_requires_rule_known_false"):
        GaokaoQuestionRecord.model_validate(raw)


def _multiple_scoring_raw(*, partial_rule, max_score=5.0, rule_known=True):
    raw = _single_raw()
    raw["stem"]["question_format"] = "multiple_choice"
    raw["stem"]["scoring"] = {
        "max_score": max_score,
        "rule_known": rule_known,
        "strategy": "partial_credit",
        "partial_rule": partial_rule,
    }
    raw["answer"] = {"kind": "multiple", "values": ["B", "C"]}
    return raw


def test_partial_credit_accepts_complete_key_groups():
    for rule in (
        {"full": 5.0, "partial": 2.0, "zero": 0.0},
        {"all_correct": 5.0, "partial_no_wrong": 2.0, "any_wrong": 0.0},
    ):
        GaokaoQuestionRecord.model_validate(_multiple_scoring_raw(partial_rule=rule))


def test_partial_credit_rejects_missing_or_mixed_keys():
    for rule in (
        {"full": 5.0, "zero": 0.0},
        {"full": 5.0, "partial": 2.0, "any_wrong": 0.0},
        {"all_correct": 5.0, "partial_no_wrong": 2.0},
    ):
        with pytest.raises(ValidationError, match="partial_rule_keys_must_be_complete_and_not_mixed"):
            GaokaoQuestionRecord.model_validate(_multiple_scoring_raw(partial_rule=rule))


def test_partial_credit_rejects_wrong_full_partial_zero_values():
    with pytest.raises(ValidationError, match="partial_full_score_must_equal_max"):
        GaokaoQuestionRecord.model_validate(
            _multiple_scoring_raw(partial_rule={"full": 4.0, "partial": 2.0, "zero": 0.0})
        )
    with pytest.raises(ValidationError, match="partial_zero_score_must_be_zero"):
        GaokaoQuestionRecord.model_validate(
            _multiple_scoring_raw(partial_rule={"full": 5.0, "partial": 2.0, "zero": 1.0})
        )
    with pytest.raises(ValidationError, match="partial_score_exceeds_max"):
        GaokaoQuestionRecord.model_validate(
            _multiple_scoring_raw(partial_rule={"full": 5.0, "partial": 6.0, "zero": 0.0})
        )
    with pytest.raises(ValidationError, match="negative_partial_score"):
        GaokaoQuestionRecord.model_validate(
            _multiple_scoring_raw(partial_rule={"full": 5.0, "partial": -1.0, "zero": 0.0})
        )


def test_partial_credit_rejects_non_finite_numbers():
    for rule in (
        {"full": 5.0, "partial": float("nan"), "zero": 0.0},
        {"full": 5.0, "partial": float("inf"), "zero": 0.0},
        {"full": 5.0, "partial": 2.0, "zero": float("nan")},
    ):
        with pytest.raises(ValidationError, match="partial_score_must_be_finite"):
            GaokaoQuestionRecord.model_validate(_multiple_scoring_raw(partial_rule=rule))
    for max_score in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValidationError, match="max_score_must_be_finite"):
            GaokaoQuestionRecord.model_validate(
                _multiple_scoring_raw(
                    partial_rule={"full": 5.0, "partial": 2.0, "zero": 0.0},
                    max_score=max_score,
                )
            )


def test_known_partial_credit_requires_complete_rule_and_unknown_rule_stays_null():
    with pytest.raises(ValidationError, match="known_partial_credit_requires_complete_partial_rule"):
        GaokaoQuestionRecord.model_validate(_multiple_scoring_raw(partial_rule=None))

    unknown = _multiple_scoring_raw(partial_rule=None, max_score=None, rule_known=False)
    record = GaokaoQuestionRecord.model_validate(unknown)
    assert record.stem.scoring.max_score is None
    assert record.stem.scoring.rule_known is False


@pytest.mark.skipif(not REAL_QUESTIONS.exists(), reason="cleaned 869-question dataset not available")
def test_intermediate_869_adapter_still_loads():
    records, revision, blocked = script.load_dataset(REAL_QUESTIONS, "20261123")
    assert len(records) == 869
    assert revision == "20261123"
    assert blocked == []


def test_golden_figures_ready_and_manifest_consistent():
    evidence = json.loads(GOLDEN_EVIDENCE.read_text(encoding="utf-8"))
    assert evidence["observer_conclusion"] == "pass"
    assert evidence["approved_by"] == "main_agent"
    assert "/tmp" not in json.dumps(evidence, ensure_ascii=False)
    assert len(evidence["items"]) == 5

    for item in evidence["items"]:
        repo_path = ROOT / item["repo_path"]
        if repo_path.is_file():
            assert hashlib.sha256(repo_path.read_bytes()).hexdigest() == item["png_sha256"]
        else:
            assert not repo_path.exists()
        assert item["url_path"] == f"/math/figures/2024/new-1/{item['key']}.png"
        assert item["status"] == "ready"
        assert item["visual_check"] == {"owner": "pass", "observer": "pass"}

    rows = [json.loads(line) for line in DATA_FILE.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_key = {row["source_key"]: row for row in rows}
    assert len(by_key) == 869

    for item in evidence["items"]:
        row = by_key[item["question_source_key"]]
        figures = list(row["stem"].get("figures", []))
        if isinstance(row.get("explanation"), dict):
            figures.extend(row["explanation"].get("figures", []))
        matches = [figure for figure in figures if figure.get("source_ref") == item["source_ref"]]
        assert len(matches) == 1
        figure = matches[0]
        assert figure["status"] == "ready"
        assert figure["path"] == item["url_path"]
        assert figure["sha256"] == item["png_sha256"]

    all_figures = []
    for row in rows:
        all_figures.extend(row["stem"].get("figures", []))
        if isinstance(row.get("explanation"), dict):
            all_figures.extend(row["explanation"].get("figures", []))
        for option in row["stem"].get("options", []):
            if isinstance(option, dict) and option.get("figure"):
                all_figures.append(option["figure"])
    assert sum(1 for figure in all_figures if figure.get("status") == "ready") == 5

    assert by_key["gaokao-math:2024:new-1:q07"]["stem"]["needs_review"] is False
    assert by_key["gaokao-math:2024:new-1:q11"]["stem"]["needs_review"] is False
    assert by_key["gaokao-math:2024:new-1:q17"]["stem"]["needs_review"] is False
    assert by_key["gaokao-math:2024:new-1:q12"]["stem"]["needs_review"] is True
    assert "figure_pending" not in by_key["gaokao-math:2024:new-1:q12"]["stem"]["warnings"]
    assert "missing_fillinblank_marker" in by_key["gaokao-math:2024:new-1:q12"]["stem"]["warnings"]

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert manifest["needs_review"] == 190
    assert manifest["figures"]["ready"] == 5
    assert manifest["files"]["questions_20261123.jsonl"]["sha256"] == hashlib.sha256(
        DATA_FILE.read_bytes()
    ).hexdigest()

    records, revision, blocked = script.load_dataset(DATA_FILE, "20261123")
    assert len(records) == 869
    assert revision == "20261123"
    assert blocked == []

    if RELEASE_FILE.exists():
        release_rows = [
            json.loads(line)
            for line in RELEASE_FILE.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        release_by_key = {row["source_key"]: row for row in release_rows}
        assert len(release_by_key) == 869
        for item in evidence["items"]:
            row = release_by_key[item["question_source_key"]]
            figures = list(row["stem"].get("figures", []))
            if isinstance(row.get("explanation"), dict):
                figures.extend(row["explanation"].get("figures", []))
            matches = [figure for figure in figures if figure.get("source_ref") == item["source_ref"]]
            assert len(matches) == 1
            assert matches[0]["status"] == "pending"
        release_figures = []
        for row in release_rows:
            release_figures.extend(row["stem"].get("figures", []))
            if isinstance(row.get("explanation"), dict):
                release_figures.extend(row["explanation"].get("figures", []))
        assert sum(1 for figure in release_figures if figure.get("status") == "ready") == 0
