#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import SessionLocal, engine
from app.models import ContentItem
from app.seeds import (
    WENSHU_LANGUP_ARGUMENTATIVE_EDITION,
    WENSHU_LANGUP_ARGUMENTATIVE_REVISION,
    WENSHU_LANGUP_ARGUMENTATIVE_SOURCE_KEYS,
    _stem_update_allowed,
    import_wenshu_records_with_stats,
    load_wenshu,
)

TARGET_TOTAL = len(WENSHU_LANGUP_ARGUMENTATIVE_SOURCE_KEYS)


def _select_records(data_dir: Path) -> list[dict]:
    records = load_wenshu(data_dir)
    selected = [
        record
        for record in records
        if record["collection"] == "langup"
        and record.get("editorial_edition") == WENSHU_LANGUP_ARGUMENTATIVE_EDITION
        and record.get("editorial_revision") == WENSHU_LANGUP_ARGUMENTATIVE_REVISION
        and record.get("source_key") in WENSHU_LANGUP_ARGUMENTATIVE_SOURCE_KEYS
        and _stem_update_allowed(record)
    ]
    keys = {record["source_key"] for record in selected}
    if len(selected) != TARGET_TOTAL or keys != set(WENSHU_LANGUP_ARGUMENTATIVE_SOURCE_KEYS):
        raise ValueError(
            "语言升格覆盖层 source_key 或 revision 不匹配："
            f"expected={TARGET_TOTAL} actual={len(selected)}"
        )
    return selected


def _stem_summary(stem: object) -> dict | None:
    if not isinstance(stem, dict):
        return None
    payload = stem.get("payload") if isinstance(stem.get("payload"), dict) else {}
    return {
        "collection": stem.get("collection"),
        "id": payload.get("id") or "",
        "preview": str(payload.get("demo") or "")[:60],
    }


def _changed_keys(old: object, new: object) -> list[str]:
    if not isinstance(old, dict) or not isinstance(new, dict):
        return []
    return sorted(key for key in set(old) | set(new) if old.get(key) != new.get(key))


def _plan(records: list[dict], existing: dict[str, ContentItem]) -> dict[str, int]:
    plan = {"create": 0, "update": 0, "skip": 0}
    for record in records:
        row = existing.get(record["source_key"])
        if row is None:
            plan["create"] += 1
        elif row.stem != record["stem"]:
            plan["update"] += 1
        else:
            plan["skip"] += 1
    return plan


def _assert_public_managed(records: list[dict], existing: dict[str, ContentItem]) -> None:
    missing = [record["source_key"] for record in records if record["source_key"] not in existing]
    if missing:
        raise ValueError(f"拒绝：目标生产记录不存在，不做 create：{missing}")
    blocked = []
    for record in records:
        row = existing[record["source_key"]]
        if (
            row.subject != "chinese"
            or row.kind != "writing_reference"
            or row.source_type != "bank"
            or row.created_by is not None
        ):
            blocked.append(
                f"{record['source_key']}: subject={row.subject} kind={row.kind}"
                f" source_type={row.source_type} created_by={row.created_by}"
            )
    if blocked:
        raise ValueError(f"拒绝：目标不是公有受管记录：{blocked}")


def _confirmed(confirm_revision: str) -> bool:
    if confirm_revision:
        return confirm_revision == WENSHU_LANGUP_ARGUMENTATIVE_REVISION
    if not sys.stdin.isatty():
        print(
            "拒绝：非交互 --apply 必须提供 "
            f"--confirm-revision {WENSHU_LANGUP_ARGUMENTATIVE_REVISION}",
            file=sys.stderr,
        )
        return False
    reply = input(f"输入 {WENSHU_LANGUP_ARGUMENTATIVE_REVISION} 确认写入：").strip()
    return reply == WENSHU_LANGUP_ARGUMENTATIVE_REVISION


def _print_plan(records: list[dict], existing: dict[str, ContentItem], plan: dict[str, int]) -> None:
    for record in records:
        row = existing.get(record["source_key"])
        old_stem = row.stem if row is not None else None
        new_stem = record["stem"]
        print(
            json.dumps(
                {
                    "source_key": record["source_key"],
                    "old": _stem_summary(old_stem),
                    "new": _stem_summary(new_stem),
                    "changed": _changed_keys(old_stem, new_stem),
                },
                ensure_ascii=False,
            )
        )
    print(f"target_total: {TARGET_TOTAL}")
    print("target_collection: langup=22")
    print(f"planned_create: {plan['create']}")
    print(f"planned_update: {plan['update']}")
    print(f"planned_skip: {plan['skip']}")


async def _load_existing(
    db: AsyncSession, records: list[dict], *, for_update: bool = False
) -> dict[str, ContentItem]:
    keys = [record["source_key"] for record in records]
    statement = select(ContentItem).where(ContentItem.source_key.in_(keys))
    if for_update:
        statement = statement.with_for_update()
    rows = (await db.execute(statement)).scalars().all()
    by_key: dict[str, ContentItem] = {}
    duplicates: set[str] = set()
    for row in rows:
        if not row.source_key:
            continue
        if row.source_key in by_key:
            duplicates.add(row.source_key)
        else:
            by_key[row.source_key] = row
    if duplicates:
        raise ValueError(f"拒绝：目标 source_key 不唯一，整批拒绝：{sorted(duplicates)}")
    return by_key


async def _dry_run(records: list[dict]) -> int:
    async with engine.connect() as conn:
        transaction = await conn.begin()
        try:
            async with AsyncSession(bind=conn, expire_on_commit=False) as db:
                existing = await _load_existing(db, records)
                _assert_public_managed(records, existing)
                _print_plan(records, existing, _plan(records, existing))
                stats = await import_wenshu_records_with_stats(db, records)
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


async def _apply(records: list[dict]) -> int:
    async with SessionLocal() as db:
        try:
            existing = await _load_existing(db, records, for_update=True)
            _assert_public_managed(records, existing)
            _print_plan(records, existing, _plan(records, existing))
            stats = await import_wenshu_records_with_stats(db, records)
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
    data_dir = Path(args.data_dir).resolve()
    if args.apply and not _confirmed(getattr(args, "confirm_revision", "")):
        return 2
    try:
        records = _select_records(data_dir)
    except (OSError, ValueError) as error:
        print(f"受控错误：{error}", file=sys.stderr)
        return 2
    if args.dry_run:
        return await _dry_run(records)
    return await _apply(records)


def main() -> None:
    parser = argparse.ArgumentParser(description="import the controlled argumentative langup overlay")
    parser.add_argument("--data-dir", type=Path, required=True, help="explicit wenshu seed directory")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="preview in a rolled-back transaction")
    mode.add_argument("--apply", action="store_true", help="apply the controlled stem updates")
    parser.add_argument(
        "--confirm-revision",
        default="",
        help=(
            "required for non-interactive --apply; must equal "
            f"{WENSHU_LANGUP_ARGUMENTATIVE_REVISION}"
        ),
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
