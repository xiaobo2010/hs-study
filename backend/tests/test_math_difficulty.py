from __future__ import annotations

import argparse
import asyncio
import copy
import importlib.util
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.db.engine import SessionLocal
from app.models import ContentItem
from app.schemas.math_bank import GaokaoQuestionRecord

ROOT = Path(__file__).resolve().parents[2]
AUDIT_FILE = ROOT / "data" / "seeds" / "math" / "gaokao" / "questions_20261123.jsonl"
RELEASE_FILE = ROOT / "data" / "seeds" / "math" / "gaokao" / "release" / "questions_20261123_release.jsonl"
SCRIPT_PATH = ROOT / "scripts" / "import_math_gaokao.py"
REVISION = "fixture-2026-11-27"
COMMIT = "0" * 40


def _load_script():
    spec = importlib.util.spec_from_file_location("import_math_gaokao_difficulty", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


script = _load_script()


def _raw(*, difficulty: int | None = 2, status: str = "provided", source: str | None = None) -> dict:
    stem = {
        "question_format": "single_choice",
        "title": "合成样例 单选 1",
        "text": "已知 \\(a=1\\)，则 \\(a+1=\\)（\\quad）",
        "options": [
            {"key": "A", "text": "\\(1\\)"},
            {"key": "B", "text": "\\(2\\)"},
            {"key": "C", "text": "\\(3\\)"},
            {"key": "D", "text": "\\(4\\)"},
        ],
        "figures": [],
        "source": {
            "year": 2030,
            "paper": "fixture",
            "number": 1,
            "section": "single",
            "revision": REVISION,
            "repo_commit": COMMIT,
            "license": "CC BY-SA 4.0",
        },
        "scoring": {"max_score": 5, "strategy": "all_or_nothing"},
        "difficulty_status": status,
        "needs_review": False,
        "warnings": [],
    }
    if source is not None:
        stem["difficulty_source"] = source
    return {
        "source_key": "gaokao-math:2030:fixture:q01",
        "difficulty": difficulty,
        "verification_status": "pending",
        "stem": stem,
        "answer": {"kind": "single", "value": "B"},
        "explanation": {"solution_latex": "由 \\(a=1\\) 得 \\(a+1=2\\)。"},
    }


def test_estimated_difficulty_requires_nonblank_source():
    with pytest.raises(ValidationError, match="estimated_difficulty_requires_source"):
        GaokaoQuestionRecord.model_validate(_raw(status="estimated"))

    with pytest.raises(ValidationError, match="estimated_difficulty_requires_source"):
        GaokaoQuestionRecord.model_validate(_raw(status="estimated", source="   "))

    record = GaokaoQuestionRecord.model_validate(_raw(status="estimated", source="依据题干步骤推断"))
    assert record.difficulty == 2
    assert record.stem.difficulty_status == "estimated"
    assert record.stem.difficulty_source == "依据题干步骤推断"


def test_difficulty_out_of_range_or_status_mismatch_is_rejected():
    for bad in (0, 4):
        with pytest.raises(ValidationError):
            GaokaoQuestionRecord.model_validate(_raw(difficulty=bad))

    with pytest.raises(ValidationError, match="unknown_difficulty_requires_unmapped_status"):
        GaokaoQuestionRecord.model_validate(_raw(difficulty=None, status="provided"))

    with pytest.raises(ValidationError, match="unknown_difficulty_requires_unmapped_status"):
        GaokaoQuestionRecord.model_validate(
            _raw(difficulty=None, status="estimated", source="依据题干步骤推断")
        )

    with pytest.raises(ValidationError, match="provided_difficulty_requires_mapped_status"):
        GaokaoQuestionRecord.model_validate(_raw(difficulty=2, status="unmapped"))


def test_estimated_source_survives_serialization_and_import_plan():
    record = GaokaoQuestionRecord.model_validate(
        _raw(status="estimated", source="依据题干步骤推断")
    )
    dumped = record.stem.model_dump(mode="json")
    assert dumped["difficulty_status"] == "estimated"
    assert dumped["difficulty_source"] == "依据题干步骤推断"

    desired = script._desired(record)
    assert desired["stem"]["difficulty_status"] == "estimated"
    assert desired["stem"]["difficulty_source"] == "依据题干步骤推断"


def test_estimated_is_not_official_and_never_changes_verification():
    record = GaokaoQuestionRecord.model_validate(_raw(status="estimated", source="依据题干步骤推断"))
    assert record.verification_status == "pending"
    assert record.verification_approved is False

    verified = _raw(status="estimated", source="依据题干步骤推断")
    verified["verification_status"] = "verified"
    verified["verification_approved"] = True
    with pytest.raises(ValidationError, match="verified_requires_known_difficulty"):
        GaokaoQuestionRecord.model_validate(verified)

    guarded = _raw(difficulty=2, status="provided")
    guarded["stem"]["needs_review"] = True
    guarded["stem"]["warnings"] = ["difficulty_unverified"]
    with pytest.raises(ValidationError, match="difficulty_unverified_requires_unknown_difficulty"):
        GaokaoQuestionRecord.model_validate(guarded)


@pytest.mark.skipif(not AUDIT_FILE.exists(), reason="cleaned 869-question dataset not available")
def test_legacy_869_payloads_and_hashes_remain_stable():
    rows = [json.loads(line) for line in AUDIT_FILE.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) == 869

    records = [GaokaoQuestionRecord.model_validate(copy.deepcopy(row)) for row in rows]
    assert {record.stem.difficulty_status for record in records} == {"unmapped"}
    assert {record.difficulty for record in records} == {None}

    for row, record in zip(rows, records):
        dumped = record.stem.model_dump(mode="json")
        assert "difficulty_source" not in dumped
        assert dumped == row["stem"]

    by_key = {row["source_key"]: row for row in rows}
    assert (
        by_key["gaokao-math:2022:beijing:q01"]["stem"]["source"]["content_hash"]
        == "sha256:b7905a1f4e5980577ab7282dcceaa36d1377e626152b425c74c00f6362ef4dea"
    )
    assert records[0].stem.source.content_hash == "sha256:b7905a1f4e5980577ab7282dcceaa36d1377e626152b425c74c00f6362ef4dea"

    if RELEASE_FILE.exists():
        release = [
            json.loads(line)
            for line in RELEASE_FILE.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(release) == 869
        release_records = [GaokaoQuestionRecord.model_validate(copy.deepcopy(row)) for row in release]
        assert {record.stem.difficulty_status for record in release_records} == {"unmapped"}
        assert release_records[0].stem.source.content_hash == records[0].stem.source.content_hash
        for row, record in zip(release, release_records):
            assert record.stem.model_dump(mode="json") == row["stem"]


@pytest.mark.skipif(not RELEASE_FILE.exists(), reason="869 release dataset not available")
def test_legacy_database_without_difficulty_source_replays_as_skips(tmp_path):
    rows = [
        json.loads(line)
        for line in RELEASE_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(rows) == 869

    async def seed_legacy():
        async with SessionLocal() as db:
            for row in rows:
                db.add(
                    ContentItem(
                        subject="math",
                        kind="exercise",
                        source_type="bank",
                        created_by=None,
                        source_key=row["source_key"],
                        difficulty=row["difficulty"] if row["difficulty"] is not None else 1,
                        verification_status=row["verification_status"],
                        stem=copy.deepcopy(row["stem"]),
                        answer=copy.deepcopy(row["answer"]),
                        explanation=copy.deepcopy(row["explanation"]),
                        knowledge_point_ids=list(row.get("knowledge_point_ids") or []),
                    )
                )
            await db.commit()

    asyncio.run(seed_legacy())

    report = tmp_path / "replay.json"
    code = asyncio.run(
        script.run(
            argparse.Namespace(
                input=RELEASE_FILE,
                dry_run=False,
                apply=True,
                confirm_revision="20261123",
                report=report,
                revision="20261123",
                allow_blocked=False,
            )
        )
    )
    assert code == 0
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["blocked"] == []
    assert payload["stats"] == {"total": 869, "created": 0, "updated": 0, "skipped": 869}
    assert {entry["action"] for entry in payload["plan"]} == {"skip"}
