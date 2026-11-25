#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import SessionLocal, engine
from app.models import ContentItem
from app.seeds import parse_composition_topics

CONFIRM_REVISION = "composition-argumentative-2026-11-25"
TARGET_TITLES = (
    "跨界与专注",
    "快与慢",
    "仰望星空与脚踏实地",
    "工具与人的主体性",
    "失败的学分",
    "边界",
    "看见看不见的人",
    "传统的新生",
    "说「度」",
    "灯塔与航船",
    "窗外的风景",
    "一株植物的启示",
)
TARGET_TOTAL = len(TARGET_TITLES)
MANAGED_STEM_FIELDS = ("title", "material", "requirements", "angle_hints")
FORBIDDEN_TERMS = ("记叙", "散文", "文体不限")


def _validate_topics(topics: list[dict]) -> list[dict]:
    if len(topics) != TARGET_TOTAL:
        raise ValueError(
            f"目标题目数量不匹配：expected={TARGET_TOTAL} actual={len(topics)}"
        )
    titles = [topic.get("title") for topic in topics]
    if len(set(titles)) != len(titles):
        raise ValueError("目标题目名单存在重复")
    missing = [title for title in TARGET_TITLES if title not in titles]
    extra = [title for title in titles if title not in TARGET_TITLES]
    if missing or extra:
        raise ValueError(
            "目标题目名单不匹配："
            f"missing={missing} extra={extra}"
        )
    by_title = {topic["title"]: topic for topic in topics}
    ordered = [by_title[title] for title in TARGET_TITLES]
    for topic in ordered:
        title = topic["title"]
        material = topic.get("material")
        requirements = topic.get("requirements")
        hints = topic.get("angle_hints")
        if not isinstance(material, str) or not material.strip():
            raise ValueError(f"题目《{title}》缺少 material")
        if (
            not isinstance(requirements, list)
            or not requirements
            or not all(isinstance(item, str) and item.strip() for item in requirements)
        ):
            raise ValueError(f"题目《{title}》的要求为空或格式不对")
        if (
            not isinstance(hints, list)
            or not hints
            or not all(isinstance(item, str) and item.strip() for item in hints)
        ):
            raise ValueError(f"题目《{title}》的立意提示为空或格式不对")
        if not any("议论文" in item for item in requirements):
            raise ValueError(f"题目《{title}》缺少议论文要求")
        body = "\n".join([title, material, *requirements, *hints])
        for term in FORBIDDEN_TERMS:
            if term in body:
                raise ValueError(f"题目《{title}》出现了非议论文表述：{term}")
    return ordered


def _load_topics(data_file: Path) -> list[dict]:
    if not data_file.is_file():
        raise ValueError(f"数据文件不存在：{data_file}")
    return _validate_topics(parse_composition_topics(data_file))


def _payload(topic: dict) -> dict:
    return {
        "title": topic["title"],
        "material": topic["material"],
        "requirements": list(topic["requirements"]),
        "angle_hints": list(topic["angle_hints"]),
    }


def _payload_hash(topic: dict) -> str:
    encoded = json.dumps(
        _payload(topic), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _overlay_hash(topics: list[dict]) -> str:
    digest = hashlib.sha256()
    for topic in topics:
        digest.update(topic["title"].encode("utf-8"))
        digest.update(b"\0")
        digest.update(_payload_hash(topic).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _merged_stem(old: object, topic: dict) -> dict:
    merged = dict(old) if isinstance(old, dict) else {}
    merged.update(_payload(topic))
    return merged


def _changed_fields(old: object, merged: dict) -> list[str]:
    current = old if isinstance(old, dict) else {}
    return [field for field in MANAGED_STEM_FIELDS if current.get(field) != merged.get(field)]


async def _match_targets(
    db: AsyncSession, topics: list[dict], *, for_update: bool = False
) -> dict[str, ContentItem]:
    statement = (
        select(ContentItem)
        .where(
            ContentItem.subject == "chinese",
            ContentItem.kind == "writing_prompt",
            ContentItem.created_by.is_(None),
            ContentItem.source_key.is_(None),
        )
        .order_by(ContentItem.id)
    )
    if for_update:
        statement = statement.with_for_update()
    rows = (await db.execute(statement)).scalars().all()

    grouped: dict[str, list[ContentItem]] = {}
    for row in rows:
        stem = row.stem if isinstance(row.stem, dict) else {}
        title = stem.get("title")
        if isinstance(title, str):
            grouped.setdefault(title, []).append(row)

    matched: dict[str, ContentItem] = {}
    missing: list[str] = []
    ambiguous: list[str] = []
    blocked: list[str] = []
    for topic in topics:
        title = topic["title"]
        candidates = grouped.get(title, [])
        if not candidates:
            missing.append(title)
            continue
        if len(candidates) > 1:
            ambiguous.append(f"{title}({len(candidates)})")
            continue
        candidate = candidates[0]
        if candidate.source_type != "bank":
            blocked.append(f"{title}(source_type={candidate.source_type})")
            continue
        matched[title] = candidate

    if missing or ambiguous or blocked:
        raise ValueError(
            "拒绝：目标生产记录缺失、歧义或非公有，未做任何更新："
            + json.dumps(
                {"missing": missing, "ambiguous": ambiguous, "blocked": blocked},
                ensure_ascii=False,
            )
        )
    return matched


def _plan(
    topics: list[dict], matched: dict[str, ContentItem]
) -> tuple[dict[str, int], dict[str, dict]]:
    plan = {"create": 0, "update": 0, "skip": 0}
    details: dict[str, dict] = {}
    for topic in topics:
        row = matched[topic["title"]]
        merged = _merged_stem(row.stem, topic)
        changed = _changed_fields(row.stem, merged)
        if merged == row.stem:
            plan["skip"] += 1
        else:
            plan["update"] += 1
        details[topic["title"]] = {"merged": merged, "changed": changed}
    return plan, details


def _print_plan(
    data_file: Path,
    topics: list[dict],
    details: dict[str, dict],
    plan: dict[str, int],
) -> None:
    print(f"data_file: {data_file}")
    print(f"confirm_revision: {CONFIRM_REVISION}")
    print(f"target_total: {TARGET_TOTAL}")
    print(f"overlay_sha256: {_overlay_hash(topics)}")
    for topic in topics:
        print(
            json.dumps(
                {
                    "title": topic["title"],
                    "sha256": _payload_hash(topic),
                    "changed": details[topic["title"]]["changed"],
                },
                ensure_ascii=False,
            )
        )
    print(f"planned_create: {plan['create']}")
    print(f"planned_update: {plan['update']}")
    print(f"planned_skip: {plan['skip']}")


def _apply_rows(topics: list[dict], details: dict[str, dict]) -> dict[str, int]:
    stats = {"total": TARGET_TOTAL, "created": 0, "updated": 0, "skipped": 0}
    for topic in topics:
        detail = details[topic["title"]]
        if not detail["changed"]:
            stats["skipped"] += 1
            continue
        row = detail["row"]
        row.stem = detail["merged"]
        stats["updated"] += 1
    return stats


async def _prepare(
    db: AsyncSession, data_file: Path, topics: list[dict], *, for_update: bool
) -> tuple[dict[str, dict], dict[str, int]]:
    matched = await _match_targets(db, topics, for_update=for_update)
    plan, details = _plan(topics, matched)
    for title, row in matched.items():
        details[title]["row"] = row
    _print_plan(data_file, topics, details, plan)
    return details, plan


async def _dry_run(data_file: Path, topics: list[dict]) -> int:
    async with engine.connect() as conn:
        transaction = await conn.begin()
        try:
            async with AsyncSession(bind=conn, expire_on_commit=False) as db:
                details, _ = await _prepare(db, data_file, topics, for_update=True)
                stats = _apply_rows(topics, details)
                await db.flush()
        except ValueError as error:
            await transaction.rollback()
            print(f"受控错误：{error}", file=sys.stderr)
            return 2
        except (OperationalError, ProgrammingError) as error:
            await transaction.rollback()
            print(
                "受控错误：数据库表不存在或不可用；dry-run 不创建任何表。"
                "请先完成迁移/建表，再重试。",
                file=sys.stderr,
            )
            print(f"database_error: {type(error).__name__}", file=sys.stderr)
            return 2
        finally:
            if transaction.is_active:
                await transaction.rollback()
    print(f"dry_run_stats: {json.dumps(stats, ensure_ascii=False)}")
    print("dry_run: 已回滚，未写入数据库")
    return 0


async def _apply(data_file: Path, topics: list[dict]) -> int:
    async with SessionLocal() as db:
        try:
            details, _ = await _prepare(db, data_file, topics, for_update=True)
            stats = _apply_rows(topics, details)
            await db.commit()
        except ValueError as error:
            await db.rollback()
            print(f"受控错误：{error}", file=sys.stderr)
            return 2
        except (OperationalError, ProgrammingError) as error:
            await db.rollback()
            print(
                "受控错误：数据库表不存在或不可用；脚本不创建任何表。"
                "请先完成迁移/建表，再重试。",
                file=sys.stderr,
            )
            print(f"database_error: {type(error).__name__}", file=sys.stderr)
            return 2
    print(f"applied_stats: {json.dumps(stats, ensure_ascii=False)}")
    print("applied: 已提交；version 由既有乐观锁自动递增")
    return 0


async def run(args: argparse.Namespace) -> int:
    if bool(args.dry_run) == bool(args.apply):
        print("必须且只能指定 --dry-run 或 --apply", file=sys.stderr)
        return 2
    if args.apply and args.confirm_revision != CONFIRM_REVISION:
        print(
            "拒绝：--apply 必须提供 "
            f"--confirm-revision {CONFIRM_REVISION}",
            file=sys.stderr,
        )
        return 2
    data_file = Path(args.data_file).resolve()
    try:
        topics = _load_topics(data_file)
    except (OSError, ValueError) as error:
        print(f"受控错误：{error}", file=sys.stderr)
        return 2
    if args.dry_run:
        return await _dry_run(data_file, topics)
    return await _apply(data_file, topics)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="import the controlled argumentative composition topic overlay"
    )
    parser.add_argument(
        "--data-file",
        type=Path,
        required=True,
        help="explicit composition-topics markdown file",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="preview in a rolled-back transaction")
    mode.add_argument("--apply", action="store_true", help="apply the controlled stem updates")
    parser.add_argument(
        "--confirm-revision",
        default="",
        help=f"required for --apply; must equal {CONFIRM_REVISION}",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
