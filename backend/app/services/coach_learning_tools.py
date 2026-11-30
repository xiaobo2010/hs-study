from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import case, func, or_, select

from app.core import storage
from app.core.deps import CurrentUser
from app.core.storage import StorageError
from app.models import (
    Asset,
    Attempt,
    ContentItem,
    KnowledgePoint,
    Mastery,
    ReviewTask,
    VocabState,
)
from app.services import math_bank
from app.services.library_query import list_entries

LEARNING_WINDOW_DAYS = 30
MAX_OUTPUT_LIST = 10
MAX_WEAK_SCAN = 2000
MAX_TEXT = 4000
IMAGE_MIMES = frozenset({"image/jpeg", "image/png", "image/webp"})
LIBRARY_KINDS = frozenset(
    {
        "courseware",
        "function_plot",
        "calculation",
        "asset",
        "writing_practice",
        "writing_material",
        "writing_work",
        "math_note",
        "memory",
        "web_capture",
        "math_bank_draft",
    }
)
SEARCHABLE_LIBRARY_KINDS = tuple(
    kind for kind in LIBRARY_KINDS if kind != "memory"
)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _iso(value: datetime | None) -> str | None:
    moment = _as_utc(value)
    return moment.isoformat() if moment is not None else None


def _clip(value: object, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _like_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _dump_size(value: object) -> int:
    return len(json.dumps(value, ensure_ascii=False))


def _shrink(value: object, string_limit: int, list_limit: int = 12) -> object:
    if isinstance(value, str):
        if len(value) <= string_limit:
            return value
        return value[:string_limit] + "…"
    if isinstance(value, dict):
        return {key: _shrink(item, string_limit, list_limit) for key, item in value.items()}
    if isinstance(value, list):
        return [_shrink(item, string_limit, list_limit) for item in value[:list_limit]]
    return value


def fit_tool_result(payload: dict, *, list_key: str | None = None) -> dict:
    if list_key and isinstance(payload.get(list_key), list):
        while len(payload[list_key]) > 1 and _dump_size(payload) > MAX_TEXT:
            payload[list_key].pop()
            payload["truncated"] = True
    if _dump_size(payload) > MAX_TEXT:
        shrunk = _shrink(payload, 600, 10)
        if isinstance(shrunk, dict):
            payload = shrunk
    if _dump_size(payload) > MAX_TEXT and list_key and isinstance(payload.get(list_key), list):
        while payload[list_key] and _dump_size(payload) > MAX_TEXT:
            payload[list_key].pop()
            payload["truncated"] = True
    if _dump_size(payload) <= MAX_TEXT:
        return payload
    shrunk = _shrink(payload, 240, 6)
    if isinstance(shrunk, dict):
        payload = shrunk
    while _dump_size(payload) > MAX_TEXT:
        key = max(payload, key=lambda name: _dump_size(payload[name]))
        if isinstance(payload[key], str):
            payload[key] = payload[key][: max(0, len(payload[key]) // 2)] + "…"
        elif isinstance(payload[key], list):
            if payload[key]:
                payload[key].pop()
            else:
                payload[key] = "[已裁剪]"
        elif isinstance(payload[key], dict):
            if payload[key]:
                payload[key].pop(next(iter(payload[key])))
            else:
                payload[key] = "[已裁剪]"
        else:
            payload[key] = "[已裁剪]"
        payload["truncated"] = True
    return payload


def _first_kp(item: ContentItem | None) -> int | None:
    if item is None:
        return None
    for point_id in item.knowledge_point_ids or []:
        if isinstance(point_id, int) and not isinstance(point_id, bool):
            return point_id
    return None


def _stem_preview(item: ContentItem | None, limit: int = 240) -> str:
    stem = item.stem if item is not None and isinstance(item.stem, dict) else {}
    text = stem.get("text") or stem.get("passage") or ""
    return _clip(text, limit)


async def _mastered_points(db, user: CurrentUser, item_ids: list[int]) -> set[int]:
    points = [point for point in item_ids if isinstance(point, int)]
    if not points:
        return set()
    rows = (
        await db.scalars(
            select(Mastery).where(
                Mastery.user_id == user.id, Mastery.knowledge_point_id.in_(points)
            )
        )
    ).all()
    return {
        row.knowledge_point_id
        for row in rows
        if isinstance(row.evidence, dict) and row.evidence.get("manualMastered")
    }


async def get_learning_profile(db, user: CurrentUser) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=LEARNING_WINDOW_DAYS)
    window = (Attempt.user_id == user.id, Attempt.created_at >= since)
    total, correct, duration = (
        await db.execute(
            select(
                func.count(Attempt.id),
                func.coalesce(func.sum(case((Attempt.correct.is_(True), 1), else_=0)), 0),
                func.coalesce(func.sum(Attempt.duration_s), 0),
            ).where(*window)
        )
    ).one()
    total, correct, duration = int(total or 0), int(correct or 0), int(duration or 0)
    subject_rows = (
        await db.execute(
            select(
                ContentItem.subject,
                func.count(Attempt.id),
                func.coalesce(func.sum(case((Attempt.correct.is_(True), 1), else_=0)), 0),
            )
            .outerjoin(ContentItem, Attempt.content_item_id == ContentItem.id)
            .where(*window)
            .group_by(ContentItem.subject)
        )
    ).all()
    by_subject: dict[str, dict[str, int]] = {}
    for subject, attempts, right in subject_rows:
        key = subject if subject in {"chinese", "math", "english"} else "other"
        bucket = by_subject.setdefault(key, {"attempts": 0, "correct": 0})
        bucket["attempts"] += int(attempts or 0)
        bucket["correct"] += int(right or 0)
    active_days = len(
        (
            await db.execute(
                select(func.date(Attempt.created_at))
                .where(*window)
                .group_by(func.date(Attempt.created_at))
                .limit(LEARNING_WINDOW_DAYS + 1)
            )
        ).all()
    )

    due_condition = or_(ReviewTask.due_at.is_(None), ReviewTask.due_at <= now)
    due_tasks = (
        await db.scalars(
            select(ReviewTask)
            .where(
                ReviewTask.user_id == user.id,
                ReviewTask.status == "pending",
                due_condition,
            )
            .order_by(
                case((ReviewTask.due_at.is_(None), 0), else_=1),
                ReviewTask.due_at,
                ReviewTask.id,
            )
            .limit(MAX_OUTPUT_LIST)
        )
    ).all()
    due_total = await db.scalar(
        select(func.count()).select_from(ReviewTask).where(
            ReviewTask.user_id == user.id,
            ReviewTask.status == "pending",
            due_condition,
        )
    )
    vocab_due = await db.scalar(
        select(func.count()).select_from(VocabState).where(
            VocabState.user_id == user.id,
            or_(VocabState.due_at.is_(None), VocabState.due_at <= now),
        )
    )

    weak_rows = (
        await db.execute(
            select(ContentItem.knowledge_point_ids, Attempt.correct)
            .join(ContentItem, Attempt.content_item_id == ContentItem.id)
            .where(
                Attempt.user_id == user.id,
                Attempt.correct.is_not(None),
                Attempt.created_at >= since,
            )
            .order_by(Attempt.id.desc())
            .limit(MAX_WEAK_SCAN)
        )
    ).all()
    weak_truncated = len(weak_rows) >= MAX_WEAK_SCAN
    stats: dict[int, list[int]] = {}
    for point_ids, is_correct in weak_rows:
        for point_id in set(point_ids or []):
            if isinstance(point_id, int) and not isinstance(point_id, bool):
                bucket = stats.setdefault(point_id, [0, 0])
                bucket[0] += 1
                bucket[1] += int(is_correct is True)
    ranked = sorted(
        (
            (point_id, total_count, right)
            for point_id, (total_count, right) in stats.items()
            if total_count >= 1
        ),
        key=lambda entry: (entry[2] / entry[1], -entry[1], entry[0]),
    )[:MAX_OUTPUT_LIST]
    names = {}
    point_ids = [entry[0] for entry in ranked]
    if point_ids:
        points = (
            await db.scalars(select(KnowledgePoint).where(KnowledgePoint.id.in_(point_ids)))
        ).all()
        names = {point.id: point for point in points}
    weak = []
    for point_id, total_count, right in ranked:
        point = names.get(point_id)
        if point is None:
            continue
        weak.append(
            {
                "knowledgePointId": point_id,
                "subject": point.subject,
                "name": point.name,
                "attempts": total_count,
                "correct": right,
                "accuracy": round(100 * right / total_count),
            }
        )

    return fit_tool_result({
        "windowDays": LEARNING_WINDOW_DAYS,
        "generatedAt": now.isoformat(),
        "activity": {
            "attempts": total,
            "correct": correct,
            "accuracy": round(100 * correct / total) if total else 0,
            "activeDays": active_days,
            "durationSeconds": duration,
            "subjects": by_subject,
        },
        "weakKnowledgePoints": weak[:5],
        "weakKnowledgePointScan": {
            "attempts": len(weak_rows),
            "truncated": weak_truncated,
        },
        "dueReviews": {
            "total": int(due_total or 0),
            "vocabularyDue": int(vocab_due or 0),
            "tasks": [
                {
                    "subject": task.subject,
                    "dueAt": _iso(task.due_at),
                    "contentItemId": task.content_item_id,
                    "origin": task.origin,
                }
                for task in due_tasks
            ],
        },
    })


async def list_mistakes(db, user: CurrentUser, args) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=args.days)
    stmt = (
        select(Attempt, ContentItem)
        .outerjoin(ContentItem, Attempt.content_item_id == ContentItem.id)
        .where(
            Attempt.user_id == user.id,
            Attempt.correct.is_(False),
            Attempt.created_at >= since,
            or_(ContentItem.id.is_(None), ContentItem.verification_status != "failed"),
        )
        .order_by(Attempt.id.desc())
        .limit(args.limit + 1)
    )
    if args.subject is not None:
        stmt = stmt.where(ContentItem.subject == args.subject)
    if args.cursor is not None:
        stmt = stmt.where(Attempt.id < args.cursor)
    rows = (await db.execute(stmt)).all()
    page = rows[: args.limit]
    mastered = await _mastered_points(
        db, user, [point for _, item in page if (point := _first_kp(item)) is not None]
    )
    results = []
    for attempt, item in page:
        point_id = _first_kp(item)
        tags = [tag for tag in (attempt.error_tags or []) if isinstance(tag, str)]
        results.append(
            {
                "attemptId": attempt.id,
                "subject": item.subject if item is not None else None,
                "knowledgePointId": point_id,
                "knowledge": _clip((item.stem or {}).get("knowledge"), 80) if item is not None else "",
                "errorType": tags[0] if tags else "",
                "errorTypes": tags[:5],
                "status": (
                    "mastered"
                    if point_id in mastered
                    else "learning"
                    if attempt.hint_used
                    else "unmastered"
                ),
                "hintUsed": bool(attempt.hint_used),
                "createdAt": _iso(attempt.created_at),
                "stemPreview": _stem_preview(item),
            }
        )
    payload = fit_tool_result(
        {
            "days": args.days,
            "subject": args.subject,
            "items": results,
        },
        list_key="items",
    )
    payload["nextCursor"] = (
        payload["items"][-1]["attemptId"]
        if len(rows) > args.limit and payload.get("items")
        else None
    )
    return payload


async def read_mistake(db, user: CurrentUser, attempt_id: int) -> dict[str, Any]:
    attempt = await db.scalar(
        select(Attempt).where(
            Attempt.id == attempt_id,
            Attempt.user_id == user.id,
            Attempt.correct.is_(False),
        )
    )
    if attempt is None:
        raise ValueError("mistake_not_found")
    item = None
    if attempt.content_item_id is not None:
        item = await db.get(ContentItem, attempt.content_item_id)
        if item is not None and (
            item.verification_status == "failed"
            or (item.created_by is not None and item.created_by != user.id)
        ):
            raise ValueError("mistake_context_not_found")
    stem = item.stem if item is not None and isinstance(item.stem, dict) else {}
    text = stem.get("text") or stem.get("passage") or ""
    if not text and stem.get("questions"):
        text = json.dumps(stem["questions"], ensure_ascii=False)
    result: dict[str, Any] = {
        "attemptId": attempt.id,
        "subject": item.subject if item is not None else None,
        "knowledge": _clip(stem.get("knowledge"), 120),
        "errorTags": [tag for tag in (attempt.error_tags or []) if isinstance(tag, str)][:10],
        "hintUsed": bool(attempt.hint_used),
        "createdAt": _iso(attempt.created_at),
        "yourAnswer": _clip(json.dumps(attempt.raw_answer or {}, ensure_ascii=False), 800),
        "question": _clip(text, 1500) if text else None,
        "analysis": _clip((item.explanation or {}).get("text"), 800)
        if item is not None and isinstance(item.explanation, dict)
        else None,
    }
    return fit_tool_result(result)


async def search_my_library(
    db, user: CurrentUser, *, query: str, kind: str | None, limit: int, use_memory: bool
) -> dict[str, Any]:
    if kind is not None and kind not in LIBRARY_KINDS:
        raise ValueError("library_kind_invalid")
    if kind == "memory" and not use_memory:
        raise ValueError("memory_disabled")
    needle = query.strip().casefold()
    if kind is not None:
        kinds = [kind]
    elif use_memory:
        kinds = [None]
    else:
        kinds = list(SEARCHABLE_LIBRARY_KINDS)
    results: list[dict[str, Any]] = []
    for branch in kinds:
        rows = await list_entries(
            db, user.id, branch, needle or None, None, min(limit + 1, 21)
        )
        for row in rows:
            row_kind = str(row.get("kind") or "")
            if row_kind not in LIBRARY_KINDS:
                continue
            if row_kind == "memory" and not use_memory:
                continue
            results.append(
                {
                    "id": f"{row_kind}:{row.get('row_id')}",
                    "kind": row_kind,
                    "title": _clip(row.get("title"), 160),
                    "summary": _clip(row.get("summary"), 180),
                    "status": _clip(row.get("status"), 32),
                    "updatedAt": _iso(row.get("updated_at")),
                }
            )
    results.sort(
        key=lambda entry: (entry.get("updatedAt") or "", entry["kind"], entry["id"]),
        reverse=True,
    )
    return fit_tool_result(
        {
            "query": query.strip(),
            "kind": kind,
            "memoryIncluded": use_memory,
            "items": results[:limit],
            "truncated": len(results) > limit,
        },
        list_key="items",
    )


async def search_math_bank(db, args) -> dict[str, Any]:
    needle = args.query.strip().casefold()
    stmt = math_bank.public_bank_query().where(
        ContentItem.verification_status == "verified",
        ContentItem.stem["source"]["year"].as_integer().is_not(None),
        ContentItem.stem["source"]["paper"].as_string().is_not(None),
        ContentItem.stem["source"]["number"].as_integer().is_not(None),
        ContentItem.stem["question_format"].as_string().in_(math_bank.QUESTION_FORMATS),
    )
    if args.cursor is not None:
        stmt = stmt.where(ContentItem.id > args.cursor)
    if args.year is not None:
        stmt = stmt.where(ContentItem.stem["source"]["year"].as_integer() == args.year)
    if args.format is not None:
        stmt = stmt.where(ContentItem.stem["question_format"].as_string() == args.format)
    if needle:
        pattern = "%" + _like_escape(needle) + "%"
        stmt = stmt.where(
            or_(
                func.lower(ContentItem.stem["title"].as_string()).like(pattern, escape="\\"),
                func.lower(ContentItem.stem["text"].as_string()).like(pattern, escape="\\"),
                func.lower(ContentItem.stem["knowledge"].as_string()).like(pattern, escape="\\"),
            )
        )
    rows = (
        await db.scalars(stmt.order_by(ContentItem.id).limit(args.limit + 1))
    ).all()
    browsable_rows = [item for item in rows if math_bank.browsable(item)]
    page = browsable_rows[: args.limit]
    payload = fit_tool_result(
        {
            "query": args.query.strip(),
            "year": args.year,
            "format": args.format,
            "items": [
                {
                    **math_bank.list_item(item),
                    "contentItemId": item.id,
                    "stemPreview": _stem_preview(item, 240),
                    "answerIncluded": False,
                }
                for item in page
            ],
            "scanned": len(rows),
        },
        list_key="items",
    )
    available_more = len(rows) > args.limit
    trimmed = len(payload.get("items") or []) < len(page)
    cursor = None
    if payload.get("items") and (available_more or trimmed):
        cursor = payload["items"][-1]["contentItemId"]
    scan_cursor = rows[-1].id if (available_more or trimmed) and rows else None
    payload["nextCursor"] = cursor
    payload["scanCursor"] = scan_cursor
    payload["truncated"] = bool(scan_cursor) or bool(payload.get("truncated"))
    return payload


async def read_math_bank_question(db, user: CurrentUser, source_key: str) -> dict[str, Any]:
    item = await db.scalar(
        math_bank.public_bank_query().where(
            ContentItem.source_key == source_key,
            ContentItem.verification_status == "verified",
        )
    )
    if item is None or not math_bank.browsable(item):
        raise ValueError("math_question_not_found")
    detail = math_bank.detail(item)
    stem = detail.get("stem") if isinstance(detail.get("stem"), dict) else {}
    stem["text"] = _clip(stem.get("text"), 2400)
    stem["raw_text"] = None
    detail["stem"] = stem
    detail["warnings"] = (detail.get("warnings") or [])[:10]
    attempted = await db.scalar(
        select(Attempt.id)
        .where(Attempt.user_id == user.id, Attempt.content_item_id == item.id)
        .limit(1)
    )
    if attempted is not None:
        detail["answerUnlocked"] = True
        detail["answer"] = math_bank.answer_payload(item)
        detail["explanation"] = math_bank.explanation_payload(item)
    else:
        detail.pop("answer", None)
        detail.pop("explanation", None)
        detail["answerUnlocked"] = False
        detail["answerNotice"] = "本题尚无本人作答记录，按训练规则暂不展示答案与解析。"
    return fit_tool_result(detail)


async def ocr_attached_asset(
    db, user: CurrentUser, *, asset_id: int, state, request_id: str
) -> dict[str, Any]:
    if asset_id not in state.allowed_asset_ids:
        raise ValueError("asset_not_attached")
    asset = await db.scalar(
        select(Asset).where(Asset.id == asset_id, Asset.user_id == user.id)
    )
    if asset is None:
        raise ValueError("asset_not_found")
    if asset_id in state.ocr_results:
        result = fit_tool_result(
            dict(state.ocr_results[asset_id], repeated=True, cached=True)
        )
        return result
    text = (asset.ocr_text or "").strip()
    if text:
        result = fit_tool_result({
            "assetId": asset.id,
            "mime": asset.mime,
            "status": asset.ocr_status or "done",
            "engine": asset.ocr_engine,
            "text": text[:MAX_TEXT],
            "truncated": len(text) > MAX_TEXT,
            "cached": True,
            "units": 0,
        })
        state.ocr_results[asset_id] = result
        return result
    if asset.mime not in IMAGE_MIMES:
        raise ValueError("asset_ocr_unsupported")
    if state.ocr_executions >= 1:
        raise ValueError("asset_ocr_budget_exhausted")
    try:
        content = await storage.get_blob(db, asset.id)
    except StorageError as exc:
        raise ValueError(exc.code) from None
    from app.ai import ocr as ocr_service
    from app.ai.gateway import Principal
    from app.ai.ocr import OcrError

    principal = Principal(user_id=user.id, role=user.role, plan=user.plan)
    state.ocr_executions += 1
    try:
        outcome = await ocr_service.recognize(
            db, principal, content, asset.mime, f"{request_id}:ocr:{asset.id}"
        )
    except OcrError as exc:
        raise ValueError(exc.code) from None
    text = str(outcome.get("text") or "").strip()
    asset.ocr_status = "done"
    asset.ocr_text = text
    asset.ocr_engine = outcome.get("engine")
    asset.ocr_at = datetime.now(timezone.utc)
    await db.commit()
    result = fit_tool_result({
        "assetId": asset.id,
        "mime": asset.mime,
        "status": "done",
        "engine": outcome.get("engine"),
        "text": text[:MAX_TEXT],
        "truncated": len(text) > MAX_TEXT,
        "cached": False,
        "units": int(outcome.get("units") or 0),
    })
    state.ocr_results[asset_id] = result
    return result
