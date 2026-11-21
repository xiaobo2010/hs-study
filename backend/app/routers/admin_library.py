import json
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError
from sqlalchemy import Text, cast, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.exc import StaleDataError
from sqlalchemy.orm.attributes import flag_modified

from app.core.admin_audit import record_audit
from app.core.deps import CurrentUser, require_owner
from app.core.errors import error_body
from app.core.grants import as_utc
from app.db.engine import get_db
from app.models import AdminAuditLog, ContentItem
from app.schemas.admin_library import LibraryImport, LibraryImportItem, LibraryPatch, Verification
from app.services.library import (
    LibraryChange, export_source_key, field_diff, integrity_errors, iso_utc, item_view, lock_library_write, plan_import,
)

router = APIRouter(prefix="/admin", tags=["admin"])
Owner = Annotated[CurrentUser, Depends(require_owner)]
Db = Annotated[AsyncSession, Depends(get_db)]
Id = Annotated[int, Path(ge=1, le=2_147_483_647)]
Limit = Annotated[int, Query(ge=1, le=100)]
Cursor = Annotated[str | None, Query(max_length=10)]


def cursor_id(cursor: str) -> int:
    if not cursor.isascii() or not cursor.isdecimal() or not 1 <= int(cursor) <= 2_147_483_647:
        raise HTTPException(422, "invalid_cursor")
    return int(cursor)


async def _page(db: AsyncSession, stmt, id_column, cursor: str | None, limit: int):
    if cursor is not None:
        stmt = stmt.where(id_column < cursor_id(cursor))
    rows = (await db.scalars(stmt.order_by(id_column.desc()).limit(limit + 1))).all()
    return rows[:limit], str(rows[limit - 1].id) if len(rows) > limit else None


@router.get("/audit-logs")
async def audit_logs(
    owner: Owner,
    db: Db,
    actor_id: Annotated[int | None, Query(alias="actorId", ge=1, le=2_147_483_647)] = None,
    action: Annotated[str | None, Query(max_length=64)] = None,
    target_type: Annotated[str | None, Query(alias="targetType", max_length=32)] = None,
    target_id: Annotated[str | None, Query(alias="targetId", max_length=64)] = None,
    from_time: Annotated[datetime | None, Query(alias="from")] = None,
    to_time: Annotated[datetime | None, Query(alias="to")] = None,
    cursor: Cursor = None,
    limit: Limit = 20,
):
    stmt = select(AdminAuditLog)
    for column, value in (
        (AdminAuditLog.actor_user_id, actor_id), (AdminAuditLog.action, action),
        (AdminAuditLog.target_type, target_type), (AdminAuditLog.target_id, target_id),
    ):
        if value is not None:
            stmt = stmt.where(column == value)
    start = as_utc(from_time) if from_time is not None else None
    end = as_utc(to_time) if to_time is not None else None
    if start and end and start > end:
        raise HTTPException(422, "invalid_time_range")
    sqlite = db.get_bind().dialect.name == "sqlite"
    if start:
        lower = start.replace(tzinfo=None).isoformat(sep=" ") if sqlite else start
        stmt = stmt.where(AdminAuditLog.created_at >= lower)
    if end:
        upper = end.replace(tzinfo=None).isoformat(sep=" ", timespec="microseconds") if sqlite else end
        stmt = stmt.where(AdminAuditLog.created_at <= upper)
    rows, next_cursor = await _page(db, stmt, AdminAuditLog.id, cursor, limit)
    return {
        "items": [
            {
                "id": row.id, "actorUserId": row.actor_user_id, "actorUsername": row.actor_username,
                "actorRole": row.actor_role, "action": row.action, "targetType": row.target_type,
                "targetId": row.target_id, "before": row.before, "after": row.after,
                "requestId": row.request_id, "createdAt": iso_utc(row.created_at),
            }
            for row in rows
        ],
        "nextCursor": next_cursor,
    }


@router.get("/library")
async def list_library(
    owner: Owner,
    db: Db,
    subject: Annotated[str | None, Query(max_length=32)] = None,
    kind: Annotated[str | None, Query(max_length=32)] = None,
    verification: Verification | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    cursor: Cursor = None,
    limit: Limit = 20,
):
    stmt = _library_query(db, subject, kind, verification, q)
    rows, next_cursor = await _page(db, stmt, ContentItem.id, cursor, limit)
    return {"items": [item_view(row, full=False) for row in rows], "nextCursor": next_cursor}


def _library_query(db, subject, kind, verification, q):
    stmt = select(ContentItem)
    for column, value in (
        (ContentItem.subject, subject), (ContentItem.kind, kind), (ContentItem.verification_status, verification),
    ):
        if value is not None:
            stmt = stmt.where(column == value)
    if q and q.strip():
        term = q.strip()
        terms = {term, json.dumps(term, ensure_ascii=db.get_bind().dialect.name == "sqlite")[1:-1]}
        stmt = stmt.where(or_(ContentItem.source_key.icontains(term, autoescape=True), *(
            cast(column, Text).icontains(value, autoescape=True)
            for column in (ContentItem.stem, ContentItem.answer, ContentItem.explanation)
            for value in sorted(terms)
        )))
    return stmt


async def export_resource(db, stmt, id_column, view, name, request, owner, action, target_type, filtered):
    chunks = [b'{"items":[']
    size = len(chunks[0])
    count = 0
    rows = await db.stream(stmt.order_by(id_column).execution_options(yield_per=100))
    try:
        async for row in rows:
            encoded = json.dumps(view(row), ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
            size += len(encoded) + bool(count)
            if size > 32 * 1024 * 1024 - 2:
                raise HTTPException(413, "resource_export_too_large")
            if count:
                chunks.append(b",")
            chunks.append(encoded)
            count += 1
    finally:
        await rows.close()
    chunks.append(b"]}")
    record_audit(db, request, owner, action, target_type, "collection", after={"count": count, "filtered": filtered})
    await db.commit()
    return Response(b"".join(chunks), media_type="application/json", headers={
        "Content-Disposition": f'attachment; filename="{name}.json"', "Cache-Control": "no-store",
    })


@router.get("/library/export")
async def export_library(
    request: Request, owner: Owner, db: Db,
    subject: Annotated[str | None, Query(max_length=32)] = None,
    kind: Annotated[str | None, Query(max_length=32)] = None,
    verification: Verification | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
):
    def view(result):
        row = result[0]
        return {**item_view(row), "sourceKey": export_source_key(row)}

    return await export_resource(
        db, _library_query(db, subject, kind, verification, q), ContentItem.id, view,
        "library", request, owner, "library.export", "content_item", any((subject, kind, verification, q)),
    )


@router.get("/library/{item_id}")
async def library_detail(item_id: Id, owner: Owner, db: Db):
    row = await db.get(ContentItem, item_id)
    if row is None:
        raise HTTPException(404, "content_not_found")
    return item_view(row)


def _apply_changes(row: ContentItem, values: dict) -> None:
    for field, value in values.items():
        setattr(row, field, value)
        if field in {"stem", "answer", "explanation", "definitions", "example", "collocations", "confusions"}:
            flag_modified(row, field)


@router.patch("/library/{item_id}")
async def update_library(item_id: Id, body: LibraryPatch, request: Request, owner: Owner, db: Db):
    await lock_library_write(db)
    row = await db.get(ContentItem, item_id)
    if row is None:
        raise HTTPException(404, "content_not_found")
    if row.version != body.expected_version:
        raise HTTPException(409, "library_version_conflict")
    diff = field_diff(row, body.model_dump(exclude_unset=True, exclude={"expected_version"}))
    if not diff:
        raise HTTPException(422, "library_empty_diff")
    if errors := await integrity_errors(db, [LibraryChange(row, diff)]):
        raise HTTPException(409, errors[0]["code"])
    before = item_view(row)
    _apply_changes(row, diff)
    try:
        await db.flush()
        await db.refresh(row)
        after = item_view(row)
        record_audit(db, request, owner, "library.patch", "content_item", row.id, before=before, after=after)
        await db.commit()
    except StaleDataError:
        await db.rollback()
        raise HTTPException(409, "library_version_conflict") from None
    return after


def _import_result(created: int = 0, updated: int = 0, skipped: int = 0, errors=None) -> dict:
    return {"created": created, "updated": updated, "skipped": skipped, "errors": errors or []}


def _import_error(status: int, code: str, errors: list[dict]) -> JSONResponse:
    return JSONResponse(status_code=status, content={**_import_result(errors=errors), **error_body(code)})


def parse_import_items(body, schema):
    items, errors = [], []
    for index, raw in enumerate(body.items):
        try:
            items.append((index, schema.model_validate(raw)))
        except ValidationError as exc:
            errors.append({
                "index": index, "code": "invalid_import_item",
                "fields": sorted({error["loc"][0] for error in exc.errors(include_input=False) if error["loc"] and error["type"] != "extra_forbidden"}),
            })
    return items, errors


@router.post("/library/import")
async def import_library(body: LibraryImport, request: Request, owner: Owner, db: Db):
    items, errors = parse_import_items(body, LibraryImportItem)
    if errors:
        return _import_error(422, "invalid_import_items", errors)
    if not body.dry_run:
        await lock_library_write(db)
    changes, unchanged, errors = await plan_import(db, items, owner.id)
    if errors:
        return _import_error(409, "library_import_conflict", errors)
    if errors := await integrity_errors(db, changes + unchanged):
        return _import_error(409, "library_integrity_conflict", errors)
    created = sum(change.existing is None for change in changes)
    result = _import_result(created, len(changes) - created, len(unchanged))
    if body.dry_run or not changes:
        return result
    pending = []
    for change in changes:
        row = change.existing
        before = item_view(row) if row else None
        if row is None:
            row = ContentItem(**change.values)
            db.add(row)
        else:
            _apply_changes(row, change.values)
        pending.append((row, before))
    try:
        await db.flush()
    except (StaleDataError, IntegrityError):
        await db.rollback()
        return _import_error(409, "library_import_conflict", [{"code": "library_write_conflict"}])
    for row, before in pending:
        await db.refresh(row, attribute_names=["updated_at"])
        record_audit(db, request, owner, "library.import", "content_item", row.id, before=before, after=item_view(row))
    await db.commit()
    return result
