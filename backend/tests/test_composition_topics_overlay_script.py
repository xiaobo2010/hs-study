from __future__ import annotations

import argparse
import asyncio
import importlib.util
from pathlib import Path

from sqlalchemy import inspect, select

from app.db.base import Base
from app.db.engine import SessionLocal, engine
from app.models import ContentItem
from app.seeds import DEFAULT_DATA_DIR, parse_composition_topics

DATA_FILE = DEFAULT_DATA_DIR / "chinese" / "composition-topics.md"
SCRIPT_PATH = (
    Path(__file__).resolve().parents[2] / "scripts" / "import_composition_topics_overlay.py"
)
OTHER_TITLE = "非目标题目"


def _load_script():
    spec = importlib.util.spec_from_file_location(
        "import_composition_topics_overlay", SCRIPT_PATH
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


overlay_script = _load_script()
CONFIRM = overlay_script.CONFIRM_REVISION

COLUMNS = (
    "id",
    "subject",
    "kind",
    "stem",
    "answer",
    "explanation",
    "knowledge_point_ids",
    "difficulty",
    "source_type",
    "verification_status",
    "created_by",
    "source_key",
    "version",
    "created_at",
    "updated_at",
)
TARGET_STABLE_COLUMNS = tuple(
    column for column in COLUMNS if column not in {"stem", "version", "updated_at"}
)


def _run(coro):
    return asyncio.run(coro)


def _args(*, dry_run: bool = False, apply: bool = False, data_file: Path = DATA_FILE, confirm: str = ""):
    return argparse.Namespace(
        data_file=data_file,
        dry_run=dry_run,
        apply=apply,
        confirm_revision=confirm,
    )


def _topics():
    return parse_composition_topics(DATA_FILE)


def _baseline_stem(title: str) -> dict:
    return {
        "title": title,
        "material": f"旧材料：{title}",
        "requirements": ["旧要求：写一篇文章"],
        "angle_hints": ["旧提示"],
        "legacy": {"keep": True},
    }


async def _seed_baseline(*, skip: str | None = None) -> None:
    async with SessionLocal() as db:
        for topic in _topics():
            if topic["title"] == skip:
                continue
            db.add(
                ContentItem(
                    subject="chinese",
                    kind="writing_prompt",
                    stem=_baseline_stem(topic["title"]),
                    answer={"text": "keep-answer"},
                    explanation={"text": "keep-explanation"},
                    knowledge_point_ids=[1, 2],
                    difficulty=3,
                    source_type="bank",
                    verification_status="verified",
                    source_key=None,
                    created_by=None,
                )
            )
        db.add(
            ContentItem(
                subject="chinese",
                kind="writing_prompt",
                stem={
                    "title": OTHER_TITLE,
                    "material": "其他材料",
                    "requirements": ["其他要求"],
                    "angle_hints": ["其他提示"],
                    "legacy": ["untouched"],
                },
                answer={"text": "other-answer"},
                explanation={"text": "other-explanation"},
                knowledge_point_ids=[9],
                difficulty=5,
                source_type="bank",
                verification_status="pending",
                source_key=None,
                created_by=None,
            )
        )
        await db.commit()


def _snap(row: ContentItem) -> dict:
    return {column: getattr(row, column) for column in COLUMNS}


async def _snapshot() -> dict[int, dict]:
    async with SessionLocal() as db:
        rows = (
            (await db.execute(select(ContentItem).order_by(ContentItem.id))).scalars().all()
        )
    return {row.id: _snap(row) for row in rows}


def _by_title(snapshot: dict[int, dict]) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for record in snapshot.values():
        stem = record["stem"] if isinstance(record["stem"], dict) else {}
        title = stem.get("title")
        if isinstance(title, str):
            result[title] = record
    return result


async def _row_version(title: str) -> int:
    async with SessionLocal() as db:
        rows = (await db.execute(select(ContentItem))).scalars().all()
    for row in rows:
        stem = row.stem if isinstance(row.stem, dict) else {}
        if stem.get("title") == title:
            return row.version
    raise AssertionError(f"missing row for {title}")


def test_apply_updates_12_and_preserves_other_fields(capsys):
    _run(_seed_baseline())
    before = _run(_snapshot())
    before_by_title = _by_title(before)
    topics = _topics()

    code = _run(overlay_script.run(_args(apply=True, confirm=CONFIRM)))
    assert code == 0

    after = _run(_snapshot())
    after_by_title = _by_title(after)
    for topic in topics:
        title = topic["title"]
        old, new = before_by_title[title], after_by_title[title]
        assert new["id"] == old["id"]
        for column in TARGET_STABLE_COLUMNS:
            assert new[column] == old[column], (title, column)
        assert new["version"] == old["version"] + 1
        assert set(new["stem"]) == set(old["stem"])
        assert new["stem"]["legacy"] == {"keep": True}
        for field in ("title", "material", "requirements", "angle_hints"):
            assert new["stem"][field] == topic[field], (title, field)

    assert after_by_title[OTHER_TITLE] == before_by_title[OTHER_TITLE]

    output = capsys.readouterr().out
    assert "target_total: 12" in output
    assert "planned_update: 12" in output
    assert "planned_skip: 0" in output
    assert "planned_create: 0" in output
    assert "overlay_sha256: " in output
    assert output.count('"sha256"') == 12
    assert "旧材料" not in output
    assert 'applied_stats: {"total": 12, "created": 0, "updated": 12, "skipped": 0}' in output


def test_second_apply_is_noop(capsys):
    _run(_seed_baseline())
    assert _run(overlay_script.run(_args(apply=True, confirm=CONFIRM))) == 0
    first_versions = {title: _run(_row_version(title)) for title in overlay_script.TARGET_TITLES}
    before = _run(_snapshot())

    assert _run(overlay_script.run(_args(apply=True, confirm=CONFIRM))) == 0
    after = _run(_snapshot())
    after_by_title = _by_title(after)

    assert after == before
    assert {
        title: after_by_title[title]["version"] for title in overlay_script.TARGET_TITLES
    } == first_versions
    output = capsys.readouterr().out
    assert 'applied_stats: {"total": 12, "created": 0, "updated": 0, "skipped": 12}' in output
    assert "planned_update: 0" in output


def test_dry_run_reports_plan_and_rolls_back(capsys):
    _run(_seed_baseline())
    before = _run(_snapshot())

    code = _run(overlay_script.run(_args(dry_run=True)))
    assert code == 0
    assert _run(_snapshot()) == before

    output = capsys.readouterr().out
    assert "planned_update: 12" in output
    assert "dry_run_stats: " in output
    assert "dry_run: 已回滚，未写入数据库" in output


def test_dry_run_without_tables_does_not_create(capsys):
    async def drop_tables():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)

    _run(drop_tables())
    code = _run(overlay_script.run(_args(dry_run=True)))
    assert code == 2
    assert "dry-run 不创建任何表" in capsys.readouterr().err

    async def has_content_items():
        async with engine.connect() as conn:
            return await conn.run_sync(lambda sync_conn: inspect(sync_conn).has_table("content_items"))

    assert _run(has_content_items()) is False


def test_missing_target_rejects_all_updates(capsys):
    missing_title = overlay_script.TARGET_TITLES[0]
    _run(_seed_baseline(skip=missing_title))
    before = _run(_snapshot())

    code = _run(overlay_script.run(_args(apply=True, confirm=CONFIRM)))
    assert code == 2
    assert _run(_snapshot()) == before
    assert "拒绝" in capsys.readouterr().err


def test_duplicate_target_rejects_all_updates(capsys):
    _run(_seed_baseline())

    async def add_duplicate():
        async with SessionLocal() as db:
            db.add(
                ContentItem(
                    subject="chinese",
                    kind="writing_prompt",
                    stem=_baseline_stem("边界"),
                    source_type="bank",
                    created_by=None,
                    source_key=None,
                )
            )
            await db.commit()

    _run(add_duplicate())
    before = _run(_snapshot())

    code = _run(overlay_script.run(_args(apply=True, confirm=CONFIRM)))
    assert code == 2
    assert _run(_snapshot()) == before
    assert "拒绝" in capsys.readouterr().err


def test_private_target_rejects_all_updates(capsys):
    _run(_seed_baseline())

    async def make_private():
        async with SessionLocal() as db:
            rows = (await db.execute(select(ContentItem))).scalars().all()
            for row in rows:
                if isinstance(row.stem, dict) and row.stem.get("title") == "边界":
                    row.source_type = "user"
                    break
            await db.commit()

    _run(make_private())
    before = _run(_snapshot())

    code = _run(overlay_script.run(_args(apply=True, confirm=CONFIRM)))
    assert code == 2
    assert _run(_snapshot()) == before
    assert "拒绝" in capsys.readouterr().err


def test_apply_requires_confirmation_revision(capsys):
    _run(_seed_baseline())
    before = _run(_snapshot())

    for confirm in ("", "composition-argumentative-2026-11-24"):
        assert _run(overlay_script.run(_args(apply=True, confirm=confirm))) == 2
        assert _run(_snapshot()) == before

    output = capsys.readouterr()
    assert CONFIRM in output.err
    assert "拒绝" in output.err


def test_invalid_topic_file_is_rejected(tmp_path, capsys):
    _run(_seed_baseline())
    before = _run(_snapshot())
    original = DATA_FILE.read_text(encoding="utf-8")
    variants = {
        "no-argumentative": original.replace("议论文", "文章"),
        "narrative": original.replace("议论文", "记叙文"),
        "prose": original.replace("议论文", "散文"),
        "unrestricted-style": original.replace("议论文", "文体不限"),
        "wrong-title": original.replace("## 边界", "## 边界冲突"),
    }

    for name, text in variants.items():
        target = tmp_path / f"{name}.md"
        target.write_text(text, encoding="utf-8")
        code = _run(overlay_script.run(_args(dry_run=True, data_file=target)))
        assert code == 2, name
        assert _run(_snapshot()) == before

    assert "受控错误" in capsys.readouterr().err
