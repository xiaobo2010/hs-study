#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.engine import SessionLocal, engine
from app.models import ContentItem
from app.seeds import (
    WENSHU_ARGUMENTATIVE_COLLECTIONS,
    WENSHU_ARGUMENTATIVE_EDITION,
    WENSHU_ARGUMENTATIVE_LEXICON_EDITION,
    WENSHU_ARGUMENTATIVE_REVISION,
    _stem_update_allowed,
    import_wenshu_records_with_stats,
    load_wenshu,
)

TARGET_COLLECTIONS = {
    name: count
    for name, count in WENSHU_ARGUMENTATIVE_COLLECTIONS.items()
    if name != "lexicon"
}
TARGET_TOTAL = sum(TARGET_COLLECTIONS.values())


def _select_records(data_dir: Path) -> list[dict]:
    records = load_wenshu(data_dir)
    selected = [
        record
        for record in records
        if record["collection"] in TARGET_COLLECTIONS
        and record.get("editorial_edition") == WENSHU_ARGUMENTATIVE_EDITION
        and record.get("editorial_revision") == WENSHU_ARGUMENTATIVE_REVISION
        and _stem_update_allowed(record)
    ]
    counts = Counter(record["collection"] for record in selected)
    expected = Counter(TARGET_COLLECTIONS)
    if counts != expected or len(selected) != TARGET_TOTAL:
        raise ValueError(
            "议论文覆盖层集合或 revision 不匹配："
            f"expected={dict(expected)} actual={dict(counts)} total={len(selected)}"
            f"（lexicon 由 {WENSHU_ARGUMENTATIVE_LEXICON_EDITION} 受控导入）"
        )
    return selected


def _stem_summary(stem: object) -> dict | None:
    if not isinstance(stem, dict):
        return None
    payload = stem.get("payload") if isinstance(stem.get("payload"), dict) else {}
    body = payload.get("text") or payload.get("example") or payload.get("gloss") or ""
    return {
        "collection": stem.get("collection"),
        "id": payload.get("id") or payload.get("w") or "",
        "preview": str(body)[:60],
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


def _confirmed(confirm_revision: str) -> bool:
    if confirm_revision:
        return confirm_revision == WENSHU_ARGUMENTATIVE_REVISION
    if not sys.stdin.isatty():
        print(
            "拒绝：非交互 --apply 必须提供 "
            f"--confirm-revision {WENSHU_ARGUMENTATIVE_REVISION}",
            file=sys.stderr,
        )
        return False
    reply = input(f"输入 {WENSHU_ARGUMENTATIVE_REVISION} 确认写入：").strip()
    return reply == WENSHU_ARGUMENTATIVE_REVISION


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
    print(
        "target_collections: "
        + " ".join(f"{name}={count}" for name, count in TARGET_COLLECTIONS.items())
    )
    print(f"planned_create: {plan['create']}")
    print(f"planned_update: {plan['update']}")
    print(f"planned_skip: {plan['skip']}")


async def _load_existing(db: AsyncSession, records: list[dict]) -> dict[str, ContentItem]:
    keys = [record["source_key"] for record in records]
    rows = (await db.execute(select(ContentItem).where(ContentItem.source_key.in_(keys)))).scalars().all()
    return {row.source_key: row for row in rows if row.source_key}


async def _dry_run(data_dir: Path, records: list[dict]) -> int:
    async with engine.connect() as conn:
        transaction = await conn.begin()
        try:
            # 默认 conditional-savepoint：importer 内部的 commit 只释放 savepoint，
            # 外层 transaction.rollback() 仍能丢弃全部 dry-run 写入。
            async with AsyncSession(bind=conn, expire_on_commit=False) as db:
                existing = await _load_existing(db, records)
                _print_plan(records, existing, _plan(records, existing))
                stats = await import_wenshu_records_with_stats(db, records)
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
            existing = await _load_existing(db, records)
            _print_plan(records, existing, _plan(records, existing))
            stats = await import_wenshu_records_with_stats(db, records)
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
        return await _dry_run(data_dir, records)
    return await _apply(records)


def main() -> None:
    parser = argparse.ArgumentParser(description="import the controlled argumentative editorial overlay")
    parser.add_argument("--data-dir", type=Path, required=True, help="explicit wenshu seed directory")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="preview in a rolled-back transaction")
    mode.add_argument("--apply", action="store_true", help="apply the controlled stem updates")
    parser.add_argument(
        "--confirm-revision",
        default="",
        help=f"required for non-interactive --apply; must equal {WENSHU_ARGUMENTATIVE_REVISION}",
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
