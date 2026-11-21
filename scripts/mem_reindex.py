#!/usr/bin/env python3
"""记忆索引重建运维 CLI（M5 / 计划 §8）。行为细节与授权边界说明由主文档维护。

用法：
  backend/.venv/bin/python scripts/mem_reindex.py --db sqlite+aiosqlite:////tmp/x.db
  backend/.venv/bin/python scripts/mem_reindex.py --db <pg-url> --status active --apply
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.ai.quota import PLAN_RANK
from app.models import Job, MemoryItem, User
from app.models.memory import MEMORY_STATUSES, MEMORY_SUBJECTS

JOB_KIND = "memory.index"
PROMPT_VERSION = "memory-index-v1"


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="重建记忆索引（入队 memory.index job）")
    parser.add_argument(
        "--db",
        default=os.environ.get("DATABASE_URL"),
        help="目标数据库连接串（默认取环境变量 DATABASE_URL）",
    )
    parser.add_argument("--user", type=int, default=None, help="仅重建该 user_id 的条目")
    parser.add_argument("--subject", choices=sorted(MEMORY_SUBJECTS), default=None)
    parser.add_argument("--status", choices=sorted(MEMORY_STATUSES), default=None)
    parser.add_argument("--embedding-model", default=None, help="仅重建该向量模型已索引的条目")
    parser.add_argument("--limit", type=int, default=None, help="最多处理 N 条")
    parser.add_argument("--apply", action="store_true", help="真正写库（默认 dry-run）")
    return parser.parse_args(argv)


def _target_stmt(args: argparse.Namespace):
    stmt = select(MemoryItem).order_by(MemoryItem.id)
    if args.user is not None:
        stmt = stmt.where(MemoryItem.user_id == args.user)
    if args.subject is not None:
        stmt = stmt.where(MemoryItem.subject == args.subject)
    if args.status is not None:
        stmt = stmt.where(MemoryItem.status == args.status)
    if args.embedding_model is not None:
        stmt = stmt.where(MemoryItem.embedding_model == args.embedding_model)
    if args.limit is not None:
        stmt = stmt.limit(args.limit)
    return stmt


async def run(args: argparse.Namespace) -> int:
    if not args.db:
        print("缺少数据库连接串：--db 或环境变量 DATABASE_URL", file=sys.stderr)
        return 2
    engine = create_async_engine(args.db)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as db:
            items = (await db.scalars(_target_stmt(args))).all()
            if not args.apply:
                print(f"[dry-run] 匹配 {len(items)} 条记忆条目，将重置 pending 并入队 {JOB_KIND}：")
                for item in items[:50]:
                    print(
                        f"  id={item.id} user_id={item.user_id} kind={item.kind} "
                        f"subject={item.subject} status={item.status} "
                        f"revision={item.active_revision}->{item.latest_revision + 1} "
                        f"model={item.embedding_model}"
                    )
                if len(items) > 50:
                    print(f"  ...（其余 {len(items) - 50} 条省略）")
                print("确认无误后加 --apply 执行。")
                return 0

            user_ids = {item.user_id for item in items}
            users = (await db.scalars(select(User).where(User.id.in_(user_ids)))).all()
            priority = {user.id: PLAN_RANK.get(user.plan, 0) for user in users}
            for item in items:
                item.latest_revision += 1
                item.status = "pending"
                db.add(
                    Job(
                        user_id=item.user_id,
                        kind=JOB_KIND,
                        params={
                            "memoryId": item.id,
                            "revision": item.latest_revision,
                            "contentHash": item.content_hash,
                        },
                        status="pending",
                        priority=priority.get(item.user_id, 0),
                        prompt_version=PROMPT_VERSION,
                    )
                )
            await db.commit()
            print(f"[apply] 已重置 {len(items)} 条为 pending 并入队 {len(items)} 个 {JOB_KIND} job")
            return 0
    finally:
        await engine.dispose()


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
